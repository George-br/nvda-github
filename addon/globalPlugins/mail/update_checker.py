# -*- coding: utf-8 -*-
"""Engelsiz Mail - GitHub update.json üzerinden manuel güncelleme denetimi ve indirme."""

try:
    import addonHandler
    addonHandler.initTranslation()
except (ImportError, AttributeError):
    _ = lambda metin: metin

import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request

try:
    import winreg
except ImportError:
    winreg = None

from .attachments import benzersiz_yol
from .errors import MailHatasi
from .logger import hata_kaydet
from .version import EKLENTI_SURUMU

GUNCELLEME_JSON_URL = (
    "https://raw.githubusercontent.com/MehmetAykurt/engelsiz-mail/main/update.json"
)
GUNCELLEME_ZAMAN_ASIMI_SN = 15
INDIRME_ZAMAN_ASIMI_SN = 60
INDIRME_PARCA_BOYUTU = 64 * 1024
AZAMI_EKLENTI_BOYUTU = 50 * 1024 * 1024
INDIRILENLER_KAYIT_DEGERI = "{374DE290-123F-4565-9164-39C4925E467B}"


def surum_parcala(surum_metni):
    """Noktalı sürüm dizesini karşılaştırılabilir tam sayı demetine dönüştürür."""
    if not surum_metni or not isinstance(surum_metni, str):
        return ()
    temiz = surum_metni.strip()
    if temiz.lower().startswith("v"):
        temiz = temiz[1:].strip()
    if not temiz:
        return ()
    parcalar = []
    for parca in temiz.split("."):
        parca = parca.strip()
        if not parca.isdigit():
            return ()
        parcalar.append(int(parca))
    return tuple(parcalar)


def yeni_surum_var_mi(mevcut_surum, uzak_surum):
    """Uzak sürüm mevcut sürümden kesin olarak yeniyse True döndürür."""
    mevcut = surum_parcala(mevcut_surum)
    uzak = surum_parcala(uzak_surum)
    if not mevcut or not uzak:
        return False
    uzunluk = max(len(mevcut), len(uzak))
    mevcut_esit = mevcut + (0,) * (uzunluk - len(mevcut))
    uzak_esit = uzak + (0,) * (uzunluk - len(uzak))
    return uzak_esit > mevcut_esit


def guvenli_indirme_baglantisi_mi(url):
    """Yalnızca geçerli ve güvenli HTTPS indirme bağlantılarına izin verir."""
    if not url or not isinstance(url, str):
        return False
    temiz = url.strip()
    if not temiz or any(ch.isspace() for ch in temiz):
        return False
    try:
        ayrik = urllib.parse.urlsplit(temiz)
    except Exception:
        return False
    return ayrik.scheme.lower() == "https" and bool(ayrik.netloc)


def indirilenler_klasorunu_al():
    """Kullanıcının İndirilenler klasörünün yolunu döndürür."""
    if winreg is not None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as anahtar:
                deger, _kayit_turu = winreg.QueryValueEx(
                    anahtar, INDIRILENLER_KAYIT_DEGERI
                )
            yol = os.path.abspath(os.path.expandvars(str(deger)))
            if os.path.isdir(yol):
                return yol
        except (OSError, TypeError, ValueError):
            pass
    varsayilan = os.path.join(os.path.expanduser("~"), "Downloads")
    if os.path.isdir(varsayilan):
        return varsayilan
    raise MailHatasi(_("İndirilenler klasörü bulunamadı."))


def indirme_dosya_adini_al(url):
    """İndirme bağlantısından güvenli .nvda-addon dosya adını çıkarır."""
    try:
        dosya_adi = os.path.basename(
            urllib.parse.unquote(urllib.parse.urlsplit(str(url or "").strip()).path)
        )
    except (TypeError, ValueError) as e:
        raise MailHatasi(_("İndirilecek dosyanın adı alınamadı.")) from e
    if (
        not dosya_adi
        or dosya_adi in (".", "..")
        or not dosya_adi.lower().endswith(".nvda-addon")
    ):
        raise MailHatasi(_("Bağlantı geçerli bir NVDA eklenti dosyasına ait değil."))
    return dosya_adi


def _sha256_degerini_kontrol_et(deger):
    temiz = str(deger or "").strip().lower()
    if not temiz:
        return ""
    if len(temiz) != 64 or any(ch not in "0123456789abcdef" for ch in temiz):
        raise MailHatasi(_("Güncelleme doğrulama bilgisi geçersiz."))
    return temiz


def guncelleme_bilgisini_getir(
    url=GUNCELLEME_JSON_URL,
    zaman_asimi=GUNCELLEME_ZAMAN_ASIMI_SN,
    mevcut_surum=EKLENTI_SURUMU,
    acici=None,
):
    """GitHub üzerindeki update.json dosyasını indirip sürüm karşılaştırması yapar."""
    istek = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"EngelsizMail/{mevcut_surum}",
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    acici_fn = acici or urllib.request.urlopen
    try:
        with acici_fn(istek, timeout=zaman_asimi) as yanit:
            ham = yanit.read()
    except urllib.error.HTTPError as e:
        hata_kaydet("Güncelleme bilgisi HTTP hatası verdi.", e)
        raise MailHatasi(
            _("Güncelleme sunucusundan yanıt alınamadı (HTTP {0}).").format(e.code)
        )
    except urllib.error.URLError as e:
        hata_kaydet("Güncelleme sunucusuna bağlanılamadı.", e)
        raise MailHatasi(
            _("Güncelleme sunucusuna bağlanılamadı. İnternet bağlantınızı denetleyin.")
        )
    except TimeoutError as e:
        hata_kaydet("Güncelleme denetimi zaman aşımına uğradı.", e)
        raise MailHatasi(
            _("Güncelleme denetimi zaman aşımına uğradı. Lütfen yeniden deneyin.")
        )
    except Exception as e:
        hata_kaydet("Güncelleme bilgisi okunamadı.", e)
        raise MailHatasi(
            _("Güncelleme bilgisi alınırken bir hata oluştu.")
        )

    try:
        metin = ham.decode("utf-8-sig") if isinstance(ham, (bytes, bytearray)) else str(ham)
        veri = json.loads(metin)
    except Exception as e:
        hata_kaydet("Güncelleme JSON verisi ayrıştırılamadı.", e)
        raise MailHatasi(_("Güncelleme bilgisi geçersiz biçimde döndü."))

    if not isinstance(veri, dict):
        raise MailHatasi(_("Güncelleme bilgisi geçersiz biçimde döndü."))

    uzak_surum = str(veri.get("surum", "") or "").strip()
    if not surum_parcala(uzak_surum):
        raise MailHatasi(_("Güncelleme dosyasında geçerli bir sürüm bilgisi bulunamadı."))

    link = str(veri.get("link", "") or "").strip()
    sha256 = str(veri.get("sha256", "") or "").strip()
    aciklama = str(veri.get("aciklama", "") or "").strip()
    guncelleme_var = yeni_surum_var_mi(str(mevcut_surum or "").strip(), uzak_surum)

    if guncelleme_var and not guvenli_indirme_baglantisi_mi(link):
        raise MailHatasi(_("Güncelleme indirme bağlantısı geçerli veya güvenli değil."))

    return {
        "guncelleme_var": guncelleme_var,
        "mevcut_surum": str(mevcut_surum or "").strip(),
        "yeni_surum": uzak_surum,
        "link": link,
        "sha256": sha256,
        "aciklama": aciklama,
    }


def guncelleme_paketini_indir(
    url,
    beklenen_sha256="",
    hedef_klasor=None,
    zaman_asimi=INDIRME_ZAMAN_ASIMI_SN,
    mevcut_surum=EKLENTI_SURUMU,
    acici=None,
):
    """Yeni sürüm paketini İndirilenler klasörüne indirir ve SHA-256 doğrulaması yapar."""
    if not guvenli_indirme_baglantisi_mi(url):
        raise MailHatasi(_("Güncelleme indirme bağlantısı geçerli veya güvenli değil."))

    dosya_adi = indirme_dosya_adini_al(url)
    dogrulanmis_sha256 = _sha256_degerini_kontrol_et(beklenen_sha256)
    klasor = hedef_klasor or indirilenler_klasorunu_al()
    if not os.path.isdir(klasor):
        raise MailHatasi(_("İndirilenler klasörü bulunamadı."))

    hedef_yol = benzersiz_yol(klasor, dosya_adi)
    gecici_yol = None
    istek = urllib.request.Request(
        url.strip(),
        headers={"User-Agent": f"EngelsizMail/{mevcut_surum}"},
    )
    acici_fn = acici or urllib.request.urlopen

    try:
        with acici_fn(istek, timeout=zaman_asimi) as yanit:
            geturl = getattr(yanit, "geturl", None)
            if callable(geturl):
                son_url = geturl()
                if son_url and not guvenli_indirme_baglantisi_mi(son_url):
                    raise MailHatasi(
                        _("Güncelleme indirme bağlantısı geçerli veya güvenli değil.")
                    )

            basliklar = getattr(yanit, "headers", None)
            bildirilen_boyut = 0
            if basliklar is not None:
                try:
                    bildirilen_boyut = int(basliklar.get("Content-Length", "0") or 0)
                except (TypeError, ValueError):
                    bildirilen_boyut = 0
            if bildirilen_boyut > AZAMI_EKLENTI_BOYUTU:
                raise MailHatasi(_("Eklenti dosyası beklenenden büyük."))

            ozet = hashlib.sha256()
            toplam = 0
            with tempfile.NamedTemporaryFile(
                mode="wb",
                prefix="engelsiz_mail_update_",
                suffix=".part",
                dir=klasor,
                delete=False,
            ) as gecici_dosya:
                gecici_yol = gecici_dosya.name
                while True:
                    parca = yanit.read(INDIRME_PARCA_BOYUTU)
                    if not parca:
                        break
                    toplam += len(parca)
                    if toplam > AZAMI_EKLENTI_BOYUTU:
                        raise MailHatasi(_("Eklenti dosyası beklenenden büyük."))
                    gecici_dosya.write(parca)
                    ozet.update(parca)

        if toplam <= 0:
            raise MailHatasi(_("İndirilen eklenti dosyası boş."))
        if dogrulanmis_sha256 and ozet.hexdigest().lower() != dogrulanmis_sha256:
            raise MailHatasi(
                _("İndirilen dosyanın güvenlik doğrulaması başarısız oldu.")
            )
        os.replace(gecici_yol, hedef_yol)
        gecici_yol = None
        return hedef_yol
    except MailHatasi:
        raise
    except urllib.error.HTTPError as e:
        hata_kaydet("Güncelleme paketi HTTP hatası verdi.", e)
        raise MailHatasi(
            _("Eklenti paketi indirilemedi (HTTP {0}).").format(e.code)
        )
    except urllib.error.URLError as e:
        hata_kaydet("Güncelleme paketi indirilirken bağlantı hatası.", e)
        raise MailHatasi(
            _("Eklenti paketi indirilemedi. İnternet bağlantınızı denetleyin.")
        )
    except TimeoutError as e:
        hata_kaydet("Güncelleme paketi indirme zaman aşımına uğradı.", e)
        raise MailHatasi(
            _("Eklenti indirilirken zaman aşımı oluştu. Lütfen yeniden deneyin.")
        )
    except Exception as e:
        hata_kaydet("Güncelleme paketi indirilemedi.", e)
        raise MailHatasi(_("Eklenti paketi indirilemedi."))
    finally:
        if gecici_yol and os.path.exists(gecici_yol):
            try:
                os.remove(gecici_yol)
            except OSError as hata:
                hata_kaydet("Yarım kalan güncelleme dosyası temizlenemedi.", hata)
