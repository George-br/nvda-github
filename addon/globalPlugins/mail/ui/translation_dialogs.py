# -*- coding: utf-8 -*-
"""Engelsiz Mail çeviri ayarları, hedef dil seçimi ve sonuç pencereleri."""

# NVDA eklenti çevirilerini bu modül için etkinleştir.
try:
    import addonHandler
    addonHandler.initTranslation()
except (ImportError, AttributeError):
    # NVDA dışındaki otomatik testlerde Türkçe kaynak metni aynen kullan.
    _ = lambda metin: metin

import wx

try:
    import ui
except ImportError:
    class _SahteUI:
        @staticmethod
        def message(metin):
            pass
    ui = _SahteUI()

from ..config import ceviri_ayarlari_kaydet, ceviri_ayarlari_yukle
from ..errors import MailHatasi
from ..logger import hata_kaydet
from ..message_center import mesaj_soyle_ve_sonra_calistir
from ..translation import (
    CEVIRI_TURU_GEMINI,
    CEVIRI_TURU_GOOGLE,
    KAYNAK_DIL_OTOMATIK,
    ceviri_dillerini_al,
    eposta_metnini_duzenle,
    gemini_baglantisini_test_et,
    metni_cevir,
)
from ..ui_helpers import (
    arka_plan_gorev_jetonu_olustur,
    arka_planda_calistir,
    gorev_icin_guvenli_call_after,
    gorunum_denetime_uygula,
    guvenli_modal_goster,
)


def _panoya_metin_kopyala(metin):
    """Verilen metni panoya güvenli biçimde kopyalar."""
    metin = str(metin or "")
    try:
        if wx.TheClipboard.Open():
            try:
                veri = wx.TextDataObject(metin)
                if wx.TheClipboard.SetData(veri):
                    wx.TheClipboard.Flush()
                    return True
            finally:
                wx.TheClipboard.Close()
    except Exception as e:
        hata_kaydet("Metin panoya kopyalanamadı.", e)
    try:
        import api
        return bool(api.copyToClip(metin))
    except Exception:
        return False


class CeviriAyarlariDiyalogu(wx.Dialog):
    """Ayarlar > Çeviri penceresi."""

    def __init__(self, parent):
        super().__init__(parent, title=_("Çeviri Ayarları"), size=(480, 340))
        mevcut = ceviri_ayarlari_yukle()
        self._diller = ceviri_dillerini_al()
        self._kaynak_kodlari = [KAYNAK_DIL_OTOMATIK] + [kod for kod, _ad in self._diller]
        self._kaynak_adlari = [_("Otomatik")] + [ad for _kod, ad in self._diller]
        self._hedef_kodlari = [kod for kod, _ad in self._diller]
        self._hedef_adlari = [ad for _kod, ad in self._diller]
        self._tur_kodlari = [CEVIRI_TURU_GOOGLE, CEVIRI_TURU_GEMINI]
        self._tur_adlari = ["Google Translate", _("AI Çeviri (Gemini)")]

        ana_duzen = wx.BoxSizer(wx.VERTICAL)

        lbl_kaynak = wx.StaticText(self, label=_("Kaynak dil:"))
        ana_duzen.Add(lbl_kaynak, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.chc_kaynak = wx.Choice(self, choices=self._kaynak_adlari)
        self.chc_kaynak.SetName(_("Kaynak dil"))
        kaynak_indeks = (
            self._kaynak_kodlari.index(mevcut["kaynak_dil"])
            if mevcut["kaynak_dil"] in self._kaynak_kodlari
            else 0
        )
        self.chc_kaynak.SetSelection(kaynak_indeks)
        ana_duzen.Add(self.chc_kaynak, 0, wx.LEFT | wx.RIGHT | wx.TOP | wx.EXPAND, 6)

        lbl_hedef = wx.StaticText(self, label=_("Hedef dil:"))
        ana_duzen.Add(lbl_hedef, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.chc_hedef = wx.Choice(self, choices=self._hedef_adlari)
        self.chc_hedef.SetName(_("Hedef dil"))
        hedef_indeks = (
            self._hedef_kodlari.index(mevcut["hedef_dil"])
            if mevcut["hedef_dil"] in self._hedef_kodlari
            else 0
        )
        self.chc_hedef.SetSelection(hedef_indeks)
        ana_duzen.Add(self.chc_hedef, 0, wx.LEFT | wx.RIGHT | wx.TOP | wx.EXPAND, 6)

        lbl_tur = wx.StaticText(self, label=_("Çeviri türü:"))
        ana_duzen.Add(lbl_tur, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.chc_tur = wx.Choice(self, choices=self._tur_adlari)
        self.chc_tur.SetName(_("Çeviri türü"))
        tur_indeks = (
            self._tur_kodlari.index(mevcut["ceviri_turu"])
            if mevcut["ceviri_turu"] in self._tur_kodlari
            else 0
        )
        self.chc_tur.SetSelection(tur_indeks)
        ana_duzen.Add(self.chc_tur, 0, wx.LEFT | wx.RIGHT | wx.TOP | wx.EXPAND, 6)

        self.pnl_api = wx.Panel(self)
        api_duzen = wx.BoxSizer(wx.VERTICAL)
        lbl_api = wx.StaticText(self.pnl_api, label=_("Gemini API anahtarı:"))
        api_duzen.Add(lbl_api, 0, wx.TOP, 8)
        api_satir = wx.BoxSizer(wx.HORIZONTAL)
        self.txt_api = wx.TextCtrl(
            self.pnl_api,
            value=mevcut.get("gemini_api_anahtari", ""),
            style=wx.TE_PASSWORD,
        )
        self.txt_api.SetName(_("Gemini API anahtarı"))
        api_satir.Add(self.txt_api, 1, wx.RIGHT | wx.EXPAND, 8)
        self.btn_test = wx.Button(self.pnl_api, label=_("Bağlantıyı Test Et"))
        api_satir.Add(self.btn_test, 0)
        api_duzen.Add(api_satir, 0, wx.TOP | wx.EXPAND, 4)
        self.pnl_api.SetSizer(api_duzen)
        ana_duzen.Add(self.pnl_api, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 12)

        btn_duzen = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_tamam = wx.Button(self, wx.ID_OK, label=_("Tamam"))
        self.btn_iptal = wx.Button(self, wx.ID_CANCEL, label=_("İptal"))
        self.btn_tamam.SetDefault()
        btn_duzen.Add(self.btn_tamam, 0, wx.RIGHT, 8)
        btn_duzen.Add(self.btn_iptal, 0)
        ana_duzen.Add(btn_duzen, 0, wx.ALL | wx.ALIGN_RIGHT, 12)

        self.SetSizer(ana_duzen)

        self.chc_tur.Bind(wx.EVT_CHOICE, self._tur_degisti)
        self.btn_test.Bind(wx.EVT_BUTTON, self._baglantiyi_test_et)
        self.btn_tamam.Bind(wx.EVT_BUTTON, self._tamam_tiklandi)
        self.Bind(wx.EVT_CHAR_HOOK, self._tus_yakalandi)

        self._api_alani_gorunurlugunu_guncelle()
        self.CentreOnParent()
        self.chc_kaynak.SetFocus()

    def _secili_tur(self):
        indeks = self.chc_tur.GetSelection()
        if 0 <= indeks < len(self._tur_kodlari):
            return self._tur_kodlari[indeks]
        return CEVIRI_TURU_GOOGLE

    def _api_alani_gorunurlugunu_guncelle(self):
        ai_etkin = self._secili_tur() == CEVIRI_TURU_GEMINI
        self.pnl_api.Show(ai_etkin)
        self.pnl_api.Enable(ai_etkin)
        self.Layout()
        self.Fit()

    def _tur_degisti(self, event=None):
        self._api_alani_gorunurlugunu_guncelle()

    def _tus_yakalandi(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.EndModal(wx.ID_CANCEL)
            return
        event.Skip()

    def _baglantiyi_test_et(self, event=None):
        anahtar = self.txt_api.GetValue().strip()
        if not anahtar:
            ui.message(_("Lütfen önce Gemini API anahtarınızı girin."))
            self.txt_api.SetFocus()
            return
        self.btn_test.Enable(False)
        ui.message(_("Gemini API bağlantısı test ediliyor, lütfen bekleyiniz."))
        jeton = arka_plan_gorev_jetonu_olustur(self, "gemini_api_test")

        def _calistir():
            try:
                _ok, mesaj = gemini_baglantisini_test_et(anahtar)
                gorev_icin_guvenli_call_after(jeton, self._test_sonucu, True, mesaj)
            except Exception as e:
                hata_kaydet("Gemini API bağlantı testi başarısız.", e)
                gorev_icin_guvenli_call_after(jeton, self._test_sonucu, False, str(e))

        arka_planda_calistir(_calistir)

    def _test_sonucu(self, basarili, mesaj):
        self.btn_test.Enable(True)
        ui.message(mesaj)
        wx.MessageBox(
            mesaj,
            _("Bağlantı Testi"),
            wx.OK | (wx.ICON_INFORMATION if basarili else wx.ICON_ERROR),
            self,
        )
        self.txt_api.SetFocus()

    def _tamam_tiklandi(self, event=None):
        kaynak_indeks = self.chc_kaynak.GetSelection()
        hedef_indeks = self.chc_hedef.GetSelection()
        kaynak_kod = (
            self._kaynak_kodlari[kaynak_indeks]
            if 0 <= kaynak_indeks < len(self._kaynak_kodlari)
            else KAYNAK_DIL_OTOMATIK
        )
        hedef_kod = (
            self._hedef_kodlari[hedef_indeks]
            if 0 <= hedef_indeks < len(self._hedef_kodlari)
            else "tr"
        )
        tur = self._secili_tur()
        api_anahtari = self.txt_api.GetValue().strip()

        if tur == CEVIRI_TURU_GEMINI and not api_anahtari:
            mesaj = _("AI Çeviri kullanmak için Gemini API anahtarını girmeniz gerekiyor.")
            ui.message(mesaj)
            wx.MessageBox(mesaj, _("Eksik Bilgi"), wx.OK | wx.ICON_WARNING, self)
            self.txt_api.SetFocus()
            return

        kayit_api = api_anahtari if tur == CEVIRI_TURU_GEMINI else None
        if not ceviri_ayarlari_kaydet(kaynak_kod, hedef_kod, tur, gemini_api_anahtari=kayit_api):
            mesaj = _("Çeviri ayarları kaydedilemedi.")
            ui.message(mesaj)
            wx.MessageBox(mesaj, _("Hata"), wx.OK | wx.ICON_ERROR, self)
            return

        try:
            self.btn_tamam.Enable(False)
            self.btn_iptal.Enable(False)
        except Exception:
            pass
        mesaj_soyle_ve_sonra_calistir(
            _("Çeviri ayarları kaydedildi."),
            lambda: self.EndModal(wx.ID_OK),
            ad="Çeviri ayarları kaydı",
        )


class HedefDilSecimDiyalogu(wx.Dialog):
    """E-posta yazarken hedef çeviri dilini hızlıca seçme penceresi."""

    def __init__(self, parent, varsayilan_kod=None):
        super().__init__(parent, title=_("Hedef Dil Seçin"), size=(360, 160))
        self._diller = ceviri_dillerini_al()
        self._kodlar = [kod for kod, _ad in self._diller]
        self._adlar = [ad for _kod, ad in self._diller]

        duzen = wx.BoxSizer(wx.VERTICAL)
        lbl = wx.StaticText(self, label=_("Çevrilecek hedef dil:"))
        duzen.Add(lbl, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        self.chc_dil = wx.Choice(self, choices=self._adlar)
        self.chc_dil.SetName(_("Hedef dil"))
        indeks = self._kodlar.index(varsayilan_kod) if varsayilan_kod in self._kodlar else 0
        self.chc_dil.SetSelection(indeks)
        duzen.Add(self.chc_dil, 0, wx.LEFT | wx.RIGHT | wx.TOP | wx.EXPAND, 8)

        btn_duzen = wx.BoxSizer(wx.HORIZONTAL)
        btn_cevir = wx.Button(self, wx.ID_OK, label=_("Çevir"))
        btn_iptal = wx.Button(self, wx.ID_CANCEL, label=_("İptal"))
        btn_cevir.SetDefault()
        btn_duzen.Add(btn_cevir, 0, wx.RIGHT, 8)
        btn_duzen.Add(btn_iptal, 0)
        duzen.Add(btn_duzen, 0, wx.ALL | wx.ALIGN_RIGHT, 12)

        self.SetSizer(duzen)
        self.Fit()
        self.CentreOnParent()
        self.Bind(wx.EVT_CHAR_HOOK, self._tus_yakalandi)
        self.chc_dil.SetFocus()

    def _tus_yakalandi(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.EndModal(wx.ID_CANCEL)
            return
        event.Skip()

    def secili_dil_kodu(self):
        indeks = self.chc_dil.GetSelection()
        if 0 <= indeks < len(self._kodlar):
            return self._kodlar[indeks]
        return "en"


class CeviriSonucDiyalogu(wx.Dialog):
    """Çeviri veya yazım düzenleme sonucunu salt okunur alanda gösteren pencere."""

    def __init__(self, parent, metin, baslik=None, uygula_etiketi=None):
        super().__init__(
            parent,
            title=baslik or _("Çeviri Sonucu"),
            size=(680, 480),
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        self._metin = str(metin or "")
        duzen = wx.BoxSizer(wx.VERTICAL)

        self.txt_sonuc = wx.TextCtrl(
            self,
            value=self._metin,
            style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2,
        )
        self.txt_sonuc.SetName(baslik or _("Çeviri sonucu"))
        self.txt_sonuc.SetInsertionPoint(0)
        gorunum_denetime_uygula(self.txt_sonuc)
        duzen.Add(self.txt_sonuc, 1, wx.ALL | wx.EXPAND, 10)

        btn_duzen = wx.BoxSizer(wx.HORIZONTAL)
        self.btn_kopyala = wx.Button(self, label=_("Kopyala"))
        btn_duzen.Add(self.btn_kopyala, 0, wx.RIGHT, 8)

        self.btn_uygula = None
        if uygula_etiketi:
            self.btn_uygula = wx.Button(self, wx.ID_APPLY, label=uygula_etiketi)
            btn_duzen.Add(self.btn_uygula, 0, wx.RIGHT, 8)

        self.btn_kapat = wx.Button(self, wx.ID_CLOSE, label=_("Kapat"))
        btn_duzen.Add(self.btn_kapat, 0)
        duzen.Add(btn_duzen, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM | wx.ALIGN_RIGHT, 10)

        self.SetSizer(duzen)
        self.CentreOnParent()

        self.btn_kopyala.Bind(wx.EVT_BUTTON, self._kopyala_tiklandi)
        if self.btn_uygula is not None:
            self.btn_uygula.Bind(wx.EVT_BUTTON, self._uygula_tiklandi)
        self.btn_kapat.Bind(wx.EVT_BUTTON, self._kapat_tiklandi)
        self.Bind(wx.EVT_CHAR_HOOK, self._tus_yakalandi)

        wx.CallAfter(self._odagi_metne_ver)

    def _odagi_metne_ver(self):
        try:
            self.txt_sonuc.SetFocus()
            self.txt_sonuc.SetInsertionPoint(0)
        except Exception:
            pass

    def _kopyala_tiklandi(self, event=None):
        if _panoya_metin_kopyala(self.txt_sonuc.GetValue()):
            ui.message(_("Metin panoya kopyalandı."))
        else:
            ui.message(_("Metin panoya kopyalanamadı."))

    def _uygula_tiklandi(self, event=None):
        self.EndModal(wx.ID_APPLY)

    def _kapat_tiklandi(self, event=None):
        self.EndModal(wx.ID_CLOSE)

    def _tus_yakalandi(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.EndModal(wx.ID_CLOSE)
            return
        event.Skip()


def arka_planda_ceviri_baslat(
    pencere,
    metin,
    hedef_dil=None,
    odak_denetimi=None,
    uygula_geri_cagrisi=None,
    baslik=None,
):
    """Çeviri işlemini arka planda başlatır ve sonucu erişilebilir pencerede gösterir."""
    temiz_metin = str(metin or "").strip()
    if not temiz_metin:
        ui.message(_("Çevrilecek metin bulunamadı."))
        return

    jeton = arka_plan_gorev_jetonu_olustur(pencere, "ceviri_islemi")

    def _sonucu_goster(cevirilen):
        uygula_etiketi = _("Metne Uygula") if uygula_geri_cagrisi else None
        diyalog = CeviriSonucDiyalogu(
            pencere,
            cevirilen,
            baslik=baslik or _("Çeviri Sonucu"),
            uygula_etiketi=uygula_etiketi,
        )
        sonuc = guvenli_modal_goster(diyalog, odak_denetcimi=odak_denetimi, ebeveyn=pencere)
        if sonuc == wx.ID_APPLY and uygula_geri_cagrisi:
            uygula_geri_cagrisi(cevirilen)

    def _hatayi_goster(hata_mesaji):
        ui.message(hata_mesaji)
        wx.MessageBox(hata_mesaji, _("Çeviri Hatası"), wx.OK | wx.ICON_ERROR, pencere)

    def _calistir():
        try:
            cevirilen = metni_cevir(temiz_metin, hedef_dil=hedef_dil)
            gorev_icin_guvenli_call_after(jeton, _sonucu_goster, cevirilen)
        except MailHatasi as e:
            gorev_icin_guvenli_call_after(jeton, _hatayi_goster, str(e))
        except Exception as e:
            hata_kaydet("Çeviri sırasında beklenmeyen hata oluştu.", e)
            gorev_icin_guvenli_call_after(
                jeton,
                _hatayi_goster,
                _("Çeviri işlemi sırasında beklenmeyen bir hata oluştu."),
            )

    mesaj_soyle_ve_sonra_calistir(
        _("Çeviri hizmeti başlatılıyor, lütfen bekleyiniz."),
        lambda: arka_planda_calistir(_calistir),
        ad="E-posta çevirisi",
    )


def arka_planda_duzenleme_baslat(
    pencere,
    metin,
    odak_denetimi=None,
    uygula_geri_cagrisi=None,
):
    """Gemini API ile yazım ve noktalama düzeltmesini arka planda başlatır."""
    temiz_metin = str(metin or "").strip()
    if not temiz_metin:
        ui.message(_("Düzenlenecek metin bulunamadı."))
        return

    jeton = arka_plan_gorev_jetonu_olustur(pencere, "yazim_duzenleme_islemi")

    def _sonucu_goster(duzenlenen):
        uygula_etiketi = _("Metne Uygula") if uygula_geri_cagrisi else None
        diyalog = CeviriSonucDiyalogu(
            pencere,
            duzenlenen,
            baslik=_("Düzenlenmiş E-posta"),
            uygula_etiketi=uygula_etiketi,
        )
        sonuc = guvenli_modal_goster(diyalog, odak_denetcimi=odak_denetimi, ebeveyn=pencere)
        if sonuc == wx.ID_APPLY and uygula_geri_cagrisi:
            uygula_geri_cagrisi(duzenlenen)

    def _hatayi_goster(hata_mesaji):
        ui.message(hata_mesaji)
        wx.MessageBox(hata_mesaji, _("Düzenleme Hatası"), wx.OK | wx.ICON_ERROR, pencere)

    def _calistir():
        try:
            duzenlenen = eposta_metnini_duzenle(temiz_metin)
            gorev_icin_guvenli_call_after(jeton, _sonucu_goster, duzenlenen)
        except MailHatasi as e:
            gorev_icin_guvenli_call_after(jeton, _hatayi_goster, str(e))
        except Exception as e:
            hata_kaydet("E-posta yazım düzenlemesi sırasında beklenmeyen hata oluştu.", e)
            gorev_icin_guvenli_call_after(
                jeton,
                _hatayi_goster,
                _("Yazım düzenlemesi sırasında beklenmeyen bir hata oluştu."),
            )

    mesaj_soyle_ve_sonra_calistir(
        _("Yazım ve noktalama düzenlemesi başlatılıyor, lütfen bekleyiniz."),
        lambda: arka_planda_calistir(_calistir),
        ad="E-posta yazım düzenleme",
    )
