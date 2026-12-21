# -*- coding: utf-8 -*-
"""Yerel e-posta şablonları depolama ve doğrulama yardımcıları."""


# NVDA eklenti çevirilerini bu modül için etkinleştir.
try:
    import addonHandler
    addonHandler.initTranslation()
except (ImportError, AttributeError):
    # NVDA dışındaki otomatik testlerde Türkçe kaynak metni aynen kullan.
    _ = lambda metin: metin

import os

import globalVars

from .errors import MailHatasi
from .storage import guvenli_json_oku, guvenli_json_yaz, json_islemi

AZAMI_SABLON_SAYISI = 200
SABLONLAR_DOSYASI = os.path.join(
    globalVars.appArgs.configPath, "engelsiz-mail", "sablonlar.json"
)


def sablon_anahtari(sablon):
    """Şablon kaydını karşılaştırmak için adını küçük harfe çevirir."""
    return str((sablon or {}).get("ad", "")).strip().casefold()


def sablon_gorunen_ad(sablon):
    """Şablonun listede okunacak kısa başlığını döndürür."""
    ad = str((sablon or {}).get("ad", "")).strip()
    konu = str((sablon or {}).get("konu", "")).strip()
    if konu and konu.casefold() != ad.casefold():
        return f"{ad} - {konu}"
    return ad


def _sablon_temizle(kayit):
    if not isinstance(kayit, dict):
        return None
    ad = str(kayit.get("ad", "")).strip()
    if not ad:
        return None
    kime = str(kayit.get("kime", "")).strip()
    bilgi = str(kayit.get("bilgi", "")).strip()
    gizli = str(kayit.get("gizli", "")).strip()
    konu = str(kayit.get("konu", "")).strip()
    icerik = str(kayit.get("icerik", ""))
    if not konu and not icerik.strip():
        return None
    return {
        "ad": ad,
        "kime": kime,
        "bilgi": bilgi,
        "gizli": gizli,
        "konu": konu,
        "icerik": icerik,
    }


def sablonlari_yukle(kesin=False):
    """Kayıtlı yerel şablonları alfabetik sırayla yükler."""
    veriler = guvenli_json_oku(SABLONLAR_DOSYASI, [], kesin=kesin)
    if not isinstance(veriler, list):
        return []
    sablonlar = []
    gorulen = set()
    for kayit in veriler:
        sablon = _sablon_temizle(kayit)
        if not sablon:
            continue
        anahtar = sablon_anahtari(sablon)
        if not anahtar or anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        sablonlar.append(sablon)
    sablonlar.sort(key=lambda s: s["ad"].casefold())
    return sablonlar[:AZAMI_SABLON_SAYISI]


def sablonlari_kaydet(sablonlar):
    """Şablon listesini temizleyip JSON dosyasına yazar."""
    temiz = []
    gorulen = set()
    for kayit in sablonlar or []:
        sablon = _sablon_temizle(kayit)
        if not sablon:
            continue
        anahtar = sablon_anahtari(sablon)
        if not anahtar or anahtar in gorulen:
            continue
        gorulen.add(anahtar)
        temiz.append(sablon)
    temiz.sort(key=lambda s: s["ad"].casefold())
    return guvenli_json_yaz(SABLONLAR_DOSYASI, temiz[:AZAMI_SABLON_SAYISI])


@json_islemi
def sablon_ekle_veya_guncelle(sablon, eski_ad=None):
    """Yeni şablon ekler veya aynı ada sahip şablonu günceller."""
    ad = str((sablon or {}).get("ad", "")).strip()
    if not ad:
        raise MailHatasi(_("Lütfen bir şablon adı yazın."))
    konu = str((sablon or {}).get("konu", "")).strip()
    icerik = str((sablon or {}).get("icerik", ""))
    if not konu and not icerik.strip():
        raise MailHatasi(_("Lütfen konu veya içerik alanlarından en az birini doldurun."))
    yeni = {
        "ad": ad,
        "kime": str((sablon or {}).get("kime", "")).strip(),
        "bilgi": str((sablon or {}).get("bilgi", "")).strip(),
        "gizli": str((sablon or {}).get("gizli", "")).strip(),
        "konu": konu,
        "icerik": icerik,
    }
    try:
        mevcutlar = sablonlari_yukle(kesin=True)
    except OSError:
        return False
    eski_anahtar = str(eski_ad or "").strip().casefold()
    yeni_anahtar = sablon_anahtari(yeni)
    sonuc = []
    eklendi = False
    for mevcut in mevcutlar:
        mevcut_anahtar = sablon_anahtari(mevcut)
        if eski_anahtar and mevcut_anahtar == eski_anahtar:
            if not eklendi:
                sonuc.append(yeni)
                eklendi = True
            continue
        if mevcut_anahtar == yeni_anahtar:
            if not eklendi:
                sonuc.append(yeni)
                eklendi = True
            continue
        sonuc.append(mevcut)
    if not eklendi:
        if len(sonuc) >= AZAMI_SABLON_SAYISI:
            raise MailHatasi(
                _("En fazla {0} şablon kaydedilebilir.").format(AZAMI_SABLON_SAYISI)
            )
        sonuc.append(yeni)
    return sablonlari_kaydet(sonuc)


@json_islemi
def sablon_sil(ad):
    """Verilen ada sahip şablonu siler."""
    hedef = str(ad or "").strip().casefold()
    if not hedef:
        return False
    try:
        mevcutlar = sablonlari_yukle(kesin=True)
    except OSError:
        return False
    kalan = [s for s in mevcutlar if sablon_anahtari(s) != hedef]
    if len(kalan) == len(mevcutlar):
        return False
    return sablonlari_kaydet(kalan)
