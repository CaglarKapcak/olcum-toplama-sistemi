"""Çekirdek mantık testleri (donanım, broker ve arayüz gerekmez)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kumpas import rapor, tolerans
from kumpas.db import Veritabani
from kumpas.isleyici import Isleyici, konu_ayristir


@pytest.fixture
def db():
    d = Veritabani(":memory:")
    yield d
    d.kapat()


@pytest.fixture
def isl(db):
    return Isleyici(db)


def olcum_yuku(sira, deger, **ek):
    return json.dumps({"cihaz_id": "istasyon-03", "deger": deger, "birim": "mm",
                       "zaman": "2026-03-15T08:30:00", "sira": sira, **ek})


# ------------------------------------------------------------------ tolerans
@pytest.mark.parametrize("deger,beklenen", [
    (12.50, "UYGUN"), (12.45, "UYGUN"), (12.55, "UYGUN"),       # sınırlar dahil
    (12.449, "RED"), (12.551, "RED"), (0.0, "RED"),
])
def test_tolerans_sinirlari(deger, beklenen):
    assert tolerans.degerlendir(deger, 12.5, 0.05, 0.05) == beklenen


def test_tolerans_asimetrik():
    assert tolerans.degerlendir(12.58, 12.5, 0.02, 0.10) == "UYGUN"
    assert tolerans.degerlendir(12.47, 12.5, 0.02, 0.10) == "RED"


def test_tolerans_sonsuz_nan_red():
    assert tolerans.degerlendir(float("nan"), 12.5, 0.05, 0.05) == "RED"
    assert tolerans.degerlendir(float("inf"), 12.5, 0.05, 0.05) == "RED"


# ------------------------------------------------------------------- konu
def test_konu_ayristir():
    assert konu_ayristir("kumpas/istasyon-03/olcum") == ("istasyon-03", "olcum")
    assert konu_ayristir("baska/istasyon-03/olcum") == (None, None)
    assert konu_ayristir("kumpas/olcum") == (None, None)


# -------------------------------------------------------------------- ölçüm
def test_olcum_kaydedilir_ve_cihaz_otomatik_eklenir(db, isl):
    islem = isl.isle("kumpas/istasyon-03/olcum", olcum_yuku(1, 12.45))
    assert islem.durum == "kaydedildi"
    assert db.cihaz_getir("istasyon-03") is not None
    satir = db.olcumler()[0]
    assert satir["deger"] == 12.45 and satir["zaman"] == "2026-03-15 08:30:00"
    assert satir["sonuc"] == tolerans.TANIMSIZ          # parça atanmadı


def test_ayni_sira_iki_kez_kaydedilmez(db, isl):
    ilk = isl.isle("kumpas/istasyon-03/olcum", olcum_yuku(152, 12.45))
    ikinci = isl.isle("kumpas/istasyon-03/olcum", olcum_yuku(152, 12.45))
    assert ilk.durum == "kaydedildi" and ikinci.durum == "tekrar"
    assert db.olcum_sayisi() == 1
    # tekrar da onaylanır, yoksa cihaz sonsuza dek yeniden dener
    assert ikinci.onay_yuku()["sira"] == 152


def test_ayni_sira_farkli_cihazda_kabul_edilir(db, isl):
    isl.isle("kumpas/istasyon-03/olcum", olcum_yuku(5, 12.5))
    islem = isl.isle("kumpas/istasyon-04/olcum", olcum_yuku(5, 12.5))
    assert islem.durum == "kaydedildi" and db.olcum_sayisi() == 2


def test_parca_atanmissa_uygun_red(db, isl):
    pid = db.parca_kaydet(None, "Mil-A", 12.5, 0.05, 0.05)
    oid = db.operator_ekle("Ayşe")
    db.cihaz_kaydet("istasyon-03", "İstasyon 3", "Hat-1")
    db.cihaz_secim("istasyon-03", oid, pid)

    assert isl.isle("kumpas/istasyon-03/olcum", olcum_yuku(1, 12.52)).sonuc == "UYGUN"
    assert isl.isle("kumpas/istasyon-03/olcum", olcum_yuku(2, 12.70)).sonuc == "RED"
    satir = db.olcumler()[-1]
    assert (satir["istasyon"], satir["operator_ad"], satir["parca_ad"]) == ("Hat-1", "Ayşe", "Mil-A")


def test_parca_degisse_gecmis_kayit_bozulmaz(db, isl):
    pid = db.parca_kaydet(None, "Mil-A", 12.5, 0.05, 0.05)
    db.cihaz_kaydet("istasyon-03")
    db.cihaz_secim("istasyon-03", None, pid)
    isl.isle("kumpas/istasyon-03/olcum", olcum_yuku(1, 12.52))
    db.parca_kaydet(pid, "Mil-A", 20.0, 0.01, 0.01)       # tanım sonradan değişti
    satir = db.olcumler()[0]
    assert satir["nominal"] == 12.5 and satir["sonuc"] == "UYGUN"


@pytest.mark.parametrize("yuk", [
    "bu json değil",
    "[1, 2, 3]",
    json.dumps({"sira": 1}),                                   # deger yok
    json.dumps({"deger": "abc", "sira": 1}),
    json.dumps({"deger": 12.4}),                               # sira yok
    json.dumps({"deger": 12.4, "sira": -3}),
    json.dumps({"deger": 12.4, "sira": True}),
])
def test_gecersiz_mesaj_kaydedilmez_ama_cokmez(db, isl, yuk):
    islem = isl.isle("kumpas/istasyon-03/olcum", yuk)
    assert islem.durum == "gecersiz" and islem.hata
    assert db.olcum_sayisi() == 0


def test_gecersiz_ama_sirasi_belli_mesaj_onaylanir_ki_cihaz_takilmasin(isl):
    islem = isl.isle("kumpas/istasyon-03/olcum", json.dumps({"deger": "abc", "sira": 9}))
    assert islem.onay_yuku() == {"sira": 9, "durum": "gecersiz"}


def test_zamansiz_mesaja_simdiki_zaman_verilir(db, isl):
    isl.isle("kumpas/istasyon-03/olcum", json.dumps({"deger": 12.5, "sira": 1}))
    assert len(db.olcumler()[0]["zaman"]) == 19


# -------------------------------------------------------------------- durum
def test_durum_duz_metin_ve_json(db, isl):
    isl.isle("kumpas/istasyon-03/durum", "cevrimici")
    assert db.cihaz_getir("istasyon-03")["cevrimici"] == 1
    isl.isle("kumpas/istasyon-03/durum", json.dumps({"cevrimici": True, "pil": 87, "rssi": -61}))
    c = db.cihaz_getir("istasyon-03")
    assert (c["pil"], c["rssi"]) == (87, -61)
    isl.isle("kumpas/istasyon-03/durum", "cevrimdisi")          # LWT
    c = db.cihaz_getir("istasyon-03")
    assert c["cevrimici"] == 0 and c["pil"] == 87               # pil bilgisi korunur


def test_durum_aralik_disi_pil_yoksayilir(db, isl):
    isl.isle("kumpas/istasyon-03/durum", json.dumps({"pil": 500, "rssi": 10}))
    c = db.cihaz_getir("istasyon-03")
    assert c["pil"] is None and c["rssi"] is None


# ------------------------------------------------------------------ süzgeç
def _doldur(db, isl):
    pa = db.parca_kaydet(None, "Mil-A", 12.5, 0.05, 0.05)
    pb = db.parca_kaydet(None, "Burç-B", 30.0, 0.1, 0.1)
    ay, ve = db.operator_ekle("Ayşe"), db.operator_ekle("Veli")
    db.cihaz_kaydet("c1", "Kumpas 1", "Hat-1"); db.cihaz_secim("c1", ay, pa)
    db.cihaz_kaydet("c2", "Kumpas 2", "Hat-2"); db.cihaz_secim("c2", ve, pb)
    for i, (z, d) in enumerate([("2026-03-10T09:00:00", 12.50), ("2026-03-12T09:00:00", 12.90),
                                ("2026-03-14T09:00:00", 12.51)], start=1):
        isl.isle("kumpas/c1/olcum", json.dumps({"deger": d, "sira": i, "zaman": z}))
    isl.isle("kumpas/c2/olcum", json.dumps({"deger": 30.02, "sira": 1, "zaman": "2026-03-12T10:00:00"}))


def test_filtreler(db, isl):
    _doldur(db, isl)
    assert len(db.olcumler()) == 4
    assert len(db.olcumler(baslangic="2026-03-12", bitis="2026-03-12")) == 2
    assert len(db.olcumler(istasyon="Hat-2")) == 1
    assert len(db.olcumler(parca_ad="Mil-A")) == 3
    assert len(db.olcumler(operator_ad="Veli")) == 1
    assert len(db.olcumler(sonuc="RED")) == 1
    assert len(db.olcumler(parca_ad="Mil-A", sonuc="UYGUN", baslangic="2026-03-11")) == 1
    assert db.farkli_degerler("istasyon") == ["Hat-1", "Hat-2"]


def test_sutun_adi_enjeksiyonu_engellenir(db):
    with pytest.raises(ValueError):
        db.farkli_degerler("deger; DROP TABLE olcum")


def test_tanimsiz_toleransli_parca_reddedilir(db):
    with pytest.raises(ValueError):
        db.parca_kaydet(None, "X", 10, -0.1, 0.1)
    with pytest.raises(ValueError):
        db.operator_ekle("   ")


# ------------------------------------------------------------------- rapor
def test_csv_ve_excel(db, isl, tmp_path):
    _doldur(db, isl)
    satirlar = db.olcumler()
    csv_yol, xlsx_yol = tmp_path / "r.csv", tmp_path / "r.xlsx"
    assert rapor.csv_yaz(str(csv_yol), satirlar) == 4
    icerik = csv_yol.read_text(encoding="utf-8-sig").splitlines()
    assert icerik[0].startswith("Zaman;Cihaz;İstasyon") and len(icerik) == 5

    assert rapor.excel_yaz(str(xlsx_yol), satirlar, "Deneme raporu") == 4
    from openpyxl import load_workbook
    wb = load_workbook(xlsx_yol)
    assert wb.sheetnames == ["Ölçümler", "Özet"]
    assert wb["Ölçümler"].max_row == 5


def test_ozet_hesabi(db, isl):
    _doldur(db, isl)
    oz = {s["parca"]: s for s in rapor.ozet_hesapla(db.olcumler())}
    assert oz["Mil-A"]["adet"] == 3 and oz["Mil-A"]["uygun"] == 2 and oz["Mil-A"]["red"] == 1
    assert oz["Mil-A"]["ortalama"] == pytest.approx((12.50 + 12.90 + 12.51) / 3)
    assert oz["Burç-B"]["std"] == 0.0                              # tek ölçüm
