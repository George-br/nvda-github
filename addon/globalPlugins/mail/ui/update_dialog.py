# -*- coding: utf-8 -*-
"""Engelsiz Mail - Manuel güncelleme denetimi diyalogu ve doğrudan indirme akışı."""

try:
    import addonHandler
    addonHandler.initTranslation()
except (ImportError, AttributeError):
    _ = lambda metin: metin

import os
import subprocess

import ui
import wx

from ..errors import MailHatasi
from ..logger import hata_kaydet
from ..message_center import mesaj_soyle_ve_sonra_calistir
from ..ui_helpers import (
    arka_plan_gorev_jetonu_olustur,
    arka_planda_calistir,
    gorev_icin_guvenli_call_after,
    gorunum_denetimlerine_uygula,
    guvenli_modal_goster,
)
from ..update_checker import (
    guncelleme_bilgisini_getir,
    guncelleme_paketini_indir,
    guvenli_indirme_baglantisi_mi,
)


def guncelleme_ozet_metni_olustur(sonuc):
    """Güncelleme penceresinde okunacak erişilebilir özet metnini oluşturur."""
    mevcut = str(sonuc.get("mevcut_surum", "") or "").strip()
    yeni = str(sonuc.get("yeni_surum", "") or "").strip()
    aciklama = str(sonuc.get("aciklama", "") or "").strip()

    satirlar = [
        _("Engelsiz Mail için yeni bir sürüm mevcut."),
        "",
        _("Mevcut sürüm: {0}").format(mevcut),
        _("Yeni sürüm: {0}").format(yeni),
    ]
    if aciklama:
        satirlar.extend(
            [
                "",
                _("Yenilikler:"),
                aciklama,
            ]
        )
    return "\n".join(satirlar)


def indirilen_eklentiyi_kur(dosya_yolu):
    """İndirilen .nvda-addon paketini NVDA kurulumu için başlatır."""
    try:
        os.startfile(os.path.normpath(dosya_yolu))
        return True
    except Exception as e:
        hata_kaydet("İndirilen eklenti paketi kurulum için açılamadı.", e)
        ui.message(_("Eklenti kurulumu başlatılamadı."))
        return False


def indirilen_dosyayi_klasorde_goster(dosya_yolu):
    """İndirilenler klasörünü indirilen eklenti dosyası seçili hâlde açar."""
    try:
        subprocess.Popen(
            ["explorer.exe", "/select,", os.path.normpath(dosya_yolu)],
            close_fds=True,
        )
        return True
    except Exception as e:
        hata_kaydet("İndirilen eklenti dosyası Explorer'da seçilemedi.", e)
    try:
        os.startfile(os.path.dirname(os.path.normpath(dosya_yolu)))
        return True
    except Exception as e:
        hata_kaydet("İndirilenler klasörü açılamadı.", e)
        ui.message(_("İndirilenler klasörü açılamadı."))
        return False


class GuncellemeIndirmeTamamlandiDiyalogu(wx.Dialog):
    """İndirme tamamlandığında kurulum veya klasör açma seçeneklerini sunan diyalog."""

    def __init__(self, parent, dosya_yolu):
        super().__init__(
            parent,
            title=_("İndirme Tamamlandı"),
            style=wx.DEFAULT_DIALOG_STYLE,
        )
        self._dosya_yolu = dosya_yolu
        self.secim = "kapat"

        panel = wx.Panel(self)
        ana_duzen = wx.BoxSizer(wx.VERTICAL)

        mesaj = _(
            "Eklentinin yeni sürümü İndirilenler klasörüne indirildi. "
            "Şimdi kurmak ister misiniz?"
        )
        self.mesaj_etiketi = wx.StaticText(panel, label=mesaj)
        self.mesaj_etiketi.Wrap(460)
        ana_duzen.Add(self.mesaj_etiketi, 0, wx.ALL, 12)

        dugme_duzeni = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_evet = wx.Button(panel, wx.ID_YES, label=_("&Evet"))
        self.btn_hayir = wx.Button(panel, wx.ID_NO, label=_("&Hayır"))
        self.btn_klasoru_ac = wx.Button(panel, label=_("Klasörü &Aç"))

        self.btn_evet.Bind(wx.EVT_BUTTON, self._evet_tiklandi)
        self.btn_hayir.Bind(wx.EVT_BUTTON, self._hayir_tiklandi)
        self.btn_klasoru_ac.Bind(wx.EVT_BUTTON, self._klasoru_ac_tiklandi)

        dugme_duzeni.Add(self.btn_evet, 0, wx.RIGHT, 8)
        dugme_duzeni.Add(self.btn_hayir, 0, wx.RIGHT, 8)
        dugme_duzeni.Add(self.btn_klasoru_ac, 0)
        ana_duzen.Add(
            dugme_duzeni,
            0,
            wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.ALIGN_RIGHT,
            12,
        )

        panel.SetSizer(ana_duzen)
        ana_duzen.Fit(self)
        self.SetEscapeId(wx.ID_NO)
        self.CenterOnParent()
        wx.CallAfter(self.btn_evet.SetFocus)

    def _evet_tiklandi(self, event=None):
        self.secim = "kur"
        self.EndModal(wx.ID_YES)

    def _hayir_tiklandi(self, event=None):
        self.secim = "kapat"
        self.EndModal(wx.ID_NO)

    def _klasoru_ac_tiklandi(self, event=None):
        self.secim = "klasor"
        self.EndModal(wx.ID_OK)


class GuncellemeSonucDiyalogu(wx.Dialog):
    """Yeni sürüm bilgilerini gösteren erişilebilir güncelleme penceresi."""

    def __init__(self, parent, sonuc):
        super().__init__(
            parent,
            title=_("Yeni Sürüm Mevcut"),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self._sonuc = dict(sonuc or {})
        self._link = str(self._sonuc.get("link", "") or "").strip()
        self._sha256 = str(self._sonuc.get("sha256", "") or "").strip()
        self._indirme_suruyor = False

        panel = wx.Panel(self)
        ana_duzen = wx.BoxSizer(wx.VERTICAL)

        etiket = wx.StaticText(panel, label=_("Sürüm bilgileri ve yenilikler:"))
        ana_duzen.Add(etiket, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)

        self.bilgi_alani = wx.TextCtrl(
            panel,
            value=guncelleme_ozet_metni_olustur(self._sonuc),
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_WORDWRAP,
            size=(540, 240),
        )
        self.bilgi_alani.SetName(_("Sürüm bilgileri ve yenilikler"))
        ana_duzen.Add(self.bilgi_alani, 1, wx.ALL | wx.EXPAND, 10)

        dugme_duzeni = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_indir = wx.Button(panel, label=_("&İndir"))
        self.btn_kopyala = wx.Button(panel, label=_("Bağlantıyı &Kopyala"))
        self.btn_kapat = wx.Button(panel, wx.ID_CANCEL, label=_("&Kapat"))

        self.btn_indir.Bind(wx.EVT_BUTTON, self._indir_tiklandi)
        self.btn_kopyala.Bind(wx.EVT_BUTTON, self._baglantiyi_kopyala_tiklandi)
        self.btn_kapat.Bind(wx.EVT_BUTTON, lambda evt: self.EndModal(wx.ID_CANCEL))

        dugme_duzeni.Add(self.btn_indir, 0, wx.RIGHT, 8)
        dugme_duzeni.Add(self.btn_kopyala, 0, wx.RIGHT, 8)
        dugme_duzeni.AddStretchSpacer()
        dugme_duzeni.Add(self.btn_kapat, 0)
        ana_duzen.Add(dugme_duzeni, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.EXPAND, 10)

        panel.SetSizer(ana_duzen)
        ana_duzen.Fit(self)
        self.SetEscapeId(wx.ID_CANCEL)
        self.CenterOnParent()
        try:
            gorunum_denetimlerine_uygula(self.bilgi_alani)
        except Exception:
            pass
        wx.CallAfter(self.bilgi_alani.SetFocus)

    def _indir_tiklandi(self, event=None):
        if self._indirme_suruyor:
            return
        if not guvenli_indirme_baglantisi_mi(self._link):
            ui.message(_("Geçerli bir indirme bağlantısı bulunamadı."))
            return

        self._indirme_suruyor = True
        try:
            self.btn_indir.Disable()
        except Exception:
            pass

        jeton = arka_plan_gorev_jetonu_olustur(self, "guncelleme_indirme")

        def _tamamlandi(dosya_yolu):
            self._indirme_suruyor = False
            try:
                self.btn_indir.Enable()
            except Exception:
                pass
            diyalog = GuncellemeIndirmeTamamlandiDiyalogu(self, dosya_yolu)
            guvenli_modal_goster(diyalog, ebeveyn=self)
            secim = getattr(diyalog, "secim", "kapat")
            if secim == "kur":
                indirilen_eklentiyi_kur(dosya_yolu)
                self.EndModal(wx.ID_OK)
            elif secim == "klasor":
                indirilen_dosyayi_klasorde_goster(dosya_yolu)
                self.EndModal(wx.ID_OK)
            else:
                self.EndModal(wx.ID_CANCEL)

        def _hata(hata_mesaji):
            self._indirme_suruyor = False
            try:
                self.btn_indir.Enable()
            except Exception:
                pass
            ui.message(hata_mesaji)
            wx.MessageBox(
                hata_mesaji,
                _("İndirme Hatası"),
                wx.OK | wx.ICON_ERROR,
                self,
            )

        def _calistir():
            try:
                dosya_yolu = guncelleme_paketini_indir(
                    self._link,
                    beklenen_sha256=self._sha256,
                )
                gorev_icin_guvenli_call_after(jeton, _tamamlandi, dosya_yolu)
            except MailHatasi as e:
                gorev_icin_guvenli_call_after(jeton, _hata, str(e))
            except Exception as e:
                hata_kaydet("Güncelleme paketi indirilirken beklenmeyen hata.", e)
                gorev_icin_guvenli_call_after(
                    jeton,
                    _hata,
                    _("Eklenti paketi indirilemedi."),
                )

        mesaj_soyle_ve_sonra_calistir(
            _("Eklenti indiriliyor."),
            lambda: arka_planda_calistir(_calistir),
            ad="Güncelleme indirme",
        )

    def _baglantiyi_kopyala_tiklandi(self, event=None):
        if not self._link:
            ui.message(_("Kopyalanacak indirme bağlantısı bulunamadı."))
            return
        try:
            if wx.TheClipboard.Open():
                try:
                    wx.TheClipboard.SetData(wx.TextDataObject(self._link))
                    wx.TheClipboard.Flush()
                finally:
                    wx.TheClipboard.Close()
                ui.message(_("İndirme bağlantısı panoya kopyalandı."))
                return
        except Exception as e:
            hata_kaydet("Güncelleme bağlantısı panoya kopyalanamadı.", e)
        ui.message(_("İndirme bağlantısı panoya kopyalanamadı."))


def arka_planda_guncelleme_denetle(pencere, odak_denetimi=None):
    """Güncelleme denetimini mesaj merkezinden bildirerek arka planda başlatır."""
    jeton = arka_plan_gorev_jetonu_olustur(pencere, "guncelleme_denetimi")

    def _sonucu_goster(sonuc):
        if sonuc.get("guncelleme_var"):
            diyalog = GuncellemeSonucDiyalogu(pencere, sonuc)
            guvenli_modal_goster(diyalog, odak_denetcimi=odak_denetimi, ebeveyn=pencere)
            return
        bilgi = _("Engelsiz Mail güncel (Sürüm {0}).").format(
            sonuc.get("mevcut_surum", "")
        )
        ui.message(bilgi)
        wx.MessageBox(
            bilgi,
            _("Güncelleme Denetimi"),
            wx.OK | wx.ICON_INFORMATION,
            pencere,
        )

    def _hatayi_goster(hata_mesaji):
        ui.message(hata_mesaji)
        wx.MessageBox(
            hata_mesaji,
            _("Güncelleme Denetimi Hatası"),
            wx.OK | wx.ICON_ERROR,
            pencere,
        )

    def _calistir():
        try:
            sonuc = guncelleme_bilgisini_getir()
            gorev_icin_guvenli_call_after(jeton, _sonucu_goster, sonuc)
        except MailHatasi as e:
            gorev_icin_guvenli_call_after(jeton, _hatayi_goster, str(e))
        except Exception as e:
            hata_kaydet("Güncelleme denetimi sırasında beklenmeyen hata oluştu.", e)
            gorev_icin_guvenli_call_after(
                jeton,
                _hatayi_goster,
                _("Güncelleme denetimi sırasında beklenmeyen bir hata oluştu."),
            )

    mesaj_soyle_ve_sonra_calistir(
        _("Güncelleme kontrolü yapılıyor, lütfen bekleyiniz."),
        lambda: arka_planda_calistir(_calistir),
        ad="Güncelleme denetimi",
    )
