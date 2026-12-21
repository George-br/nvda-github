# -*- coding: utf-8 -*-
"""Engelsiz Mail - ana pencere için wx.LC_VIRTUAL tabanlı sanal liste bileşeni."""

import wx

try:
    from ..logger import hata_kaydet
except Exception:
    def hata_kaydet(*_args, **_kwargs):
        pass

SUTUN_SAYISI = 4


def _satiri_normallestir(satir):
    """Satır verisini her zaman 4 sütunlu metin demetine dönüştürür."""
    if isinstance(satir, str):
        degerler = [satir]
    else:
        degerler = [str(hucre or "") for hucre in (satir or ())]
    if len(degerler) < SUTUN_SAYISI:
        degerler.extend([""] * (SUTUN_SAYISI - len(degerler)))
    return tuple(degerler[:SUTUN_SAYISI])


def sanal_liste_mi(liste):
    """Verilen liste denetiminin SanalListe arayüzünü destekleyip desteklemediğini döndürür."""
    return bool(
        liste is not None
        and callable(getattr(liste, "satirlari_ayarla", None))
        and callable(getattr(liste, "satir_guncelle", None))
    )


_LIST_CTRL_TABAN = getattr(wx, "ListCtrl", object)


class SanalListe(_LIST_CTRL_TABAN):
    """Veriyi Python belleğinde tutup Windows/NVDA'ya isteğe bağlı sunan sanal liste."""

    def __init__(self, parent, id=None, style=None):
        if style is None:
            style = (
                getattr(wx, "LC_REPORT", 0x20)
                | getattr(wx, "LC_SINGLE_SEL", 0x2000)
                | getattr(wx, "LC_VIRTUAL", 0x200)
            )
        else:
            style = style | getattr(wx, "LC_VIRTUAL", 0x200)
        if id is None:
            id = getattr(wx, "ID_ANY", -1)
        super().__init__(parent, id=id, style=style)
        self._satirlar = []

    def OnGetItemText(self, item, column):
        """Windows ve NVDA istediğinde ilgili hücre metnini O(1) sürede döndürür."""
        if 0 <= item < len(self._satirlar) and 0 <= column < SUTUN_SAYISI:
            return self._satirlar[item][column]
        return ""

    def satirlari_al(self):
        """Geçerli satır demetlerinin kopyasını döndürür."""
        return list(self._satirlar)

    def satir_metni(self, indeks, sutun=0):
        """Belirtilen satır ve sütundaki metni güvenle döndürür."""
        return self.OnGetItemText(indeks, sutun)

    def satirlari_ayarla(self, yeni_satirlar):
        """Tüm satır modelini günceller; yalnızca değişen satırları yeniler."""
        normallesmis = [_satiri_normallestir(satir) for satir in (yeni_satirlar or ())]
        eski_satirlar = self._satirlar
        eski_sayi = len(eski_satirlar)
        yeni_sayi = len(normallesmis)

        try:
            mevcut_denetim_sayisi = int(self.GetItemCount())
        except Exception:
            mevcut_denetim_sayisi = eski_sayi

        if normallesmis == eski_satirlar and mevcut_denetim_sayisi == yeni_sayi:
            return False

        self._satirlar = normallesmis

        try:
            if yeni_sayi != mevcut_denetim_sayisi:
                self.SetItemCount(yeni_sayi)
                if yeni_sayi > 0:
                    self.RefreshItems(0, yeni_sayi - 1)
                return True

            if yeni_sayi == 0:
                return True

            degisen_indeksler = [
                i for i in range(yeni_sayi) if eski_satirlar[i] != normallesmis[i]
            ]
            if not degisen_indeksler:
                return False

            if len(degisen_indeksler) <= 10 and hasattr(self, "RefreshItem"):
                for indeks in degisen_indeksler:
                    self.RefreshItem(indeks)
            else:
                self.RefreshItems(degisen_indeksler[0], degisen_indeksler[-1])
        except Exception as e:
            hata_kaydet("Sanal liste satırları güncellenemedi.", e)
        return True

    def satir_guncelle(self, indeks, sutun, metin):
        """Tek bir hücreyi listeyi yıkmadan günceller ve yalnızca o satırı yeniler."""
        if not (0 <= indeks < len(self._satirlar)) or not (0 <= sutun < SUTUN_SAYISI):
            return False
        yeni_metin = str(metin or "")
        mevcut_satir = self._satirlar[indeks]
        if mevcut_satir[sutun] == yeni_metin:
            return False
        guncel = list(mevcut_satir)
        guncel[sutun] = yeni_metin
        self._satirlar[indeks] = tuple(guncel)
        try:
            if hasattr(self, "RefreshItem"):
                self.RefreshItem(indeks)
            else:
                self.RefreshItems(indeks, indeks)
        except Exception as e:
            hata_kaydet("Sanal liste satırı yenilenemedi.", e)
        return True


    def sutunu_toplu_guncelle(self, sutun, degerler):
        """Belirtilen sütunu tek geçişte günceller ve değişen aralığı tek seferde yeniler."""
        if not (0 <= sutun < SUTUN_SAYISI):
            return False
        limit = min(len(self._satirlar), len(degerler or ()))
        ilk_degisen = None
        son_degisen = None
        for i in range(limit):
            yeni_metin = str(degerler[i] or "")
            mevcut_satir = self._satirlar[i]
            if mevcut_satir[sutun] != yeni_metin:
                guncel = list(mevcut_satir)
                guncel[sutun] = yeni_metin
                self._satirlar[i] = tuple(guncel)
                if ilk_degisen is None:
                    ilk_degisen = i
                son_degisen = i
        if ilk_degisen is None:
            return False
        try:
            if ilk_degisen == son_degisen and hasattr(self, "RefreshItem"):
                self.RefreshItem(ilk_degisen)
            else:
                self.RefreshItems(ilk_degisen, son_degisen)
        except Exception as e:
            hata_kaydet("Sanal liste sütunu toplu yenilenemedi.", e)
        return True

    def satirlari_kaldir(self, indeksler):
        """Birden fazla satırı tek hamlede modelden çıkarır ve sanal sayacı günceller."""
        silinecekler = sorted(
            {
                int(i)
                for i in (indeksler or ())
                if 0 <= int(i) < len(self._satirlar)
            }
        )
        if not silinecekler:
            return False
        silinecek_kume = set(silinecekler)
        self._satirlar = [
            satir for i, satir in enumerate(self._satirlar) if i not in silinecek_kume
        ]
        yeni_sayi = len(self._satirlar)
        try:
            self.SetItemCount(yeni_sayi)
            if yeni_sayi > 0:
                baslangic = min(silinecekler[0], yeni_sayi - 1)
                self.RefreshItems(baslangic, yeni_sayi - 1)
        except Exception as e:
            hata_kaydet("Sanal listeden satırlar kaldırılamadı.", e)
        return True

    def temizle(self):
        """Tüm satırları temizler."""
        if not self._satirlar:
            try:
                if int(self.GetItemCount()) == 0:
                    return False
            except Exception:
                return False
        self._satirlar = []
        try:
            self.SetItemCount(0)
        except Exception as e:
            hata_kaydet("Sanal liste temizlenemedi.", e)
        return True
