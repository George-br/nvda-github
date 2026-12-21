# -*- coding: utf-8 -*-
# Engelsiz Mail - mesaj açma, yanıtlama, iletme ve kaydetme işlemleri


# NVDA eklenti çevirilerini bu modül için etkinleştir.
try:
    import addonHandler
    addonHandler.initTranslation()
except (ImportError, AttributeError):
    # NVDA dışındaki otomatik testlerde Türkçe kaynak metni aynen kullan.
    _ = lambda metin: metin

import email
import email.utils
from email import policy as email_policy
import html
import time
import os

import gui
import ui
import wx

from .folder_view import LISTE_MODU_EPOSTA
from .compose_window import YeniPostaPenceresi
from .message_view import MesajOkumaPenceresi
from ..attachments import (
    AZAMI_EPOSTA_ISLEME_BOYUTU,
    mesaj_metni_ve_ekleri_cikar,
    ham_eposta_boyutunu_denetle,
    eml_dosya_boyutunu_denetle,
    eml_verisini_dogrula,
    benzersiz_yol,
)
from ..config import ayarlari_yukle, imza_yukle
from ..errors import MailHatasi
from ..draft_headers import taslak_alici_verisini_oku
from ..html_composer import html_zengin_bicim_iceriyor_mu
from ..imap_client import ImapBaglantisi, imap_eposta_boyutunu_denetle, imap_ok_mu, imap_uidvalidity_al, imap_x_gm_msgid_haritasi_al
from ..header_sync import tek_ileti_basligini_senkronize_et
from ..logger import hata_kaydet
from ..folders import klasor_gorunen_adi
from ..cache_limits import onbellek_kotasi_denetle
from ..database_schema import BODY_PARSER_VERSION
from ..message_center import mesaj_soyle_ve_sonra_calistir
from ..mail_store import (
    mesaj_govdesini_al,
    mesaj_govdesini_kaydet,
    mesaji_yerelde_okundu_yap,
    konusma_mesajlarini_listele,
)
from ..body_sync import (
    klasor_govdelerini_senkronize_et,
    secili_govdeleri_dogrudan_senkronize_et,
    yeni_ileti_govdesini_ek_indirmeden_kaydet,
)
from ..attachment_cache import ekleri_onbellekten_al
from ..message_parser import (
    adres_basligini_duzenle,
    adres_basligini_gosterime_hazirla,
    gonderen_gosterimini_al,
    gonderen_basligini_gosterime_hazirla,
    grup_araci_adresini_temizle,
    yanit_adresini_bul,
    ham_mesaj_verisi_al,
    yanit_basliklari_hazirla,
)
from ..text_utils import (
    guvenli_coz,
    eposta_basligi_tek_satir_yap,
    konu_gosterimini_duzenle,
    turkce_tarih_yap,
    guvenli_dosya_adi,
)
from ..ui_helpers import (
    pencere_kullanilabilir_mi,
    guvenli_call_after,
    guvenli_modal_goster,
    arka_planda_calistir,
)


def eml_dosyasi_sec(self):
    dlg = wx.FileDialog(
        self,
        _("Daha önce kaydettiğiniz EML dosyasını seçin."),
        wildcard=_("EML dosyaları (*.eml)|*.eml"),
        style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST,
    )
    try:
        if dlg.ShowModal() != wx.ID_OK:
            return None
        return dlg.GetPath()
    finally:
        dlg.Destroy()

def eml_dosyasini_ac(self, event=None):
    dosya_yolu = self.eml_dosyasi_sec()
    if not dosya_yolu:
        self.liste.SetFocus()
        return

    if not str(dosya_yolu).lower().endswith(".eml"):
        ui.message(_("Lütfen EML uzantılı bir dosya seçin."))
        self.liste.SetFocus()
        return

    try:
        eml_dosya_boyutunu_denetle(dosya_yolu)
    except MailHatasi as e:
        ui.message(str(e))
        self.liste.SetFocus()
        return

    cevap = gui.messageBox(
        _("Seçtiğiniz EML dosyası Gelen Kutusuna eklenecektir. "
        "Bu işlem e-postayı yeniden göndermez; yalnızca Gmail hesabınıza bir kopya olarak ekler. "
        "Devam etmek istiyor musunuz?"),
        _("EML dosyasını aç"),
        wx.YES_NO | wx.ICON_QUESTION,
    )
    if cevap != wx.YES:
        self.liste.SetFocus()
        return

    mesaj_soyle_ve_sonra_calistir(
        _("EML dosyası açılıyor."),
        lambda: arka_planda_calistir(self.sunucudan_eml_dosyasini_ac, dosya_yolu),
        ad="EML dosyası açma",
    )

def sunucudan_eml_dosyasini_ac(self, dosya_yolu):
    ayarlar = ayarlari_yukle()
    try:
        dosya_yolu = str(dosya_yolu or "").strip()
        if not dosya_yolu or not os.path.exists(dosya_yolu):
            raise MailHatasi(_("EML dosyası bulunamadı."))
        if not dosya_yolu.lower().endswith(".eml"):
            raise MailHatasi(_("Lütfen EML uzantılı bir dosya seçin."))

        eml_dosya_boyutunu_denetle(dosya_yolu)
        with open(dosya_yolu, "rb") as dosya:
            ham_veri = dosya.read()

        if not ham_veri.strip():
            raise MailHatasi(_("EML dosyası boş görünüyor."))

        eml_verisini_dogrula(ham_veri)

        with ImapBaglantisi(ayarlar) as imap:
            hedef_klasor = self.klasor_haritasi.get("Gelen Kutusu", "INBOX")
            tip, _veri = imap.append(hedef_klasor, None, None, ham_veri)
            if tip != "OK":
                raise MailHatasi(_("EML dosyası Gelen Kutusuna eklenemedi."))

        guvenli_call_after(self, ui.message, _("EML dosyası Gelen Kutusuna eklendi."))
        guvenli_call_after(
            self,
            self.yenilemeyi_gecikmeli_tetikle,
            _("Gelen Kutusu yenileniyor..."),
            "Gelen Kutusu",
            None,
            None,
            False,
        )
    except MailHatasi as e:
        hata_kaydet(str(e))
        guvenli_call_after(self, ui.message, str(e))
    except Exception as e:
        hata_kaydet("EML dosyası açılamadı.", e)
        guvenli_call_after(self, ui.message, _("EML dosyası açılırken bir hata oluştu. Lütfen dosyayı, bağlantınızı ve hesap bilgilerinizi denetleyin."))
    finally:
        guvenli_call_after(self, self.liste.SetFocus)

def secili_epostayi_kaydet(self, event=None):
    mail_id = self.secili_eposta_idini_al()
    if not mail_id:
        if getattr(self, "liste_modu", LISTE_MODU_EPOSTA) != LISTE_MODU_EPOSTA:
            ui.message(_("Kaydetmek için önce bir klasöre girin ve e-posta seçin."))
        else:
            ui.message(_("Kaydetmek için e-posta seçin."))
        return

    varsayilan_ad = "eposta"
    indeks = self.liste.GetFocusedItem()
    if 0 <= indeks < len(self.mailler):
        eposta = self.mailler[indeks]
        konu = guvenli_dosya_adi(eposta.get("konu", _("Konusuz")), _("Konusuz"), 60)
        varsayilan_ad = konu

    dlg = wx.FileDialog(
        self,
        _("E-postayı kaydet"),
        defaultDir=wx.StandardPaths.Get().GetDocumentsDir(),
        defaultFile=varsayilan_ad,
        wildcard=_("EML dosyaları (*.eml)|*.eml|TXT dosyaları (*.txt)|*.txt"),
        style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT,
    )
    try:
        dlg.SetFilterIndex(0)
        if dlg.ShowModal() != wx.ID_OK:
            self.liste.SetFocus()
            return
        hedef_yol = dlg.GetPath()
        bicim = "eml" if dlg.GetFilterIndex() == 0 else "txt"
    finally:
        dlg.Destroy()

    uzanti = os.path.splitext(hedef_yol)[1]
    if uzanti.lower() in (".eml", ".txt"):
        bicim = uzanti[1:].lower()
    else:
        hedef_yol = f"{hedef_yol}.{bicim}"

    if not hedef_yol:
        self.liste.SetFocus()
        return
    kaynak_klasor = self.aktif_klasor()
    mesaj_soyle_ve_sonra_calistir(
        _('E-posta {0} olarak kaydediliyor.').format(bicim.upper()),
        lambda: arka_planda_calistir(
            self.sunucudan_epostayi_kaydet,
            mail_id,
            kaynak_klasor,
            hedef_yol,
            bicim,
        ),
        ad="E-posta kaydetme",
    )

def txt_kayit_metni_olustur(self, mesaj, icerik, ekler, kaynak_klasor):
    hesap_ayarlari = ayarlari_yukle()
    kimden = gonderen_basligini_gosterime_hazirla(
        mesaj.get("From", _("Bilinmiyor")), _("Bilinmiyor")
    )
    kime = adres_basligini_gosterime_hazirla(
        mesaj.get("To", ""), "", hesap_ayarlari.get("eposta", ""),
        hesap_ayarlari.get("gorunen_ad", "")
    )
    cc = adres_basligini_gosterime_hazirla(
        mesaj.get("Cc", ""), "", hesap_ayarlari.get("eposta", ""),
        hesap_ayarlari.get("gorunen_ad", "")
    )
    konu = konu_gosterimini_duzenle(
        guvenli_coz(mesaj.get("Subject", _("Konusuz"))) or _("Konusuz")
    )
    tarih = turkce_tarih_yap(mesaj.get("Date", ""))
    ek_adlari = [guvenli_coz(ad or "ek_dosya") for ad, _veri in ekler]
    satirlar = [
        _('Kimden: {0}').format(kimden),
        _('Kime: {0}').format(kime),
    ]
    if cc:
        satirlar.append(_('Bilgi: {0}').format(cc))
    satirlar.extend(
        [
            _('Konu: {0}').format(konu),
            _('Tarih: {0}').format(tarih),
            _('Klasör: {0}').format(klasor_gorunen_adi(self.secili_kategori)),
            _('IMAP klasörü: {0}').format(kaynak_klasor),
            _('Ek sayısı: {0}').format(len(ek_adlari)),
        ]
    )
    if ek_adlari:
        satirlar.append(_("Ekler:"))
        for ek_adi in ek_adlari:
            satirlar.append(f"- {ek_adi}")
    satirlar.extend(["-" * 50, "", icerik or ""])
    return "\n".join(satirlar).strip() + "\n"

def sunucudan_epostayi_kaydet(self, mail_id, kaynak_klasor, hedef_yol, bicim):
    ayarlar = ayarlari_yukle()
    try:
        if bicim not in ("txt", "eml"):
            raise MailHatasi(_("Desteklenmeyen kaydetme biçimi."))

        with ImapBaglantisi(ayarlar) as imap:
            tip, _veri = imap.select(kaynak_klasor, readonly=True)
            if tip != "OK":
                raise MailHatasi(_("Seçili klasör açılamadı."))

            imap_eposta_boyutunu_denetle(
                imap,
                mail_id,
                AZAMI_EPOSTA_ISLEME_BOYUTU,
                _("Kaydedilecek e-posta"),
            )
            tip, veri = imap.uid("FETCH", str(mail_id), "(BODY.PEEK[])")
            if tip != "OK":
                raise MailHatasi(_("E-posta sunucudan alınamadı."))
            ham_veri = ham_mesaj_verisi_al(veri)
            if not ham_veri:
                raise MailHatasi(_("E-posta içeriği alınamadı."))
            ham_eposta_boyutunu_denetle(ham_veri, _("Kaydedilecek e-posta"))

            mesaj = email.message_from_bytes(ham_veri, policy=email_policy.default)
            try:
                if bicim == "eml":
                    with open(hedef_yol, "wb") as dosya:
                        dosya.write(ham_veri)
                else:
                    icerik, ekler = mesaj_metni_ve_ekleri_cikar(mesaj)
                    kayit_metni = self.txt_kayit_metni_olustur(mesaj, icerik, ekler, kaynak_klasor)
                    with open(hedef_yol, "w", encoding="utf-8") as dosya:
                        dosya.write(kayit_metni)
            except OSError as e:
                raise MailHatasi(
                    _('E-posta dosyaya yazılamadı: {0}. Seçilen klasör yazma korumalı olabilir, disk dolu olabilir veya güvenlik yazılımı dosyayı kilitlemiş olabilir.').format(os.path.basename(hedef_yol))
                ) from e

        guvenli_call_after(self, kaydetme_sonuc_penceresi_goster, self, bicim, hedef_yol)
    except MailHatasi as e:
        hata_kaydet(str(e))
        guvenli_call_after(self, ui.message, str(e))
        guvenli_call_after(self, self.liste.SetFocus)
    except Exception as e:
        hata_kaydet("Kaydetme işlemi başarısız oldu.", e)
        guvenli_call_after(self, ui.message, _("Kaydetme işlemi sırasında bir hata oluştu. Lütfen dosya izinlerini ve bağlantınızı denetleyin."))
        guvenli_call_after(self, self.liste.SetFocus)

class KaydetmeSonucPenceresi(wx.Dialog):
    def __init__(self, parent, bicim, hedef_yol):
        super().__init__(parent, title=_("E-posta kaydedildi"))
        self.hedef_yol = str(hedef_yol or "").strip()
        self.hedef_klasor = os.path.dirname(self.hedef_yol) or self.hedef_yol

        duzen = wx.BoxSizer(wx.VERTICAL)
        mesaj = (
            _('E-postanız {0} formatında kaydedilmiştir.\n\nKlasör: {1}').format(str(bicim).upper(), self.hedef_klasor)
        )
        metin = wx.StaticText(self, label=mesaj)
        duzen.Add(metin, 0, wx.ALL | wx.EXPAND, 10)

        dugmeler = wx.BoxSizer(wx.HORIZONTAL)
        self.klasor_ac_btn = wx.Button(self, wx.ID_OPEN, label=_("Klasörü aç"))
        self.kapat_btn = wx.Button(self, wx.ID_CLOSE, label=_("Kapat"))
        self.klasor_ac_btn.Bind(wx.EVT_BUTTON, self.klasoru_ac)
        self.kapat_btn.Bind(wx.EVT_BUTTON, lambda event: self.EndModal(wx.ID_CLOSE))
        dugmeler.Add(self.klasor_ac_btn, 0, wx.ALL, 5)
        dugmeler.Add(self.kapat_btn, 0, wx.ALL, 5)
        duzen.Add(dugmeler, 0, wx.ALIGN_CENTER | wx.BOTTOM, 5)

        self.SetSizerAndFit(duzen)
        self.SetMinSize((520, -1))
        self.Fit()
        self.CenterOnParent()
        self.klasor_ac_btn.SetDefault()
        wx.CallAfter(self.klasor_ac_btn.SetFocus)

    def klasoru_ac(self, event=None):
        if not self.hedef_klasor or not os.path.isdir(self.hedef_klasor):
            ui.message(_("Kaydedilen klasör bulunamadı."))
            return
        try:
            os.startfile(self.hedef_klasor)
            self.EndModal(wx.ID_OPEN)
        except Exception as e:
            hata_kaydet("Kaydedilen klasör açılamadı.", e)
            ui.message(_("Kaydedilen klasör açılamadı."))


def kaydetme_sonuc_penceresi_goster(self, bicim, hedef_yol):
    pencere = KaydetmeSonucPenceresi(self, bicim, hedef_yol)
    sonuc = wx.ID_CLOSE
    try:
        sonuc = pencere.ShowModal()
    finally:
        try:
            pencere.Destroy()
        except Exception as e:
            hata_kaydet("Kaydetme sonucu penceresi kapatılamadı.", e)
    if sonuc != wx.ID_OPEN:
        try:
            self.liste.SetFocus()
        except Exception:
            pass

def yeni_posta_yaz(self, event=None):
    try:
        imza = imza_yukle()
        pencere = YeniPostaPenceresi(
            self,
            varsayilan_icerik=("\n\n" + imza) if imza else "",
            gonderildi_callback=lambda: self.yeni_eposta_gonderildi(),
            taslak_kaydet_callback=lambda: self.taslak_kaydedildi(),
            taslak_otokayit_sil_callback=lambda kimlik, klasor: self.taslak_gonderildi(kimlik.get("uid"), klasor, kimlik),
            taslak_klasor_adaylari=self.taslak_klasor_adaylari(),
        )
        if imza:
            pencere.txt_icerik.SetInsertionPoint(0)
        guvenli_modal_goster(pencere, self.liste, self)
    except Exception as e:
        hata_kaydet("E-posta yazma penceresi açılamadı.", e)
        try:
            gui.messageBox(
                _("E-posta yazma penceresi açılamadı."),
                _("E-posta yazma hatası"),
                wx.OK | wx.ICON_ERROR,
                self,
            )
        except Exception as hata:
            hata_kaydet("E-posta yazma hatası penceresi gösterilemedi.", hata)
            ui.message(_("E-posta yazma penceresi açılamadı."))

def secili_mesaji_yanitla(self, event=None):
    self.secili_mesaji_yanitla_veya_ilet("yanitla")

def secili_mesaji_ilet(self, event=None):
    self.secili_mesaji_yanitla_veya_ilet("ilet")


def _yanit_veya_ilet_onbellek_verisi(ayarlar, mail_id, kaynak_klasor, islem):
    """Yanıt/iletme verisini uygunsa ağ bağlantısı kurmadan yerel önbellekten hazırlar."""
    onbellek = mesaj_govdesini_al(
        ayarlar.get("eposta", ""), kaynak_klasor, mail_id
    )
    if not onbellek:
        return None
    if int(onbellek.get("parser_version") or 0) < BODY_PARSER_VERSION:
        return None

    ekler = []
    if islem == "ilet" and bool(onbellek.get("has_attachments")):
        if not bool(onbellek.get("attachments_cached")):
            return None
        ekler = ekleri_onbellekten_al(onbellek.get("message_id"))
        if ekler is None:
            return None

    kimden = str(onbellek.get("sender", "") or _("Bilinmiyor"))
    _ad, adres = email.utils.parseaddr(kimden)
    adres_goster = grup_araci_adresini_temizle(adres)
    yanit_basligi = str(onbellek.get("reply_to", "") or kimden)
    return {
        "id": str(mail_id),
        "klasor": kaynak_klasor,
        "kimden_tam": gonderen_gosterimini_al(kimden, _("Bilinmiyor")),
        "kimden_adres": adres_goster or adres or kimden,
        "yanit_adresi": adres_basligini_duzenle(yanit_basligi),
        "kime": adres_basligini_gosterime_hazirla(
            onbellek.get("recipients_to", ""), "", ayarlar.get("eposta", ""),
            ayarlar.get("gorunen_ad", "")
        ),
        "konu": guvenli_coz(onbellek.get("subject", "") or _("Konusuz")) or _("Konusuz"),
        "tarih": turkce_tarih_yap(onbellek.get("date_header", "")),
        "message_id": str(onbellek.get("rfc_message_id", "") or ""),
        "references": str(onbellek.get("references_header", "") or ""),
        "icerik": str(onbellek.get("plain_text", "") or ""),
        "ekler": ekler,
    }


def secili_mesaji_yanitla_veya_ilet(self, islem):
    if self.yukleniyor:
        ui.message(_("Devam eden işlem tamamlandıktan sonra yeniden deneyin."))
        return
    indeks = self.liste.GetFocusedItem()
    if indeks == -1 or indeks >= len(self.mailler):
        ui.message(_("Lütfen işlem yapmak istediğiniz e-postayı seçin."))
        return
    mail_id = self.mailler[indeks].get("id")
    kaynak_klasor = self.aktif_klasor()
    # Hazırlık konuşma bitince değil hemen başlar. Konuşma, kullanıcı bir tuşa basınca
    # iptal edilir ve bitiş geri çağrısı hiç gelmez; iş güvence süresine kalırdı.
    arka_planda_calistir(
        self.sunucudan_yanit_veya_ilet_hazirla,
        mail_id,
        kaynak_klasor,
        islem,
    )
    ui.message(
        _("Yanıt hazırlanıyor.") if islem == "yanitla"
        else _("İletilecek e-posta hazırlanıyor.")
    )

def sunucudan_yanit_veya_ilet_hazirla(self, mail_id, kaynak_klasor, islem):
    ayarlar = ayarlari_yukle()
    try:
        onbellek_verisi = _yanit_veya_ilet_onbellek_verisi(
            ayarlar, mail_id, kaynak_klasor, islem
        )
        if onbellek_verisi is not None:
            guvenli_call_after(
                self, self.yanit_veya_ilet_penceresini_ac, onbellek_verisi, islem
            )
            return

        with ImapBaglantisi(ayarlar) as imap:
            tip, _veri = imap.select(kaynak_klasor, readonly=False)
            imap_ok_mu(tip, _("Seçili klasör açılamadı."))
            imap_eposta_boyutunu_denetle(
                imap,
                mail_id,
                AZAMI_EPOSTA_ISLEME_BOYUTU,
                _("Yanıt veya iletme için e-posta"),
            )
            tip, veri = imap.uid("FETCH", str(mail_id), "(BODY.PEEK[])")
            imap_ok_mu(tip, _("E-posta içeriği alınamadı."))
            ham_veri = ham_mesaj_verisi_al(veri)
            if not ham_veri:
                raise MailHatasi(_("E-posta içeriği boş döndü."))
            ham_eposta_boyutunu_denetle(ham_veri, _("Yanıt veya iletme için e-posta"))

        mesaj = email.message_from_bytes(ham_veri, policy=email_policy.default)
        icerik, ekler, atlanan_ek_sayisi = mesaj_metni_ve_ekleri_cikar(
            mesaj, ayrintili=True
        )
        if islem == "ilet" and atlanan_ek_sayisi:
            raise MailHatasi(_("Bütün ekler alınamadığı için iletme hazırlığı durduruldu."))
        kimden = guvenli_coz(mesaj.get("From", _("Bilinmiyor")))
        _ad, adres = email.utils.parseaddr(kimden)
        adres_goster = grup_araci_adresini_temizle(adres)
        veri = {
            "id": str(mail_id),
            "klasor": kaynak_klasor,
            "kimden_tam": gonderen_gosterimini_al(kimden, _("Bilinmiyor")),
            "kimden_adres": adres_goster or adres or kimden,
            "yanit_adresi": yanit_adresini_bul(mesaj),
            "kime": adres_basligini_gosterime_hazirla(
                mesaj.get("To", ""), "", ayarlar.get("eposta", ""),
                ayarlar.get("gorunen_ad", "")
            ),
            "konu": guvenli_coz(mesaj.get("Subject", _("Konusuz"))) or _("Konusuz"),
            "tarih": turkce_tarih_yap(mesaj.get("Date", "")),
            "message_id": eposta_basligi_tek_satir_yap(mesaj.get("Message-ID", "")),
            "references": eposta_basligi_tek_satir_yap(mesaj.get("References", "")),
            "icerik": icerik or "",
            "ekler": ekler if islem == "ilet" else [],
        }
        try:
            onbellek_kotasi_denetle(len(ham_veri))
            mesaj_govdesini_kaydet(
                ayarlar.get("eposta", ""), kaynak_klasor, mail_id,
                icerik or "", len(ham_veri), mesaj.get("Date", ""),
            )
        except Exception as e:
            hata_kaydet("Yanıt/ilet içeriği yerel önbelleğe kaydedilemedi.", e)
        guvenli_call_after(self, self.yanit_veya_ilet_penceresini_ac, veri, islem)
    except MailHatasi as e:
        hata_kaydet(str(e))
        guvenli_call_after(self, ui.message, str(e))
    except Exception as e:
        hata_kaydet("Yanıt/ilet hazırlığı başarısız oldu.", e)
        guvenli_call_after(self, ui.message, _("E-posta hazırlanırken bir hata oluştu."))

def yanit_veya_ilet_penceresini_ac(self, veri, islem):
    if not pencere_kullanilabilir_mi(self):
        return
    konu = veri.get("konu", "")
    if islem == "yanitla":
        if not konu.lower().startswith("re:"):
            konu = "Re: " + konu
        icerik = _('\n\n\n--- Orijinal E-posta ---\n{0}').format(veri.get('icerik', ''))
        kime = veri.get("yanit_adresi") or veri.get("kimden_adres", "")
        yanit_basliklari = yanit_basliklari_hazirla(veri)
    else:
        if not konu.lower().startswith("fwd:"):
            konu = "Fwd: " + konu
        icerik = _('\n\n\n--- İletilen E-posta ---\n{0}').format(veri.get('icerik', ''))
        kime = ""
        yanit_basliklari = {}

    pencere = YeniPostaPenceresi(
        self,
        varsayilan_kime=kime,
        varsayilan_konu=konu,
        varsayilan_icerik=icerik,
        yanit_basliklari=yanit_basliklari,
        taslak_kaydet_callback=lambda: self.taslak_kaydedildi(),
        taslak_otokayit_sil_callback=lambda kimlik, klasor: self.taslak_gonderildi(kimlik.get("uid"), klasor, kimlik),
        taslak_klasor_adaylari=self.taslak_klasor_adaylari(),
        hazir_ekler=veri.get("ekler", []) if islem == "ilet" else None,
    )
    guvenli_modal_goster(pencere, self.liste, self)

def mesaj_oku(self, event):
    if getattr(self, "liste_modu", LISTE_MODU_EPOSTA) != LISTE_MODU_EPOSTA:
        return
    indeks = event.GetIndex()
    if indeks == -1 or indeks >= len(self.mailler):
        return
    secili_mesaj = self.mailler[indeks]
    mail_id = secili_mesaj["id"]
    kaynak_klasor = self.aktif_klasor()
    konusma_ids = [str(uid) for uid in secili_mesaj.get("ids", []) if str(uid)]
    if secili_mesaj.get("thread_id") and len(konusma_ids) > 1 and not self.taslak_klasoru_mu(kaynak_klasor):
        arka_planda_calistir(
            self.sunucudan_konusma_icerigi_indir, secili_mesaj.get("thread_id"),
            konusma_ids, kaynak_klasor,
        )
        return
    # Yükleme hemen başlar ve ayrıca duyurulmaz: Enter'a basan kullanıcı e-postanın
    # açılacağını zaten bilir; konuşma yalnızca açılan pencerenin okunmasını geciktirirdi.
    arka_planda_calistir(self.sunucudan_icerik_indir, mail_id, kaynak_klasor)


def _sunucuda_okundu_isaretle(ayarlar, klasor, uidler, hata_baglami, deneme_sayisi=2):
    r"""IMAP sunucusunda \Seen bayrağını geçici hatalara karşı yeniden deneyerek uygular."""
    temiz_uidler = list(dict.fromkeys(str(u).strip() for u in (uidler or []) if str(u).strip()))
    if not temiz_uidler:
        return True
    uid_dizgesi = ",".join(temiz_uidler)
    son_hata = None
    for deneme in range(max(1, int(deneme_sayisi or 1))):
        try:
            with ImapBaglantisi(ayarlar) as imap:
                tip, _secim = imap.select(klasor, readonly=False)
                if tip == "OK":
                    store_tip, _store_veri = imap.uid("STORE", uid_dizgesi, "+FLAGS.SILENT", "(\\Seen)")
                    if store_tip == "OK":
                        return True
                    son_hata = RuntimeError(f"IMAP STORE yanıtı: {store_tip}")
                else:
                    son_hata = RuntimeError(f"IMAP SELECT yanıtı: {tip}")
        except Exception as e:
            son_hata = e
        if deneme + 1 < deneme_sayisi:
            try:
                time.sleep(0.5)
            except Exception:
                pass
    if son_hata is not None:
        hata_kaydet(hata_baglami, son_hata)
    return False


def sunucudan_konusma_icerigi_indir(self, thread_id, uidler, kaynak_klasor):
    """Bir Gmail konuşmasını en yeni ileti başta olacak biçimde tek okuma verisine dönüştürür."""
    ayarlar = ayarlari_yukle()
    eposta = str(ayarlar.get("eposta", "") or "").strip()
    try:
        satirlar = konusma_mesajlarini_listele(eposta, kaynak_klasor, thread_id)
        eksik = [
            str(s.get("uid")) for s in satirlar
            if int(s.get("parser_version") or 0) < BODY_PARSER_VERSION
        ]
        if eksik:
            with ImapBaglantisi(ayarlar) as imap:
                tip, _secim = imap.select(kaynak_klasor, readonly=False)
                imap_ok_mu(tip, _("Konuşmanın bulunduğu klasör açılamadı."))
                sonuc = klasor_govdelerini_senkronize_et(
                    imap, eposta, kaynak_klasor, eksik
                )
                if sonuc.get("atlandi"):
                    secili_govdeleri_dogrudan_senkronize_et(
                        imap, eposta, kaynak_klasor, eksik
                    )
        satirlar = konusma_mesajlarini_listele(eposta, kaynak_klasor, thread_id)
        if not satirlar:
            raise MailHatasi(_("Konuşmadaki e-postalar bulunamadı."))
        bolumler, html_bolumler, tum_ekler, eksik_ek_uidleri = [], [], [], []
        ekler_eksik = False
        for sira, satir in enumerate(satirlar, 1):
            kimden = gonderen_gosterimini_al(satir.get("sender", ""), _("Bilinmiyor"))
            kime = adres_basligini_gosterime_hazirla(satir.get("recipients_to", ""), "", eposta, ayarlar.get("gorunen_ad", ""))
            bilgi = adres_basligini_gosterime_hazirla(satir.get("recipients_cc", ""), "", eposta, ayarlar.get("gorunen_ad", ""))
            bilgi_satiri = _('Bilgi: {0}\n').format(bilgi) if bilgi else ""
            tarih = turkce_tarih_yap(satir.get("date_header", ""))
            govde = str(satir.get("plain_text") or _("İleti gövdesi önbelleğe alınamadı."))
            ileti_basligi = _("{0}. ileti").format(sira)
            bolumler.append("\n".join((
                ileti_basligi,
                _("Kimden: {0}").format(kimden),
                _("Kime: {0}").format(kime),
                bilgi_satiri + _("Tarih: {0}").format(tarih),
                '-' * 50, govde,
            )))
            html_govde = str(satir.get("html_text") or "")
            html_baslik = html.escape(ileti_basligi)
            html_kimden = html.escape(kimden)
            html_kime = html.escape(kime)
            html_tarih = html.escape(tarih)
            html_bilgi_satiri = f"<br><b>{html.escape(_('Bilgi:'))}</b> {html.escape(bilgi)}" if bilgi else ""
            if html_govde:
                html_bolumler.append(f"<article><h2>{html_baslik}</h2><p><b>{html.escape(_('Kimden:'))}</b> {html_kimden}<br><b>{html.escape(_('Kime:'))}</b> {html_kime}{html_bilgi_satiri}<br><b>{html.escape(_('Tarih:'))}</b> {html_tarih}</p><hr>{html_govde}</article>")
            else:
                html_bolumler.append(f"<article><h2>{html_baslik}</h2><p><b>{html.escape(_('Kimden:'))}</b> {html_kimden}<br><b>{html.escape(_('Kime:'))}</b> {html_kime}{html_bilgi_satiri}<br><b>{html.escape(_('Tarih:'))}</b> {html_tarih}</p><hr><pre style=\'white-space: pre-wrap; font-family: inherit;\'>{html.escape(govde)}</pre></article>")
            if satir.get("has_attachments"):
                ekler = ekleri_onbellekten_al(satir.get("message_id"))
                if ekler is None:
                    ekler_eksik = True
                    if str(satir.get("uid") or ""):
                        eksik_ek_uidleri.append(str(satir.get("uid")))
                else:
                    tum_ekler.extend(ekler)
        son = satirlar[0]
        son_kimden = str(son.get("sender") or _("Bilinmiyor"))
        _ad, son_adres = email.utils.parseaddr(son_kimden)
        kimden_adres = grup_araci_adresini_temizle(son_adres or "")
        yanit_basligi = str(son.get("reply_to") or kimden_adres or son_kimden)
        ekli_uidler = [
            str(s.get("uid")) for s in satirlar
            if s.get("has_attachments") and str(s.get("uid"))
        ]
        veri = {
            "id": str(son.get("uid")), "ids": [str(s.get("uid")) for s in satirlar],
            "thread_id": str(thread_id), "konusma_mi": True, "klasor": kaynak_klasor,
            "ileti_sayisi": len(satirlar),
            "kimden_tam": gonderen_gosterimini_al(son_kimden, _("Bilinmiyor")),
            "kimden_adres": kimden_adres or son_kimden,
            "yanit_adresi": adres_basligini_duzenle(yanit_basligi),
            "kime": adres_basligini_gosterime_hazirla(son.get("recipients_to", ""), "", eposta, ayarlar.get("gorunen_ad", "")),
            "bilgi": adres_basligini_gosterime_hazirla(son.get("recipients_cc", ""), "", eposta, ayarlar.get("gorunen_ad", "")),
            "konu": guvenli_coz(son.get("subject", "") or _("Konusuz")) or _("Konusuz"),
            "tarih": turkce_tarih_yap(son.get("date_header", "")),
            "message_id": str(son.get("rfc_message_id") or ""),
            "references": str(son.get("references_header") or ""),
            "son_icerik": str(son.get("plain_text") or ""),
            "icerik": ("\n\n" + "=" * 60 + "\n\n").join(bolumler),
            "html_icerik": "\n<hr style=\'border: 2px solid #555; margin: 30px 0;\'>\n".join(html_bolumler) if html_bolumler else "",
            "ekler": tum_ekler,
            "has_attachments": bool(tum_ekler or ekler_eksik or ekli_uidler),
            "ekler_eksik": ekler_eksik or bool(ekli_uidler and not tum_ekler),
            "ekler_eksik_uidler": eksik_ek_uidleri or ekli_uidler,
            "ekleri_indirici": getattr(self, "ekleri_indirmeyi_baslat", None),
            "taslak_mi": False,
        }
        okundu_uidler = list(
            dict.fromkeys(
                [str(u) for u in (veri.get("ids") or []) if str(u)]
                + [str(u) for u in (uidler or []) if str(u)]
            )
        )
        okunan_adet = 0
        for uid in okundu_uidler:
            if mesaji_yerelde_okundu_yap(eposta, kaynak_klasor, uid):
                okunan_adet += 1
        guvenli_call_after(self, self.mesaji_listede_okundu_yap, veri["id"])
        if okunan_adet > 0 and callable(getattr(self, "okunmamis_sayacini_yerelde_dusur", None)):
            kategori = (
                self.kategori_adini_klasorden_bul(kaynak_klasor)
                if callable(getattr(self, "kategori_adini_klasorden_bul", None))
                else getattr(self, "secili_kategori", "")
            )
            guvenli_call_after(self, self.okunmamis_sayacini_yerelde_dusur, kategori, okunan_adet)
        guvenli_call_after(self, self.okuma_penceresini_ac, veri)
        _sunucuda_okundu_isaretle(
            ayarlar, kaynak_klasor, okundu_uidler, "Konuşma sunucuda okundu yapılamadı."
        )
    except MailHatasi as e:
        hata_kaydet(str(e))
        guvenli_call_after(self, ui.message, str(e))
    except Exception as e:
        hata_kaydet("Konuşma açılamadı.", e)
        guvenli_call_after(self, ui.message, _("Konuşma açılırken bir hata oluştu."))

def ekleri_indirmeyi_baslat(self, mesaj_verisi, hedef_klasor):
    """Yalnız kullanıcı Ekleri Kaydet dediğinde çalışan ek indirme işlemi."""
    arka_planda_calistir(_ekleri_sunucudan_indir_ve_kaydet, self, dict(mesaj_verisi), hedef_klasor)


def _ekleri_sunucudan_indir_ve_kaydet(self, mesaj_verisi, hedef_klasor):
    try:
        ayarlar = ayarlari_yukle()
        mail_id = str(mesaj_verisi.get("id", "") or "")
        klasor = str(mesaj_verisi.get("klasor", "") or "")
        if not mail_id or not klasor:
            raise MailHatasi(_("Eklerin indirileceği e-posta bilgisi bulunamadı."))
        hedef_uidler = list(dict.fromkeys(
            [str(u) for u in (
                mesaj_verisi.get("ekler_eksik_uidler")
                or (mesaj_verisi.get("ids") if mesaj_verisi.get("konusma_mi") else None)
                or [mail_id]
            ) if str(u)]
        ))
        tum_ekler = list(mesaj_verisi.get("ekler") or [])
        basarisiz_ileti_sayisi = 0
        with ImapBaglantisi(ayarlar) as imap:
            tip, _veri = imap.select(klasor, readonly=True)
            imap_ok_mu(tip, _("Seçili klasör açılamadı."))
            for uid in hedef_uidler:
                try:
                    imap_eposta_boyutunu_denetle(imap, uid, AZAMI_EPOSTA_ISLEME_BOYUTU, _("Ekleri indirilecek e-posta"))
                    tip, veri = imap.uid("FETCH", uid, "(BODY.PEEK[])")
                    imap_ok_mu(tip, _("Ekler sunucudan alınamadı."))
                    ham_veri = ham_mesaj_verisi_al(veri)
                    if not ham_veri:
                        raise MailHatasi(_("Ekler için e-posta içeriği boş döndü."))
                    ham_eposta_boyutunu_denetle(ham_veri)
                    mesaj = email.message_from_bytes(ham_veri, policy=email_policy.default)
                    _icerik, ekler, _atlanan = mesaj_metni_ve_ekleri_cikar(mesaj, ayrintili=True)
                    tum_ekler.extend(ekler)
                except Exception as e:
                    basarisiz_ileti_sayisi += 1
                    hata_kaydet(f"UID {uid} için ekler sunucudan alınamadı.", e)
        if not tum_ekler:
            raise MailHatasi(_("Bu e-postada kaydedilebilir ek dosya bulunamadı."))
        kaydedilen = 0
        for dosya_adi, icerik in tum_ekler:
            hedef_yol = os.path.join(hedef_klasor, guvenli_dosya_adi(dosya_adi, "ek_dosya"))
            with open(benzersiz_yol(hedef_klasor, os.path.basename(hedef_yol)), "wb") as dosya:
                dosya.write(icerik)
            kaydedilen += 1
        if not kaydedilen:
            raise MailHatasi(_("Kaydedilebilir ek dosya bulunamadı."))
        if basarisiz_ileti_sayisi:
            sonuc_mesaji = _('{0} ek dosya kaydedildi, ancak {1} e-postanın ekleri alınamadı. Klasör: {2}').format(
                kaydedilen, basarisiz_ileti_sayisi, hedef_klasor
            )
        else:
            sonuc_mesaji = _('{0} ek dosya kaydedildi. Klasör: {1}').format(kaydedilen, hedef_klasor)
        guvenli_call_after(self, ui.message, sonuc_mesaji)
    except MailHatasi as e:
        hata_kaydet(str(e))
        guvenli_call_after(self, ui.message, str(e))
    except Exception as e:
        hata_kaydet("Ek dosyalar indirilemedi.", e)
        guvenli_call_after(self, ui.message, _("Ekler indirilemedi. Lütfen bağlantınızı ve dosya izinlerini denetleyin."))


def _taslagi_eksiksiz_al(ayarlar, mail_id, klasor):
    """Drafts are editable documents: fetch Bcc and all attachments, or leave the old draft intact."""
    with ImapBaglantisi(ayarlar) as imap:
        tip, _veri = imap.select(klasor, readonly=True)
        imap_ok_mu(tip, _("Taslak klasörü açılamadı."))
        uidvalidity = imap_uidvalidity_al(imap)
        if uidvalidity <= 0:
            raise MailHatasi(_("Taslak kimliği doğrulanamadı."))
        gmail_idleri = imap_x_gm_msgid_haritasi_al(imap, [str(mail_id)])
        imap_eposta_boyutunu_denetle(imap, mail_id, AZAMI_EPOSTA_ISLEME_BOYUTU, _("Taslak"))
        tip, fetch = imap.uid("FETCH", str(mail_id), "(BODY.PEEK[])")
        imap_ok_mu(tip, _("Taslak içeriği alınamadı."))
        ham = ham_mesaj_verisi_al(fetch)
        ham_eposta_boyutunu_denetle(ham, _("Taslak"))
    mesaj = email.message_from_bytes(ham, policy=email_policy.default)
    icerik, ekler, atlanan, taslak_html = mesaj_metni_ve_ekleri_cikar(
        mesaj, ayrintili=True, html_dahil=True
    )
    if atlanan:
        raise MailHatasi(_("Taslağın bütün ekleri alınamadığı için düzenleme açılmadı. Eski taslak korundu."))
    # Düzenleyici düz metin gösterir; bağlantı, resim, başlık gibi biçimler yeniden
    # açıldığında yüklenmez. Kullanıcı bunu açmadan önce bilmelidir.
    satir_ici_resim_var = any(
        parca.get_content_type().startswith("image/") and parca.get("Content-ID")
        for parca in mesaj.walk()
    )
    zengin_icerik_var = bool(satir_ici_resim_var or html_zengin_bicim_iceriyor_mu(taslak_html))
    ham_alicilar = taslak_alici_verisini_oku(mesaj)
    return {
        "id": str(mail_id), "klasor": klasor, "taslak_mi": True,
        "kime": ham_alicilar.get("kime", adres_basligini_duzenle(mesaj.get("To", ""))),
        "bilgi": ham_alicilar.get("bilgi", adres_basligini_duzenle(mesaj.get("Cc", ""))),
        "gizli": ham_alicilar.get("gizli", adres_basligini_duzenle(mesaj.get("Bcc", ""))),
        "konu": guvenli_coz(mesaj.get("Subject", "")), "icerik": icerik,
        "in_reply_to": str(mesaj.get("In-Reply-To", "")),
        "message_id": str(mesaj.get("Message-ID", "")),
        "references": str(mesaj.get("References", "")),
        "ekler": ekler, "ekler_eksik": False,
        "zengin_icerik_var": zengin_icerik_var,
        "taslak_kimligi": {"uidvalidity": uidvalidity, "gmail_message_id": gmail_idleri[str(mail_id)]},
    }


def sunucudan_icerik_indir(self, mail_id, kaynak_klasor, acma_callback=None):
    ayarlar = ayarlari_yukle()
    okuma_callback = acma_callback if callable(acma_callback) else self.okuma_penceresini_ac
    try:
        klasor = kaynak_klasor or self.aktif_klasor()
        liste_guncellensin = str(self.aktif_klasor()) == str(klasor)
        taslak_mi = self.taslak_klasoru_mu(klasor)
        if taslak_mi:
            veri = _taslagi_eksiksiz_al(ayarlar, mail_id, klasor)
            guvenli_call_after(self, self.taslak_penceresini_ac, veri)
            return
        onbellek = mesaj_govdesini_al(ayarlar.get("eposta", ""), klasor, mail_id)
        if onbellek:
            # Ekler artık otomatik önbelleğe alınmaz; metin gövdesi tek başına
            # iletiyi açmak için yeterlidir.
            onbellek_ekleri = None
            if onbellek and bool(onbellek.get("has_attachments")):
                onbellek_ekleri = ekleri_onbellekten_al(onbellek.get("message_id"))
            onbellek_kullanilabilir = bool(onbellek) and int(onbellek.get("parser_version") or 0) >= BODY_PARSER_VERSION
            if onbellek_kullanilabilir:
                kimden = str(onbellek.get("sender", "") or _("Bilinmiyor"))
                _ad, adres = email.utils.parseaddr(kimden)
                adres_goster = grup_araci_adresini_temizle(adres)
                veri = {
                    "id": str(mail_id),
                    "klasor": klasor,
                    "kimden_tam": gonderen_gosterimini_al(kimden, _("Bilinmiyor")),
                    "kimden_adres": adres_goster or adres or kimden,
                    "yanit_adresi": str(onbellek.get("reply_to", "") or adres or kimden),
                    "kime": adres_basligini_gosterime_hazirla(
                        onbellek.get("recipients_to", ""), "",
                        ayarlar.get("eposta", ""), ayarlar.get("gorunen_ad", "")
                    ),
                    "bilgi": adres_basligini_gosterime_hazirla(
                        onbellek.get("recipients_cc", ""), "",
                        ayarlar.get("eposta", ""), ayarlar.get("gorunen_ad", "")
                    ),
                    "konu": guvenli_coz(onbellek.get("subject", "") or _("Konusuz")) or _("Konusuz"),
                    "tarih": turkce_tarih_yap(onbellek.get("date_header", "")),
                    "message_id": str(onbellek.get("rfc_message_id", "") or ""),
                    "references": str(onbellek.get("references_header", "") or ""),
                    "icerik": str(onbellek.get("plain_text", "") or ""),
                    "html_icerik": str(onbellek.get("html_text", "") or ""),
                    "ekler": onbellek_ekleri or [],
                    "has_attachments": bool(onbellek.get("has_attachments")),
                    "ekleri_indirici": getattr(self, "ekleri_indirmeyi_baslat", None),
                    "ekler_eksik": False,
                    "taslak_mi": False,
                }
                okunan_mi = mesaji_yerelde_okundu_yap(ayarlar.get("eposta", ""), klasor, mail_id)
                guvenli_call_after(self, self.mesaji_listede_okundu_yap, mail_id)
                if okunan_mi and callable(getattr(self, "okunmamis_sayacini_yerelde_dusur", None)):
                    kategori = (
                        self.kategori_adini_klasorden_bul(klasor)
                        if callable(getattr(self, "kategori_adini_klasorden_bul", None))
                        else getattr(self, "secili_kategori", "")
                    )
                    guvenli_call_after(self, self.okunmamis_sayacini_yerelde_dusur, kategori, 1)
                guvenli_call_after(self, okuma_callback, veri)
                _sunucuda_okundu_isaretle(
                    ayarlar, klasor, [mail_id], "Önbellekten açılan e-posta sunucuda okundu yapılamadı."
                )
                return
        with ImapBaglantisi(ayarlar) as imap:
            tip, _veri = imap.select(klasor, readonly=False)
            if tip != "OK":
                raise MailHatasi(_("Seçili klasör açılamadı."))
            if not onbellek:
                tek_ileti_basligini_senkronize_et(
                    imap, ayarlar.get("eposta", ""), self.kategori_adini_klasorden_bul(klasor), klasor, mail_id
                )
            if yeni_ileti_govdesini_ek_indirmeden_kaydet(
                imap, ayarlar.get("eposta", ""), mail_id, klasor
            ):
                # Metin gövdesi kaydedildi; aşağıdaki çağrı artık yalnızca
                # yerel önbellekten okur ve ek dosyalarına dokunmaz.
                return self.sunucudan_icerik_indir(
                    mail_id, klasor, acma_callback
                )
            raise MailHatasi(
                _("E-posta metni ek dosyaları indirmeden alınamadı.")
            )
    except MailHatasi as e:
        hata_kaydet(str(e))
        guvenli_call_after(self, ui.message, str(e))
        if callable(acma_callback):
            guvenli_call_after(self, acma_callback, None)
    except Exception as e:
        hata_kaydet("E-posta içeriği indirilemedi.", e)
        guvenli_call_after(self, ui.message, _("E-posta açılırken bir hata oluştu."))
        if callable(acma_callback):
            guvenli_call_after(self, acma_callback, None)

def okuma_penceresini_ac(self, veri):
    if not pencere_kullanilabilir_mi(self):
        return
    pencere = MesajOkumaPenceresi(self, veri, self)
    guvenli_modal_goster(pencere, self.liste, self)
