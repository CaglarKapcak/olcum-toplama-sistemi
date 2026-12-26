"""MQTT mesajlarını işler: doğrular, değerlendirir, kaydeder, onay yükünü hazırlar.

Ağdan bağımsızdır (paho'ya ya da Qt'ye bağlı değil); bu yüzden donanım ve broker
olmadan birim testi yazılabilir.

Konular:
    kumpas/<cihaz_id>/olcum   {"cihaz_id","deger","birim","zaman","sira"}
    kumpas/<cihaz_id>/durum   {"cevrimici":true,"pil":87,"rssi":-61}  ya da düz metin "cevrimici"/"cevrimdisi"
    kumpas/<cihaz_id>/onay    (uygulama → cihaz) {"sira":152,"durum":"kaydedildi"|"tekrar"|"gecersiz",...}
"""
import json
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from . import tolerans
from .db import Veritabani, ZAMAN_BICIMI, simdi

ONEK = "kumpas"


@dataclass
class Islem:
    tur: str                       # "olcum" | "durum" | "yoksay"
    cihaz_id: str = ""
    sira: Optional[int] = None
    durum: str = ""                # olcum: "kaydedildi" | "tekrar" | "gecersiz"
    deger: Optional[float] = None
    birim: str = ""
    sonuc: str = ""
    hata: str = ""

    def onay_yuku(self) -> Optional[dict]:
        """Cihaza gönderilecek onay (yoksa None). Tekrar mesaj da onaylanır: aksi halde cihaz sonsuza dek yeniden dener."""
        if self.tur != "olcum" or self.sira is None:
            return None
        yuk = {"sira": self.sira, "durum": self.durum}
        if self.durum != "gecersiz":
            yuk["sonuc"] = self.sonuc
        return yuk


def konu_ayristir(konu: str):
    """'kumpas/istasyon-03/olcum' → ('istasyon-03', 'olcum'); uygun değilse (None, None)."""
    parca = konu.split("/")
    if len(parca) != 3 or parca[0] != ONEK or not parca[1]:
        return None, None
    return parca[1], parca[2]


def _zaman_duzelt(ham) -> str:
    """Cihazın gönderdiği zamanı 'YYYY-MM-DD HH:MM:SS' yapar; çözülemezse şimdiki zaman."""
    if isinstance(ham, str) and ham.strip():
        try:
            return datetime.fromisoformat(ham.strip().replace("Z", "")).strftime(ZAMAN_BICIMI)
        except ValueError:
            pass
    return simdi()


def _tam_sayi(v, alt, ust):
    """Aralık dışı ya da sayı olmayan değer için None (hatalı cihaz verisi tabloyu bozmasın)."""
    try:
        v = int(v)
    except (TypeError, ValueError):
        return None
    return v if alt <= v <= ust else None


class Isleyici:
    def __init__(self, db: Veritabani):
        self.db = db

    def isle(self, konu: str, yuk) -> Islem:
        cihaz_id, tur = konu_ayristir(konu)
        if cihaz_id is None:
            return Islem("yoksay", hata=f"tanınmayan konu: {konu}")
        if isinstance(yuk, (bytes, bytearray)):
            yuk = yuk.decode("utf-8", errors="replace")
        if tur == "olcum":
            return self._olcum(cihaz_id, yuk)
        if tur == "durum":
            return self._durum(cihaz_id, yuk)
        return Islem("yoksay", cihaz_id=cihaz_id)      # onay konusu vb.

    # ------------------------------------------------------------------ ölçüm
    def _olcum(self, cihaz_id: str, yuk: str) -> Islem:
        try:
            veri = json.loads(yuk)
            if not isinstance(veri, dict):
                raise ValueError("JSON nesne olmalı")
        except (ValueError, TypeError) as e:
            return Islem("olcum", cihaz_id, durum="gecersiz", hata=f"JSON okunamadı: {e}")

        sira = veri.get("sira")
        sira = sira if isinstance(sira, int) and not isinstance(sira, bool) and sira >= 0 else None
        try:
            deger = float(veri["deger"])
            if not math.isfinite(deger):
                raise ValueError("sonlu bir sayı olmalı")
        except (KeyError, TypeError, ValueError) as e:
            return Islem("olcum", cihaz_id, sira, "gecersiz", hata=f"'deger' geçersiz: {e}")
        if sira is None:
            return Islem("olcum", cihaz_id, None, "gecersiz", hata="'sira' eksik ya da geçersiz")

        # Konudaki kimlik esas alınır; yükteki kimlik farklıysa yoksayılır (başka cihazın adına yazmayı önler).
        birim = str(veri.get("birim") or "mm")
        self.db.cihaz_otomatik_ekle(cihaz_id)
        cihaz = self.db.cihaz_getir(cihaz_id)
        parca = self.db.parca_getir(cihaz["parca_id"])
        operator = next((o["ad"] for o in self.db.operatorler() if o["id"] == cihaz["operator_id"]), "")

        if parca is not None:
            sonuc = tolerans.degerlendir(deger, parca["nominal"], parca["alt_tol"], parca["ust_tol"])
        else:
            sonuc = tolerans.TANIMSIZ

        yeni = self.db.olcum_ekle(
            cihaz_id=cihaz_id, sira=sira, deger=deger, birim=birim, zaman=_zaman_duzelt(veri.get("zaman")),
            sonuc=sonuc, istasyon=cihaz["istasyon"], operator_ad=operator,
            parca_ad=parca["ad"] if parca else "",
            nominal=parca["nominal"] if parca else None,
            alt_tol=parca["alt_tol"] if parca else None,
            ust_tol=parca["ust_tol"] if parca else None)
        self.db.cihaz_durum(cihaz_id)           # son görülme zamanını güncelle
        return Islem("olcum", cihaz_id, sira, "kaydedildi" if yeni else "tekrar", deger, birim, sonuc)

    # ------------------------------------------------------------------ durum
    def _durum(self, cihaz_id: str, yuk: str) -> Islem:
        metin = yuk.strip()
        cevrimici = pil = rssi = None
        if metin.lower() in ("cevrimici", "çevrimiçi", "online", "1"):
            cevrimici = True
        elif metin.lower() in ("cevrimdisi", "çevrimdışı", "offline", "0"):
            cevrimici = False
        else:
            try:
                veri = json.loads(metin)
                if not isinstance(veri, dict):
                    raise ValueError
            except ValueError:
                return Islem("durum", cihaz_id, hata=f"durum mesajı okunamadı: {metin[:40]}")
            if "cevrimici" in veri:
                cevrimici = bool(veri["cevrimici"])
            pil = _tam_sayi(veri.get("pil"), 0, 100)
            rssi = _tam_sayi(veri.get("rssi"), -120, 0)
        self.db.cihaz_durum(cihaz_id, cevrimici, pil, rssi)
        return Islem("durum", cihaz_id)
