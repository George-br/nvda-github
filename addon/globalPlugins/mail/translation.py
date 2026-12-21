# -*- coding: utf-8 -*-
"""Engelsiz Mail çeviri ve yapay zekâ yazım düzenleme servisi."""

# NVDA eklenti çevirilerini bu modül için etkinleştir.
try:
    import addonHandler
    addonHandler.initTranslation()
except (ImportError, AttributeError):
    # NVDA dışındaki otomatik testlerde Türkçe kaynak metni aynen kullan.
    _ = lambda metin: metin

import json
import re
import urllib.error
import urllib.parse
import urllib.request

from .errors import MailHatasi


CEVIRI_TURU_GOOGLE = "google"
CEVIRI_TURU_GEMINI = "gemini"
CEVIRI_TURLERI = {
    CEVIRI_TURU_GOOGLE,
    CEVIRI_TURU_GEMINI,
}
VARSAYILAN_CEVIRI_TURU = CEVIRI_TURU_GOOGLE

KAYNAK_DIL_OTOMATIK = "auto"

GOOGLE_CEVIRI_URL = "https://translate.googleapis.com/translate_a/single"
GEMINI_API_TABAN_URL = "https://generativelanguage.googleapis.com/v1beta/models"
GEMINI_MODELLERI = (
    "gemini-2.5-flash",
    "gemini-2.0-flash",
)
GOOGLE_PARCA_SINIRI = 1800
GEMINI_PARCA_SINIRI = 12000
VARSAYILAN_ZAMAN_ASIMI_GOOGLE = 15
VARSAYILAN_ZAMAN_ASIMI_GEMINI = 30
ISTEK_USER_AGENT = "EngelsizMail-NVDA/1.0"


def ceviri_dillerini_al():
    """Desteklenen çeviri dillerini (kod, yerelleştirilmiş ad) listesi olarak döndürür."""
    return [
        ("tr", _("Türkçe")),
        ("en", _("İngilizce")),
        ("de", _("Almanca")),
        ("fr", _("Fransızca")),
        ("es", _("İspanyolca")),
        ("it", _("İtalyanca")),
        ("ru", _("Rusça")),
        ("uk", _("Ukraynaca")),
        ("ar", _("Arapça")),
        ("fa", _("Farsça")),
        ("az", _("Azerbaycanca")),
        ("nl", _("Felemenkçe")),
        ("pt", _("Portekizce")),
        ("pl", _("Lehçe")),
        ("zh-CN", _("Çince (Basitleştirilmiş)")),
        ("ja", _("Japonca")),
        ("ko", _("Korece")),
        ("el", _("Yunanca")),
        ("sv", _("İsveççe")),
        ("no", _("Norveççe")),
        ("da", _("Danca")),
        ("fi", _("Fince")),
        ("cs", _("Çekçe")),
        ("ro", _("Rumence")),
        ("bg", _("Bulgarca")),
        ("hu", _("Macarca")),
        ("he", _("İbranice")),
        ("hi", _("Hintçe")),
        ("id", _("Endonezce")),
        ("vi", _("Vietnamca")),
        ("th", _("Tayca")),
        ("sr", _("Sırpça")),
        ("hr", _("Hırvatça")),
        ("bs", _("Boşnakça")),
        ("sq", _("Arnavutça")),
        ("ka", _("Gürcüce")),
        ("kk", _("Kazakça")),
        ("uz", _("Özbekçe")),
    ]


def desteklenen_dil_kodlari():
    """Desteklenen hedef dil kodlarının kümesini döndürür."""
    return {kod for kod, _ad in ceviri_dillerini_al()}


def dil_adini_al(dil_kodu):
    """Dil kodunun okunabilir adını döndürür."""
    kod = str(dil_kodu or "").strip()
    if kod == KAYNAK_DIL_OTOMATIK:
        return _("Otomatik")
    for aday_kod, ad in ceviri_dillerini_al():
        if aday_kod.lower() == kod.lower():
            return ad
    return kod


def dil_kodunu_duzenle(dil_kodu, otomatik_izin=False, varsayilan="tr"):
    """Verilen dil kodunu desteklenen biçime normalleştirir."""
    kod = str(dil_kodu or "").strip()
    if not kod:
        return varsayilan
    if otomatik_izin and kod.lower() == KAYNAK_DIL_OTOMATIK:
        return KAYNAK_DIL_OTOMATIK
    kod_esleme = {aday.lower(): aday for aday, _ad in ceviri_dillerini_al()}
    normalize = kod.replace("_", "-")
    if normalize.lower() in kod_esleme:
        return kod_esleme[normalize.lower()]
    ana_kod = normalize.split("-", 1)[0].lower()
    if ana_kod in kod_esleme:
        return kod_esleme[ana_kod]
    if ana_kod == "zh":
        return "zh-CN"
    return varsayilan


def varsayilan_hedef_dil_kodu():
    """NVDA'nın etkin arayüz diline göre varsayılan hedef dil kodunu döndürür."""
    try:
        import languageHandler
        nvda_dili = languageHandler.getLanguage()
    except Exception:
        nvda_dili = ""
    if not nvda_dili:
        return "tr"
    return dil_kodunu_duzenle(nvda_dili, otomatik_izin=False, varsayilan="tr")


def ceviri_turunu_duzenle(deger, varsayilan=VARSAYILAN_CEVIRI_TURU):
    """Çeviri sağlayıcı türünü doğrular."""
    temiz = str(deger or "").strip().lower()
    if temiz in CEVIRI_TURLERI:
        return temiz
    return varsayilan


def metni_parcala(metin, azami_uzunluk=GOOGLE_PARCA_SINIRI):
    """Uzun metni paragraf, satır ve cümle sınırlarını koruyarak parçalara böler."""
    metin = str(metin or "")
    if not metin:
        return []
    azami = max(200, int(azami_uzunluk or GOOGLE_PARCA_SINIRI))
    if len(metin) <= azami:
        return [metin]

    parcalar = []
    kalan = metin
    while len(kalan) > azami:
        dilim = kalan[:azami]
        bolme = -1
        for ayirici in ("\n\n", "\n", ". ", "! ", "? ", "; ", " "):
            konum = dilim.rfind(ayirici)
            if konum >= azami // 3:
                bolme = konum + len(ayirici)
                break
        if bolme <= 0:
            bolme = azami
        parcalar.append(kalan[:bolme])
        kalan = kalan[bolme:]
    if kalan:
        parcalar.append(kalan)
    return parcalar


def _google_parca_cevir(parca, kaynak_dil, hedef_dil, zaman_asimi):
    if not parca or not parca.strip():
        return parca
    sorgu = urllib.parse.urlencode(
        {
            "client": "gtx",
            "sl": kaynak_dil,
            "tl": hedef_dil,
            "dt": "t",
        }
    )
    url = f"{GOOGLE_CEVIRI_URL}?{sorgu}"
    govde = urllib.parse.urlencode({"q": parca}).encode("utf-8")
    istek = urllib.request.Request(
        url,
        data=govde,
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
            "User-Agent": ISTEK_USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit:
            ham = yanit.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise MailHatasi(
                _("Google Translate şu an çok fazla istek nedeniyle geçici olarak kısıtlandı. Bir süre sonra tekrar deneyin.")
            ) from e
        raise MailHatasi(
            _("Google Translate hizmeti hata döndürdü (HTTP {0}).").format(e.code)
        ) from e
    except urllib.error.URLError as e:
        raise MailHatasi(
            _("Google Translate hizmetine bağlanılamadı. İnternet bağlantınızı kontrol edin.")
        ) from e
    except TimeoutError as e:
        raise MailHatasi(
            _("Google Translate isteği zaman aşımına uğradı. Lütfen tekrar deneyin.")
        ) from e
    except Exception as e:
        raise MailHatasi(
            _("Google Translate çevirisi sırasında beklenmeyen bir hata oluştu.")
        ) from e

    try:
        veri = json.loads(ham)
    except Exception as e:
        raise MailHatasi(_("Google Translate yanıtı okunamadı.")) from e

    if not isinstance(veri, list) or not veri or not isinstance(veri[0], list):
        raise MailHatasi(_("Google Translate geçerli bir çeviri döndürmedi."))

    parcalar = []
    for oge in veri[0]:
        if isinstance(oge, list) and oge and oge[0] is not None:
            parcalar.append(str(oge[0]))
    return "".join(parcalar)


def google_ile_cevir(
    metin,
    kaynak_dil=KAYNAK_DIL_OTOMATIK,
    hedef_dil=None,
    zaman_asimi=VARSAYILAN_ZAMAN_ASIMI_GOOGLE,
):
    """Verilen metni Google Translate ile çevirir."""
    metin = str(metin or "")
    if not metin.strip():
        raise MailHatasi(_("Çevrilecek metin boş."))
    kaynak = dil_kodunu_duzenle(kaynak_dil, otomatik_izin=True, varsayilan=KAYNAK_DIL_OTOMATIK)
    hedef = dil_kodunu_duzenle(hedef_dil or varsayilan_hedef_dil_kodu(), otomatik_izin=False, varsayilan="tr")

    sonuclar = []
    for parca in metni_parcala(metin, GOOGLE_PARCA_SINIRI):
        sonuclar.append(_google_parca_cevir(parca, kaynak, hedef, zaman_asimi))
    return "".join(sonuclar).strip()


def _gemini_istek_gonder(api_anahtari, istem_metni, zaman_asimi=VARSAYILAN_ZAMAN_ASIMI_GEMINI):
    anahtar = str(api_anahtari or "").strip()
    if not anahtar:
        raise MailHatasi(
            _("AI Çeviri için Gemini API anahtarı girilmemiş. Lütfen Ayarlar > Çeviri penceresinden API anahtarınızı girin.")
        )

    govde = json.dumps(
        {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": istem_metni}],
                }
            ],
            "generationConfig": {
                "temperature": 0.2,
            },
        }
    ).encode("utf-8")

    son_hata = None
    for model in GEMINI_MODELLERI:
        url = f"{GEMINI_API_TABAN_URL}/{model}:generateContent"
        istek = urllib.request.Request(
            url,
            data=govde,
            headers={
                "Content-Type": "application/json; charset=utf-8",
                "x-goog-api-key": anahtar,
                "User-Agent": ISTEK_USER_AGENT,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(istek, timeout=zaman_asimi) as yanit:
                ham = yanit.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            hata_govdesi = ""
            try:
                hata_govdesi = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            if e.code == 404:
                son_hata = e
                continue
            if e.code in (400, 401, 403):
                if "API_KEY_INVALID" in hata_govdesi or e.code in (401, 403):
                    raise MailHatasi(
                        _("Gemini API anahtarı geçersiz veya yetkisiz. Lütfen Ayarlar > Çeviri penceresinden anahtarınızı kontrol edin.")
                    ) from e
                raise MailHatasi(
                    _("Gemini API isteği reddedildi (HTTP {0}). API anahtarınızı ve ayarlarınızı kontrol edin.").format(e.code)
                ) from e
            if e.code == 429:
                raise MailHatasi(
                    _("Gemini API kullanım kotası veya hız sınırı aşıldı. Bir süre sonra tekrar deneyin.")
                ) from e
            raise MailHatasi(
                _("Gemini API hizmeti hata döndürdü (HTTP {0}).").format(e.code)
            ) from e
        except urllib.error.URLError as e:
            raise MailHatasi(
                _("Gemini API hizmetine bağlanılamadı. İnternet bağlantınızı kontrol edin.")
            ) from e
        except TimeoutError as e:
            raise MailHatasi(
                _("Gemini API isteği zaman aşımına uğradı. Lütfen tekrar deneyin.")
            ) from e
        except Exception as e:
            raise MailHatasi(
                _("Gemini API isteği sırasında beklenmeyen bir hata oluştu.")
            ) from e

        try:
            veri = json.loads(ham)
        except Exception as e:
            raise MailHatasi(_("Gemini API yanıtı okunamadı.")) from e

        adaylar = veri.get("candidates") if isinstance(veri, dict) else None
        if not adaylar or not isinstance(adaylar, list):
            raise MailHatasi(_("Gemini API geçerli bir yanıt döndürmedi."))

        parcalar = []
        icerik = adaylar[0].get("content", {}) if isinstance(adaylar[0], dict) else {}
        for bolum in icerik.get("parts", []) if isinstance(icerik, dict) else []:
            if isinstance(bolum, dict) and bolum.get("text"):
                parcalar.append(str(bolum["text"]))
        sonuc = "".join(parcalar).strip()
        if not sonuc:
            raise MailHatasi(_("Gemini API boş yanıt döndürdü."))
        return sonuc

    raise MailHatasi(_("Uygun Gemini modeli bulunamadı. Lütfen daha sonra tekrar deneyin.")) from son_hata


def _gemini_ceviri_istemi_olustur(metin, kaynak_dil, hedef_dil):
    hedef_ad = dil_adini_al(hedef_dil)
    if kaynak_dil == KAYNAK_DIL_OTOMATIK:
        kaynak_bilgisi = "Kaynak dili otomatik olarak algıla."
    else:
        kaynak_bilgisi = f"Kaynak dil: {dil_adini_al(kaynak_dil)} ({kaynak_dil})."

    return (
        "Sen profesyonel bir e-posta çevirmenisin.\n"
        f"{kaynak_bilgisi}\n"
        f"Hedef dil: {hedef_ad} ({hedef_dil}).\n"
        "Kurallar:\n"
        "1. Verilen e-posta metnini hedef dile doğal, akıcı ve bağlama uygun biçimde çevir.\n"
        "2. Kaynak metindeki yazım yanlışlarını, harf hatalarını ve noktalama eksiklerini içeriğe ve anlama müdahale etmeden düzelterek çevir.\n"
        "3. E-postanın içeriğini, anlamını, bağlantıları (URL), e-posta adreslerini ve paragraf düzenini koru; yeni bilgi ekleme veya içerik çıkarma.\n"
        "4. Yalnızca çevrilmiş metni döndür. Açıklama, başlık, giriş/kapanış notu veya kod bloğu işareti ekleme.\n\n"
        "Metin:\n"
        f"{metin}"
    )


def _gemini_duzenleme_istemi_olustur(metin):
    return (
        "Sen titiz bir yazım ve noktalama düzeltmenisin.\n"
        "Kurallar:\n"
        "1. Aşağıdaki e-posta metninin dilini kesinlikle değiştirme; aynı dilde bırak.\n"
        "2. Yalnızca yanlış yazılmış kelimeleri, harf hatalarını ve noktalama işaretlerini düzelt.\n"
        "3. E-postanın içeriğine, anlamına, üslubuna, bağlantılara (URL), e-posta adreslerine ve paragraf yapısına müdahale etme; yeni cümle veya bilgi ekleme, mevcut bilgileri çıkarma.\n"
        "4. Yalnızca düzeltilmiş e-posta metnini döndür. Açıklama, özet, giriş/kapanış notu veya kod bloğu işareti ekleme.\n\n"
        "Metin:\n"
        f"{metin}"
    )


def gemini_ile_cevir(
    metin,
    api_anahtari,
    kaynak_dil=KAYNAK_DIL_OTOMATIK,
    hedef_dil=None,
    zaman_asimi=VARSAYILAN_ZAMAN_ASIMI_GEMINI,
):
    """Verilen metni Gemini API ile yazım/noktalama düzeltmeli olarak çevirir."""
    metin = str(metin or "")
    if not metin.strip():
        raise MailHatasi(_("Çevrilecek metin boş."))
    kaynak = dil_kodunu_duzenle(kaynak_dil, otomatik_izin=True, varsayilan=KAYNAK_DIL_OTOMATIK)
    hedef = dil_kodunu_duzenle(hedef_dil or varsayilan_hedef_dil_kodu(), otomatik_izin=False, varsayilan="tr")

    sonuclar = []
    for parca in metni_parcala(metin, GEMINI_PARCA_SINIRI):
        istem = _gemini_ceviri_istemi_olustur(parca, kaynak, hedef)
        sonuclar.append(_gemini_istek_gonder(api_anahtari, istem, zaman_asimi=zaman_asimi))
    return "\n\n".join(s for s in sonuclar if s).strip()


def gemini_ile_duzenle(metin, api_anahtari, zaman_asimi=VARSAYILAN_ZAMAN_ASIMI_GEMINI):
    """Yazılan e-postadaki kelime ve noktalama yanlışlarını içeriğe müdahale etmeden düzeltir."""
    metin = str(metin or "")
    if not metin.strip():
        raise MailHatasi(_("Düzenlenecek metin boş."))

    sonuclar = []
    for parca in metni_parcala(metin, GEMINI_PARCA_SINIRI):
        istem = _gemini_duzenleme_istemi_olustur(parca)
        sonuclar.append(_gemini_istek_gonder(api_anahtari, istem, zaman_asimi=zaman_asimi))
    return "\n\n".join(s for s in sonuclar if s).strip()


def gemini_baglantisini_test_et(api_anahtari, zaman_asimi=15):
    """Girilen Gemini API anahtarının çalışıp çalışmadığını test eder."""
    _gemini_istek_gonder(
        api_anahtari,
        "Sadece 'OK' yaz.",
        zaman_asimi=zaman_asimi,
    )
    return True, _("Bağlantı başarılı. Gemini API anahtarı çalışıyor.")


def metni_cevir(metin, ayarlar=None, kaynak_dil=None, hedef_dil=None):
    """Kayıtlı (veya verilen) çeviri ayarlarına göre metni çevirir."""
    if ayarlar is None:
        from .config import ceviri_ayarlari_yukle
        ayarlar = ceviri_ayarlari_yukle()
    tur = ceviri_turunu_duzenle(ayarlar.get("ceviri_turu"))
    kaynak = kaynak_dil or ayarlar.get("kaynak_dil") or KAYNAK_DIL_OTOMATIK
    hedef = hedef_dil or ayarlar.get("hedef_dil") or varsayilan_hedef_dil_kodu()
    if tur == CEVIRI_TURU_GEMINI:
        return gemini_ile_cevir(
            metin,
            api_anahtari=ayarlar.get("gemini_api_anahtari", ""),
            kaynak_dil=kaynak,
            hedef_dil=hedef,
        )
    return google_ile_cevir(metin, kaynak_dil=kaynak, hedef_dil=hedef)


def eposta_metnini_duzenle(metin, ayarlar=None):
    """Kayıtlı (veya verilen) Gemini API anahtarı ile e-posta yazım ve noktalamasını düzeltir."""
    if ayarlar is None:
        from .config import ceviri_ayarlari_yukle
        ayarlar = ceviri_ayarlari_yukle()
    anahtar = str(ayarlar.get("gemini_api_anahtari", "") or "").strip()
    if not anahtar:
        raise MailHatasi(
            _("Mailimi Düzenle özelliği için Gemini API anahtarı gerekiyor. Lütfen Ayarlar > Çeviri penceresinden AI Çeviri seçip API anahtarınızı girin.")
        )
    return gemini_ile_duzenle(metin, api_anahtari=anahtar)
