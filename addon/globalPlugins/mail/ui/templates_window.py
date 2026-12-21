# -*- coding: utf-8 -*-
"""Engelsiz Mail - e-posta şablonları arayüz pencereleri."""


# NVDA eklenti çevirilerini bu modül için etkinleştir.
try:
    import addonHandler
    addonHandler.initTranslation()
except (ImportError, AttributeError):
    # NVDA dışındaki otomatik testlerde Türkçe kaynak metni aynen kullan.
    _ = lambda metin: metin

import gui
import ui
import wx

from ..errors import MailHatasi
from ..logger import hata_kaydet
from ..templates import (
    sablon_ekle_veya_guncelle,
    sablon_gorunen_ad,
    sablon_sil,
    sablonlari_yukle,
)
from ..ui_helpers import gorunum_denetimlerine_uygula, pencere_kullanilabilir_mi


class SablonDuzenlemePenceresi(wx.Dialog):
    def __init__(self, parent, sablon=None, baslik=_("Şablon Oluştur")):
        super().__init__(
            parent,
            title=baslik,
            style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER,
        )
        sablon = dict(sablon or {})
        duzen = wx.BoxSizer(wx.VERTICAL)

        duzen.Add(wx.StaticText(self, label=_("&Şablon adı:")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.txt_ad = wx.TextCtrl(self, value=str(sablon.get("ad", "")))
        self.txt_ad.SetName(_("Şablon adı"))
        duzen.Add(self.txt_ad, 0, wx.ALL | wx.EXPAND, 5)

        duzen.Add(wx.StaticText(self, label=_("&Kime (isteğe bağlı):")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.txt_kime = wx.TextCtrl(self, value=str(sablon.get("kime", "")))
        self.txt_kime.SetName(_("Kime (isteğe bağlı)"))
        duzen.Add(self.txt_kime, 0, wx.ALL | wx.EXPAND, 5)

        duzen.Add(wx.StaticText(self, label=_("&Bilgi (isteğe bağlı):")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.txt_bilgi = wx.TextCtrl(self, value=str(sablon.get("bilgi", "")))
        self.txt_bilgi.SetName(_("Bilgi (isteğe bağlı)"))
        duzen.Add(self.txt_bilgi, 0, wx.ALL | wx.EXPAND, 5)

        duzen.Add(wx.StaticText(self, label=_("&Gizli (isteğe bağlı):")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.txt_gizli = wx.TextCtrl(self, value=str(sablon.get("gizli", "")))
        self.txt_gizli.SetName(_("Gizli (isteğe bağlı)"))
        duzen.Add(self.txt_gizli, 0, wx.ALL | wx.EXPAND, 5)

        duzen.Add(wx.StaticText(self, label=_("K&onu:")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.txt_konu = wx.TextCtrl(self, value=str(sablon.get("konu", "")))
        self.txt_konu.SetName(_("Konu"))
        duzen.Add(self.txt_konu, 0, wx.ALL | wx.EXPAND, 5)

        duzen.Add(wx.StaticText(self, label=_("&İçerik:")), 0, wx.LEFT | wx.RIGHT | wx.TOP, 5)
        self.txt_icerik = wx.TextCtrl(
            self,
            value=str(sablon.get("icerik", "")),
            style=wx.TE_MULTILINE | wx.TE_RICH2,
        )
        self.txt_icerik.SetName(_("Şablon içeriği"))
        duzen.Add(self.txt_icerik, 1, wx.ALL | wx.EXPAND, 5)

        btn_duzen = wx.BoxSizer(wx.HORIZONTAL)
        tamam_btn = wx.Button(self, wx.ID_OK, _("&Kaydet"))
        iptal_btn = wx.Button(self, wx.ID_CANCEL, _("İ&ptal"))
        btn_duzen.Add(tamam_btn, 0, wx.ALL, 5)
        btn_duzen.Add(iptal_btn, 0, wx.ALL, 5)
        duzen.Add(btn_duzen, 0, wx.CENTER | wx.BOTTOM, 10)

        self.SetSizer(duzen)
        self.SetSize((700, 560))
        self.CenterOnParent()
        tamam_btn.Bind(wx.EVT_BUTTON, self.kaydet)
        gorunum_denetimlerine_uygula(
            self.txt_ad,
            self.txt_kime,
            self.txt_bilgi,
            self.txt_gizli,
            self.txt_konu,
            self.txt_icerik,
        )
        wx.CallAfter(self.txt_ad.SetFocus)

    def veri_al(self):
        return {
            "ad": self.txt_ad.GetValue().strip(),
            "kime": self.txt_kime.GetValue().strip(),
            "bilgi": self.txt_bilgi.GetValue().strip(),
            "gizli": self.txt_gizli.GetValue().strip(),
            "konu": self.txt_konu.GetValue().strip(),
            "icerik": self.txt_icerik.GetValue(),
        }

    def kaydet(self, event):
        veri = self.veri_al()
        if not veri["ad"]:
            ui.message(_("Lütfen bir şablon adı yazın."))
            self.txt_ad.SetFocus()
            return
        if not veri["konu"] and not veri["icerik"].strip():
            ui.message(_("Lütfen konu veya içerik alanlarından en az birini doldurun."))
            self.txt_icerik.SetFocus()
            return
        self.EndModal(wx.ID_OK)


class SablonlarPenceresi(wx.Dialog):
    def __init__(self, parent):
        super().__init__(parent, title=_("Engelsiz Mail - Şablonlar"))
        self._kapatildi = False
        self.secilen_sablon = None
        self.Bind(wx.EVT_WINDOW_DESTROY, self._pencere_yok_ediliyor)
        self.sablonlar = sablonlari_yukle()

        duzen = wx.BoxSizer(wx.VERTICAL)
        duzen.Add(wx.StaticText(self, label=_("&Şablonlar:")), 0, wx.ALL, 5)
        self.liste = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL)
        self.liste.SetName(_("Şablonlar listesi"))
        self.liste.InsertColumn(0, " ", width=700)
        self.liste.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self.kullan)
        duzen.Add(self.liste, 1, wx.ALL | wx.EXPAND, 5)
        gorunum_denetimlerine_uygula(self.liste)

        btn_duzen = wx.BoxSizer(wx.HORIZONTAL)
        self.kullan_btn = wx.Button(self, label=_("&Kullan"))
        self.ekle_btn = wx.Button(self, label=_("&Yeni"))
        self.duzenle_btn = wx.Button(self, label=_("&Düzenle"))
        self.sil_btn = wx.Button(self, label=_("&Sil"))
        kapat_btn = wx.Button(self, wx.ID_CANCEL, _("&Kapat"))
        self.kullan_btn.Bind(wx.EVT_BUTTON, self.kullan)
        self.ekle_btn.Bind(wx.EVT_BUTTON, self.ekle)
        self.duzenle_btn.Bind(wx.EVT_BUTTON, self.duzenle)
        self.sil_btn.Bind(wx.EVT_BUTTON, self.sil)
        btn_duzen.Add(self.kullan_btn, 0, wx.ALL, 5)
        btn_duzen.Add(self.ekle_btn, 0, wx.ALL, 5)
        btn_duzen.Add(self.duzenle_btn, 0, wx.ALL, 5)
        btn_duzen.Add(self.sil_btn, 0, wx.ALL, 5)
        btn_duzen.Add(kapat_btn, 0, wx.ALL, 5)
        duzen.Add(btn_duzen, 0, wx.CENTER | wx.BOTTOM, 10)

        self.SetSizer(duzen)
        self.SetSize((760, 520))
        self.CenterOnParent()
        self.listeyi_doldur()
        wx.CallAfter(self.liste.SetFocus)

    def _pencere_yok_ediliyor(self, event):
        if event.GetEventObject() is self:
            self._kapatildi = True
        event.Skip()

    def listeyi_doldur(self, secili_ad=""):
        self.liste.DeleteAllItems()
        secili_anahtar = str(secili_ad or "").strip().casefold()
        hedef_indeks = 0
        if not self.sablonlar:
            self.liste.InsertItem(0, _("Kayıtlı şablon yok."))
            self.kullan_btn.Enable(False)
            self.duzenle_btn.Enable(False)
            self.sil_btn.Enable(False)
            return
        self.kullan_btn.Enable(True)
        self.duzenle_btn.Enable(True)
        self.sil_btn.Enable(True)
        for i, sablon in enumerate(self.sablonlar):
            self.liste.InsertItem(i, sablon_gorunen_ad(sablon))
            if secili_anahtar and sablon.get("ad", "").strip().casefold() == secili_anahtar:
                hedef_indeks = i
        self.liste.Select(hedef_indeks)
        self.liste.Focus(hedef_indeks)
        self.liste.EnsureVisible(hedef_indeks)

    def _secili_sablon(self):
        if not self.sablonlar:
            return None
        indeks = self.liste.GetFocusedItem()
        if indeks == -1 or indeks >= len(self.sablonlar):
            indeks = self.liste.GetFirstSelected()
        if indeks == -1 or indeks >= len(self.sablonlar):
            return None
        return self.sablonlar[indeks]

    def kullan(self, event=None):
        sablon = self._secili_sablon()
        if not sablon:
            ui.message(_("Lütfen kullanmak için bir şablon seçin."))
            return
        self.secilen_sablon = dict(sablon)
        self.EndModal(wx.ID_OK)

    def ekle(self, event=None):
        pencere = SablonDuzenlemePenceresi(self, baslik=_("Şablon Oluştur"))
        veri = None
        try:
            if pencere.ShowModal() == wx.ID_OK:
                veri = pencere.veri_al()
        finally:
            try:
                pencere.Destroy()
            except Exception as e:
                hata_kaydet("Şablon oluşturma penceresi kapatılamadı.", e)
        if not pencere_kullanilabilir_mi(self):
            return
        try:
            self.Raise()
            self.liste.SetFocus()
        except Exception:
            pass
        if veri is None:
            return
        try:
            if not sablon_ekle_veya_guncelle(veri):
                ui.message(_("Şablon kaydedilemedi. Lütfen dosya izinlerini denetleyin."))
                return
            self.sablonlar = sablonlari_yukle()
            self.listeyi_doldur(veri.get("ad", ""))
            wx.CallLater(150, ui.message, _("Şablon kaydedildi."))
        except MailHatasi as e:
            ui.message(str(e))
        except Exception as e:
            hata_kaydet("Şablon kaydedilemedi.", e)
            ui.message(_("Şablon kaydedilemedi."))

    def duzenle(self, event=None):
        sablon = self._secili_sablon()
        if not sablon:
            ui.message(_("Lütfen düzenlemek için bir şablon seçin."))
            return
        eski_ad = sablon.get("ad", "")
        pencere = SablonDuzenlemePenceresi(self, sablon=sablon, baslik=_("Şablonu Düzenle"))
        veri = None
        try:
            if pencere.ShowModal() == wx.ID_OK:
                veri = pencere.veri_al()
        finally:
            try:
                pencere.Destroy()
            except Exception as e:
                hata_kaydet("Şablon düzenleme penceresi kapatılamadı.", e)
        if not pencere_kullanilabilir_mi(self):
            return
        try:
            self.Raise()
            self.liste.SetFocus()
        except Exception:
            pass
        if veri is None:
            return
        try:
            if not sablon_ekle_veya_guncelle(veri, eski_ad=eski_ad):
                ui.message(_("Şablon güncellenemedi. Lütfen dosya izinlerini denetleyin."))
                return
            self.sablonlar = sablonlari_yukle()
            self.listeyi_doldur(veri.get("ad", ""))
            wx.CallLater(150, ui.message, _("Şablon güncellendi."))
        except MailHatasi as e:
            ui.message(str(e))
        except Exception as e:
            hata_kaydet("Şablon güncellenemedi.", e)
            ui.message(_("Şablon güncellenemedi."))

    def sil(self, event=None):
        sablon = self._secili_sablon()
        if not sablon:
            ui.message(_("Lütfen silmek için bir şablon seçin."))
            return
        ad = sablon.get("ad", "")
        soru = _("'{0}' şablonunu silmek istiyor musunuz?").format(ad)
        if gui.messageBox(soru, _("Şablonu sil"), wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
            self.liste.SetFocus()
            return
        try:
            if not sablon_sil(ad):
                ui.message(_("Şablon silinemedi."))
                return
            self.sablonlar = sablonlari_yukle()
            self.listeyi_doldur()
            self.liste.SetFocus()
            wx.CallLater(150, ui.message, _("Şablon silindi."))
        except Exception as e:
            hata_kaydet("Şablon silinemedi.", e)
            ui.message(_("Şablon silinemedi."))
