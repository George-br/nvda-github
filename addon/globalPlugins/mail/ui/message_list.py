# -*- coding: utf-8 -*-
# Engelsiz Mail - ana pencere e-posta liste görünümü yardımcıları


# NVDA eklenti çevirilerini bu modül için etkinleştir.
try:
    import addonHandler
    addonHandler.initTranslation()
except (ImportError, AttributeError):
    # NVDA dışındaki otomatik testlerde Türkçe kaynak metni aynen kullan.
    _ = lambda metin: metin

import re

import wx

from .folder_view import LISTE_MODU_EPOSTA
from .virtual_list import sanal_liste_mi
from ..logger import hata_kaydet
from ..text_utils import liste_tarihi_bicimlendir

EK_VAR_ETIKETI = _("Eki var. ")


def liste_bilgi_satiri_goster(self, mesaj):
    """E-posta listesinde bilgi satırı gösterir ve odak/seçimi erişilebilir biçimde sabitler."""
    try:
        try:
            liste_zaten_odakta = wx.Window.FindFocus() is self.liste
        except Exception:
            liste_zaten_odakta = False
        bilgi_metni = str(mesaj or _("Bilgi yok."))
        if sanal_liste_mi(self.liste):
            self.liste.satirlari_ayarla([(bilgi_metni, "", "", "")])
        else:
            self.liste.DeleteAllItems()
            self.liste.InsertItem(0, bilgi_metni)
        try:
            if liste_zaten_odakta:
                self.liste.Focus(0)
                self.liste.Select(0)
            else:
                # Pencere ilk açılırken öğe odağını klavye odağından önce
                # vermek, NVDA'nın aynı satırı iki ayrı odak olayında okumasına
                # neden olur. Satırı seçmek yeterlidir; liste odağı aldığında
                # NVDA seçili satırı doğal olarak bir kez okuyacaktır.
                self.liste.Select(0)
            self.liste.EnsureVisible(0)
        except Exception:
            pass
        # Klasör ve e-posta görünümü aynı liste denetimini kullanır. Liste zaten
        # odaktayken yeniden SetFocus çağrısı yapmak NVDA'nın tek bilgi satırını
        # iki kez okumasına neden olur.
        if not liste_zaten_odakta:
            wx.CallAfter(self.liste.SetFocus)
    except Exception as e:
        hata_kaydet("Liste bilgi satırı gösterilemedi.", e)


def birinci_sutun_basligi(self):
    """Seçili klasöre göre birinci sütun başlığını döndürür."""
    if self.secili_kategori in ("Gönderilen E-postalar", "Taslaklar"):
        return _("Kime")
    return _("Kimden")


def birinci_sutun_basligini_guncelle(self):
    """Gönderilenler ve Taslaklar için liste başlığını Kime olarak günceller."""
    try:
        item = wx.ListItem()
        item.SetText(self.birinci_sutun_basligi())
        self.liste.SetColumn(0, item)
        self.liste.SetColumnWidth(0, 240)
    except Exception as e:
        hata_kaydet("Liste birinci sütun başlığı güncellenemedi.", e)


def eposta_sutunlarini_ayarla(self, onizleme_etkin=False):
    """E-posta görünümü için Kimden/Kime, Konu, Tarih ve isteğe bağlı Ön izleme sütunlarını ayarlar."""
    self.birinci_sutun_basligini_guncelle()
    try:
        konu_item = wx.ListItem()
        konu_item.SetText(_("Konu"))
        self.liste.SetColumn(1, konu_item)
        self.liste.SetColumnWidth(1, 320 if onizleme_etkin else 430)
    except Exception as e:
        hata_kaydet("Liste ikinci sütun başlığı güncellenemedi.", e)
    try:
        tarih_item = wx.ListItem()
        tarih_item.SetText(_("Tarih"))
        self.liste.SetColumn(2, tarih_item)
        self.liste.SetColumnWidth(2, 160)
    except Exception:
        pass
    try:
        onizleme_item = wx.ListItem()
        onizleme_item.SetText(_("Ön izleme") if onizleme_etkin else " ")
        self.liste.SetColumn(3, onizleme_item)
        self.liste.SetColumnWidth(3, 260 if onizleme_etkin else 0)
    except Exception:
        pass


def mesaj_liste_tarihi(self, mesaj):
    """E-posta listesinin üçüncü sütununda gösterilecek kısa tarih-saat metnini döndürür."""
    if not isinstance(mesaj, dict):
        return ""
    metin = liste_tarihi_bicimlendir(mesaj.get("date_header", ""))
    if not metin:
        metin = liste_tarihi_bicimlendir(mesaj.get("internal_date", 0))
    return metin


def mesaj_liste_gosterimi(self, mesaj):
    """E-posta listesinin birinci sütununda gösterilecek metni döndürür."""
    metin = str(mesaj.get("liste_gosterim") or mesaj.get("kimden") or "").strip()
    if mesaj.get("ek_var") and not metin.startswith(EK_VAR_ETIKETI):
        metin = EK_VAR_ETIKETI + metin
    return metin


def okunmamis_sayacini_yerelde_dusur(self, kategori_adi, adet=1):
    """E-posta veya konuşma okunduğunda klasörün bellek içi okunmamış sayacını anında düşürür."""
    try:
        adet = max(0, int(adet or 0))
    except (TypeError, ValueError):
        adet = 0
    if adet <= 0:
        return False
    cache = getattr(self, "_klasor_sayisi_cache", None)
    if not isinstance(cache, dict):
        return False
    degisen_kategoriler = []
    hedefler = []
    if kategori_adi:
        hedefler.append(str(kategori_adi).strip())
    if "Tüm Postalar" in cache and "Tüm Postalar" not in hedefler:
        hedefler.append("Tüm Postalar")
    for hedef in hedefler:
        bilgi = cache.get(hedef)
        if not isinstance(bilgi, dict):
            continue
        mevcut_unseen = bilgi.get("unseen")
        if not isinstance(mevcut_unseen, int) or mevcut_unseen <= 0:
            continue
        yeni_bilgi = dict(bilgi)
        yeni_bilgi["unseen"] = max(0, mevcut_unseen - adet)
        cache[hedef] = yeni_bilgi
        degisen_kategoriler.append(hedef)
    if degisen_kategoriler and callable(getattr(self, "klasor_sayilarini_gorunumde_guncelle", None)):
        try:
            self.klasor_sayilarini_gorunumde_guncelle(degisen_kategoriler)
        except Exception as e:
            hata_kaydet("Okundu sonrası klasör görünümü sayacı güncellenemedi.", e)
    return bool(degisen_kategoriler)


def mesaji_listede_okundu_yap(self, mail_id):
    """Okundu işaretlenen e-postanın listedeki gösterimini ve bellek durumunu günceller."""
    hedef = str(mail_id)
    okunmamis_deseni = r"(?:^|(?<=\s))\d+\s+" + re.escape(_("okunmamış")) + r",\s*"
    for indeks, mesaj in enumerate(self.mailler):
        uidler = {str(uid) for uid in (mesaj.get("ids") or [])}
        if str(mesaj.get("id")) != hedef and hedef not in uidler:
            continue
        mesaj["is_seen"] = True
        mesaj["okunmamis_sayisi"] = 0
        for alan in ("kimden", "liste_gosterim"):
            if alan not in mesaj and alan != "kimden":
                continue
            metin = self.okunmadi_etiketini_kaldir(mesaj.get(alan, ""))
            metin = re.sub(okunmamis_deseni, "", str(metin or ""), count=1)
            mesaj[alan] = metin
        gosterim = self.mesaj_liste_gosterimi(mesaj)
        if str(mesaj.get("id")) in self.isaretliler:
            gosterim = _("[İşaretli] ") + gosterim
        try:
            if sanal_liste_mi(self.liste):
                self.liste.satir_guncelle(indeks, 0, gosterim)
            else:
                self.liste.SetItem(indeks, 0, gosterim)
        except Exception:
            pass
        break


def eposta_modunu_hazirla(self, onizleme_etkin=None):
    """Ana listeyi e-posta görünümü için hazırlar."""
    self.liste_modu = LISTE_MODU_EPOSTA
    self.liste.SetName(_("E-posta listesi"))
    if onizleme_etkin is None:
        try:
            from ..config import onizleme_ayari_yukle
            onizleme_etkin = bool(onizleme_ayari_yukle())
        except Exception:
            onizleme_etkin = False
    eposta_sutunlarini_ayarla(self, onizleme_etkin=bool(onizleme_etkin))
