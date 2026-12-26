"""Arayüz duman testi (ekran olmadan, Qt 'offscreen' modunda)."""
import json
import os
import random
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QSettings

from kumpas.__main__ import ornek_veri_yukle
from kumpas.arayuz import AnaPencere, uygulama_olustur
from kumpas.db import Veritabani
from kumpas.isleyici import Isleyici

EKRAN_KLASORU = os.environ.get("KUMPAS_EKRAN")          # ayarlıysa ekran görüntüleri buraya kaydedilir


@pytest.fixture
def pencere(tmp_path):
    app = uygulama_olustur()
    db = Veritabani(":memory:")
    ornek_veri_yukle(db)
    ayar = QSettings(str(tmp_path / "ayar.ini"), QSettings.IniFormat)
    p = AnaPencere(db, ayar, mqtt_kullan=False)
    p.resize(1250, 720)
    p.show()
    yield p
    p.close()
    app.processEvents()


def olcum_besle(pencere, adet=24):
    isl = Isleyici(pencere.db)
    random.seed(3)
    for i in range(1, adet + 1):
        cid = f"istasyon-0{(i % 3) + 1}"
        yuk = json.dumps({"cihaz_id": cid, "deger": round(random.gauss(12.5, 0.045), 2), "birim": "mm",
                          "sira": (i + 2) // 3})
        islem = isl.isle(f"kumpas/{cid}/olcum", yuk)
        pencere.olay_geldi("olcum", islem)
    isl.isle("kumpas/istasyon-01/durum", json.dumps({"cevrimici": True, "pil": 82, "rssi": -58}))
    isl.isle("kumpas/istasyon-02/durum", json.dumps({"cevrimici": True, "pil": 15, "rssi": -79}))
    isl.isle("kumpas/istasyon-03/durum", "cevrimdisi")
    pencere.cihazlar.yenile()


def ekran(pencere, ad):
    if EKRAN_KLASORU:
        os.makedirs(EKRAN_KLASORU, exist_ok=True)
        pencere.grab().save(os.path.join(EKRAN_KLASORU, ad))


def test_cihaz_tablosu_ve_secim(pencere):
    olcum_besle(pencere)
    t = pencere.cihazlar.tablo
    assert t.rowCount() == 3
    assert t.item(0, 0).text().endswith("Çevrimiçi") and t.item(2, 0).text().endswith("Çevrimdışı")
    assert t.item(0, 6).text() in ("UYGUN", "RED")
    ekran(pencere, "1_cihazlar.png")

    # satır seç → operatör/parça listesi dolsun, değiştirip uygula
    t.selectRow(1)
    assert pencere.cihazlar._secili_id == "istasyon-02"
    pencere.cihazlar.c_operator.setCurrentIndex(3)            # 3. operatör
    pencere.cihazlar.secimi_uygula()
    assert pencere.db.cihaz_getir("istasyon-02")["operator_id"] is not None


def test_gecmis_filtre_ve_disari_aktarma(pencere, tmp_path, monkeypatch):
    olcum_besle(pencere)
    g = pencere.gecmis
    g.listele()
    assert g.tablo.rowCount() == 24
    ekran(pencere.sekmeler.setCurrentWidget(g) or pencere, "2_gecmis.png")

    g.c_cihaz.setCurrentText("istasyon-01")
    g.listele()
    assert g.tablo.rowCount() == 8
    assert "8 ölçüm" in g.l_ozet.text()

    # dosya seçiciyi atla
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    for tur in ("xlsx", "csv"):
        yol = str(tmp_path / f"cikti.{tur}")
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (yol, ""))
        g.disari(tur)
        assert os.path.getsize(yol) > 0


def test_tanimlar_ekleme_silme(pencere, monkeypatch):
    tn = pencere.tanimlar
    tn.e_op.setText("Deneme Operatör")
    tn.operator_ekle()
    assert any(tn.l_op.item(i).text() == "Deneme Operatör" for i in range(tn.l_op.count()))
    assert pencere.cihazlar.c_operator.findText("Deneme Operatör") >= 0      # cihaz sekmesi de güncellendi
    ekran(pencere.sekmeler.setCurrentWidget(tn) or pencere, "3_tanimlar.png")

    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    tn.e_op.setText("Deneme Operatör")
    tn.operator_ekle()                                                         # aynı isim: uyarı, çökme yok


def test_gunluk_ve_hata_olayi(pencere):
    pencere.olay_geldi("hata", "kumpas/x/olcum: JSON okunamadı")
    pencere.olay_geldi("baglanti", True)
    assert "JSON okunamadı" in pencere.gunluk.toPlainText()
    assert "bağlı" in pencere.l_mqtt.text()
    ekran(pencere.sekmeler.setCurrentWidget(pencere.gunluk) or pencere, "4_gunluk.png")
