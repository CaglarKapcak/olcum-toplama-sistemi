"""PySide6 arayüzü: Cihazlar, Geçmiş, Tanımlar ve Günlük sekmeleri."""
import sqlite3
from datetime import datetime

from PySide6.QtCore import QDate, QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)

from . import __version__, rapor, tolerans
from .db import Veritabani
from .isleyici import Isleyici
from .mqtt_koprusu import MqttKoprusu

YESIL, KIRMIZI, GRI, SARI = QColor("#1b7f3b"), QColor("#b3261e"), QColor("#7a7a7a"), QColor("#8a6100")
YESIL_ARKA, KIRMIZI_ARKA = QColor("#d7f0de"), QColor("#f8d6d3")

STIL = """
QMainWindow, QWidget { font-size: 13px; }
QTabBar::tab { padding: 8px 18px; }
QTableWidget { gridline-color: #e2e2e2; alternate-background-color: #f7f8fa; }
QHeaderView::section { background: #1f3a5f; color: white; padding: 6px; border: 0; font-weight: 600; }
QPushButton { padding: 6px 14px; }
QPushButton#birincil { background: #1f3a5f; color: white; border-radius: 4px; }
QPushButton#birincil:hover { background: #2a4d7c; }
QGroupBox { font-weight: 600; margin-top: 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
"""


def hucre(metin, hizala=None, renk=None, arka=None, kalin=False):
    h = QTableWidgetItem("" if metin is None else str(metin))
    h.setFlags(h.flags() & ~Qt.ItemIsEditable)
    if hizala:
        h.setTextAlignment(hizala | Qt.AlignVCenter)
    if renk:
        h.setForeground(QBrush(renk))
    if arka:
        h.setBackground(QBrush(arka))
    if kalin:
        f = h.font(); f.setBold(True); h.setFont(f)
    return h


def sonuc_hucre(sonuc):
    if sonuc == tolerans.UYGUN:
        return hucre(sonuc, Qt.AlignCenter, YESIL, YESIL_ARKA, True)
    if sonuc == tolerans.RED:
        return hucre(sonuc, Qt.AlignCenter, KIRMIZI, KIRMIZI_ARKA, True)
    return hucre(sonuc or "—", Qt.AlignCenter, GRI)


def tablo_hazirla(sutunlar):
    t = QTableWidget(0, len(sutunlar))
    t.setHorizontalHeaderLabels(sutunlar)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    t.setSelectionMode(QAbstractItemView.SingleSelection)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setAlternatingRowColors(True)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setStretchLastSection(True)
    return t


def bicim_zaman(z):
    try:
        return datetime.strptime(z, "%Y-%m-%d %H:%M:%S").strftime("%d.%m.%Y %H:%M:%S")
    except (TypeError, ValueError):
        return z or "—"


# =============================================================== diyaloglar
class CihazDiyalogu(QDialog):
    def __init__(self, parent, cihaz_id="", ad="", istasyon="", duzenleme=False):
        super().__init__(parent)
        self.setWindowTitle("Cihaz düzenle" if duzenleme else "Cihaz ekle")
        self.e_id, self.e_ad, self.e_ist = QLineEdit(cihaz_id), QLineEdit(ad), QLineEdit(istasyon)
        self.e_id.setEnabled(not duzenleme)
        self.e_id.setPlaceholderText("örn. istasyon-03 (cihazın MQTT'de kullandığı kimlik)")
        self.e_ad.setPlaceholderText("örn. Torna kumpası")
        self.e_ist.setPlaceholderText("örn. Hat-1 / Torna-2")
        form = QFormLayout()
        form.addRow("Cihaz kimliği:", self.e_id)
        form.addRow("Cihaz adı:", self.e_ad)
        form.addRow("İstasyon:", self.e_ist)
        kutu = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        kutu.button(QDialogButtonBox.Ok).setText("Kaydet"); kutu.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        kutu.accepted.connect(self.accept); kutu.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addLayout(form); lay.addWidget(kutu)
        self.setMinimumWidth(420)

    def degerler(self):
        return self.e_id.text().strip(), self.e_ad.text().strip(), self.e_ist.text().strip()


class ParcaDiyalogu(QDialog):
    def __init__(self, parent, parca=None):
        super().__init__(parent)
        self.setWindowTitle("Parça düzenle" if parca else "Parça ekle")
        self.e_ad = QLineEdit(parca["ad"] if parca else "")
        self.s_nom = self._spin(parca["nominal"] if parca else 10.0, -99999, 99999)
        self.s_alt = self._spin(parca["alt_tol"] if parca else 0.05, 0, 9999)
        self.s_ust = self._spin(parca["ust_tol"] if parca else 0.05, 0, 9999)
        self.e_birim = QLineEdit(parca["birim"] if parca else "mm")
        self.l_sinir = QLabel()
        for s in (self.s_nom, self.s_alt, self.s_ust):
            s.valueChanged.connect(self._sinir_goster)
        self._sinir_goster()
        form = QFormLayout()
        form.addRow("Parça adı:", self.e_ad)
        form.addRow("Nominal ölçü:", self.s_nom)
        form.addRow("Alt tolerans (−):", self.s_alt)
        form.addRow("Üst tolerans (+):", self.s_ust)
        form.addRow("Birim:", self.e_birim)
        form.addRow("Kabul aralığı:", self.l_sinir)
        kutu = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        kutu.button(QDialogButtonBox.Ok).setText("Kaydet"); kutu.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        kutu.accepted.connect(self.accept); kutu.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addLayout(form); lay.addWidget(kutu)
        self.setMinimumWidth(380)

    @staticmethod
    def _spin(deger, alt, ust):
        s = QDoubleSpinBox(); s.setDecimals(4); s.setRange(alt, ust); s.setValue(deger)
        s.setSingleStep(0.01)
        return s

    def _sinir_goster(self):
        a, u = tolerans.sinirlar(self.s_nom.value(), self.s_alt.value(), self.s_ust.value())
        self.l_sinir.setText(f"{a:.4f} – {u:.4f}")

    def degerler(self):
        return (self.e_ad.text().strip(), self.s_nom.value(), self.s_alt.value(), self.s_ust.value(),
                self.e_birim.text().strip() or "mm")


class MqttAyarDiyalogu(QDialog):
    def __init__(self, parent, ayarlar: QSettings):
        super().__init__(parent)
        self.setWindowTitle("MQTT sunucu ayarları")
        self.e_sunucu = QLineEdit(ayarlar.value("mqtt/sunucu", "localhost"))
        self.s_port = QSpinBox(); self.s_port.setRange(1, 65535); self.s_port.setValue(int(ayarlar.value("mqtt/port", 1883)))
        self.e_kul = QLineEdit(ayarlar.value("mqtt/kullanici", ""))
        self.e_parola = QLineEdit(ayarlar.value("mqtt/parola", "")); self.e_parola.setEchoMode(QLineEdit.Password)
        form = QFormLayout()
        form.addRow("Sunucu adresi:", self.e_sunucu); form.addRow("Port:", self.s_port)
        form.addRow("Kullanıcı adı:", self.e_kul); form.addRow("Parola:", self.e_parola)
        not_ = QLabel("Parola boş bırakılabilir (Mosquitto anonim erişime açıksa).")
        not_.setStyleSheet("color:#777")
        kutu = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        kutu.button(QDialogButtonBox.Ok).setText("Kaydet ve bağlan"); kutu.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        kutu.accepted.connect(self.accept); kutu.rejected.connect(self.reject)
        lay = QVBoxLayout(self); lay.addLayout(form); lay.addWidget(not_); lay.addWidget(kutu)
        self.setMinimumWidth(400)

    def kaydet(self, ayarlar: QSettings):
        ayarlar.setValue("mqtt/sunucu", self.e_sunucu.text().strip() or "localhost")
        ayarlar.setValue("mqtt/port", self.s_port.value())
        ayarlar.setValue("mqtt/kullanici", self.e_kul.text().strip())
        ayarlar.setValue("mqtt/parola", self.e_parola.text())


def hata_kutusu(parent, mesaj):
    QMessageBox.warning(parent, "Uyarı", mesaj)


# ============================================================ Cihazlar sekmesi
class CihazSekmesi(QWidget):
    secim_degisti_sinyali = Signal()

    SUTUNLAR = ["Durum", "Cihaz", "İstasyon", "Operatör", "Parça", "Son ölçüm", "Sonuç", "Pil", "Sinyal", "Son görülme"]

    def __init__(self, db: Veritabani):
        super().__init__()
        self.db = db
        self.tablo = tablo_hazirla(self.SUTUNLAR)
        self.tablo.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tablo.horizontalHeader().setStretchLastSection(True)
        self.tablo.itemSelectionChanged.connect(self._satir_secildi)
        self.tablo.doubleClicked.connect(lambda *_: self.cihaz_duzenle())

        b_ekle = QPushButton("Cihaz ekle"); b_ekle.clicked.connect(self.cihaz_ekle)
        self.b_duzenle = QPushButton("Düzenle / adlandır"); self.b_duzenle.clicked.connect(self.cihaz_duzenle)
        self.b_sil = QPushButton("Sil"); self.b_sil.clicked.connect(self.cihaz_sil)
        ust = QHBoxLayout(); ust.addWidget(b_ekle); ust.addWidget(self.b_duzenle); ust.addWidget(self.b_sil); ust.addStretch()

        self.c_operator, self.c_parca = QComboBox(), QComboBox()
        self.c_operator.setMinimumWidth(180); self.c_parca.setMinimumWidth(220)
        self.b_uygula = QPushButton("Uygula"); self.b_uygula.setObjectName("birincil"); self.b_uygula.clicked.connect(self.secimi_uygula)
        self.l_secim = QLabel("Operatör ve parça seçmek için tablodan bir cihaz seç.")
        self.l_secim.setStyleSheet("color:#555")
        kutu = QGroupBox("Seçili istasyonun operatörü ve parçası")
        alt = QHBoxLayout(kutu)
        alt.addWidget(QLabel("Operatör:")); alt.addWidget(self.c_operator)
        alt.addWidget(QLabel("Parça:")); alt.addWidget(self.c_parca)
        alt.addWidget(self.b_uygula); alt.addStretch()

        lay = QVBoxLayout(self)
        lay.addLayout(ust); lay.addWidget(self.tablo, 1); lay.addWidget(self.l_secim); lay.addWidget(kutu)
        self._secili_id = None
        self.secenekleri_yenile()
        self.yenile()

    # ------------------------------------------------------------------ veri
    def secenekleri_yenile(self):
        """Operatör/parça açılır listelerini veritabanından doldurur (tanımlar değişince çağrılır)."""
        self.c_operator.clear(); self.c_parca.clear()
        self.c_operator.addItem("— seçilmedi —", None)
        for o in self.db.operatorler():
            self.c_operator.addItem(o["ad"], o["id"])
        self.c_parca.addItem("— seçilmedi —", None)
        for p in self.db.parcalar():
            self.c_parca.addItem(f'{p["ad"]}  ({p["nominal"]:g} +{p["ust_tol"]:g} / −{p["alt_tol"]:g} {p["birim"]})', p["id"])
        self._satir_secildi()

    def yenile(self):
        secili = self._secili_id
        cihazlar = self.db.cihazlar()
        self.tablo.blockSignals(True)
        self.tablo.setRowCount(len(cihazlar))
        for i, c in enumerate(cihazlar):
            cevrimici = bool(c["cevrimici"])
            son = f'{c["son_deger"]:.2f} {c["son_birim"]}' if c["son_deger"] is not None else "—"
            degerler = [
                hucre("● Çevrimiçi" if cevrimici else "○ Çevrimdışı", None, YESIL if cevrimici else GRI, None, cevrimici),
                hucre(c["ad"] if c["ad"] == c["cihaz_id"] else f'{c["ad"]}  ({c["cihaz_id"]})', None, None, None, True),
                hucre(c["istasyon"] or "—"),
                hucre(c["operator_ad"] or "—", None, None if c["operator_ad"] else GRI),
                hucre(c["parca_ad"] or "—", None, None if c["parca_ad"] else GRI),
                hucre(son, Qt.AlignRight, None, None, True),
                sonuc_hucre(c["son_sonuc"]),
                hucre(f'%{c["pil"]}' if c["pil"] is not None else "—", Qt.AlignCenter,
                      KIRMIZI if (c["pil"] is not None and c["pil"] < 20) else None),
                hucre(f'{c["rssi"]} dBm' if c["rssi"] is not None else "—", Qt.AlignCenter,
                      SARI if (c["rssi"] is not None and c["rssi"] < -75) else None),
                hucre(bicim_zaman(c["son_gorulme"])),
            ]
            for j, h in enumerate(degerler):
                h.setData(Qt.UserRole, c["cihaz_id"])
                self.tablo.setItem(i, j, h)
            if c["cihaz_id"] == secili:
                self.tablo.selectRow(i)
        self.tablo.blockSignals(False)
        self._butonlar()

    # ---------------------------------------------------------------- seçim
    def _satir_secildi(self):
        satir = self.tablo.currentRow()
        oge = self.tablo.item(satir, 0) if satir >= 0 and self.tablo.selectedItems() else None
        self._secili_id = oge.data(Qt.UserRole) if oge else None
        self._butonlar()
        if not self._secili_id:
            self.l_secim.setText("Operatör ve parça seçmek için tablodan bir cihaz seç.")
            return
        c = self.db.cihaz_getir(self._secili_id)
        self.l_secim.setText(f"Seçili cihaz: {c['ad']}  ({c['cihaz_id']})")
        self.c_operator.setCurrentIndex(max(0, self.c_operator.findData(c["operator_id"])))
        self.c_parca.setCurrentIndex(max(0, self.c_parca.findData(c["parca_id"])))

    def _butonlar(self):
        var = self._secili_id is not None
        for b in (self.b_duzenle, self.b_sil, self.b_uygula, self.c_operator, self.c_parca):
            b.setEnabled(var)

    def secimi_uygula(self):
        if self._secili_id:
            self.db.cihaz_secim(self._secili_id, self.c_operator.currentData(), self.c_parca.currentData())
            self.yenile()

    # ----------------------------------------------------------------- cihaz
    def cihaz_ekle(self):
        d = CihazDiyalogu(self)
        if d.exec() == QDialog.Accepted:
            cid, ad, ist = d.degerler()
            try:
                self.db.cihaz_kaydet(cid, ad, ist)
            except ValueError as e:
                return hata_kutusu(self, str(e))
            self._secili_id = cid
            self.yenile()

    def cihaz_duzenle(self):
        if not self._secili_id:
            return
        c = self.db.cihaz_getir(self._secili_id)
        d = CihazDiyalogu(self, c["cihaz_id"], c["ad"], c["istasyon"], duzenleme=True)
        if d.exec() == QDialog.Accepted:
            cid, ad, ist = d.degerler()
            self.db.cihaz_kaydet(cid, ad, ist)
            self.yenile()

    def cihaz_sil(self):
        if not self._secili_id:
            return
        if QMessageBox.question(self, "Cihazı sil",
                                f"'{self._secili_id}' cihazı listeden silinsin mi?\n"
                                "Geçmiş ölçümler silinmez; cihaz yeniden mesaj gönderirse listeye tekrar eklenir.") == QMessageBox.Yes:
            self.db.cihaz_sil(self._secili_id)
            self._secili_id = None
            self.yenile()


# ============================================================== Geçmiş sekmesi
class GecmisSekmesi(QWidget):
    SUTUNLAR = ["Zaman", "Cihaz", "İstasyon", "Operatör", "Parça", "Sıra", "Değer", "Nominal", "Alt sınır", "Üst sınır", "Sonuç"]
    LIMIT = 20000

    def __init__(self, db: Veritabani):
        super().__init__()
        self.db = db
        self.satirlar = []

        self.d_bas, self.d_bit = QDateEdit(QDate.currentDate().addDays(-7)), QDateEdit(QDate.currentDate())
        for d in (self.d_bas, self.d_bit):
            d.setCalendarPopup(True); d.setDisplayFormat("dd.MM.yyyy")
        self.c_istasyon, self.c_parca, self.c_operator, self.c_cihaz = QComboBox(), QComboBox(), QComboBox(), QComboBox()
        self.c_sonuc = QComboBox(); self.c_sonuc.addItems(["Tümü", tolerans.UYGUN, tolerans.RED, tolerans.TANIMSIZ])
        for c in (self.c_istasyon, self.c_parca, self.c_operator, self.c_cihaz):
            c.setMinimumWidth(130)

        b_ara = QPushButton("Listele"); b_ara.setObjectName("birincil"); b_ara.clicked.connect(self.listele)
        b_temizle = QPushButton("Süzgeçleri sıfırla"); b_temizle.clicked.connect(self.sifirla)
        b_excel = QPushButton("Excel'e aktar"); b_excel.clicked.connect(lambda: self.disari("xlsx"))
        b_csv = QPushButton("CSV'ye aktar"); b_csv.clicked.connect(lambda: self.disari("csv"))

        sat1 = QHBoxLayout()
        for ad, w in (("Başlangıç:", self.d_bas), ("Bitiş:", self.d_bit), ("İstasyon:", self.c_istasyon),
                      ("Cihaz:", self.c_cihaz)):
            sat1.addWidget(QLabel(ad)); sat1.addWidget(w)
        sat1.addStretch()
        sat2 = QHBoxLayout()
        for ad, w in (("Parça:", self.c_parca), ("Operatör:", self.c_operator), ("Sonuç:", self.c_sonuc)):
            sat2.addWidget(QLabel(ad)); sat2.addWidget(w)
        sat2.addWidget(b_ara); sat2.addWidget(b_temizle); sat2.addStretch(); sat2.addWidget(b_excel); sat2.addWidget(b_csv)

        self.tablo = tablo_hazirla(self.SUTUNLAR)
        self.tablo.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tablo.horizontalHeader().setStretchLastSection(True)
        self.l_ozet = QLabel("")
        lay = QVBoxLayout(self)
        lay.addLayout(sat1); lay.addLayout(sat2); lay.addWidget(self.tablo, 1); lay.addWidget(self.l_ozet)
        self.listeleri_yenile()
        self.listele()

    def _doldur(self, combo, degerler):
        onceki = combo.currentText()
        combo.blockSignals(True)
        combo.clear(); combo.addItem("Tümü"); combo.addItems(degerler)
        i = combo.findText(onceki)
        combo.setCurrentIndex(max(0, i))
        combo.blockSignals(False)

    def listeleri_yenile(self):
        self._doldur(self.c_istasyon, self.db.farkli_degerler("istasyon"))
        self._doldur(self.c_parca, self.db.farkli_degerler("parca_ad"))
        self._doldur(self.c_operator, self.db.farkli_degerler("operator_ad"))
        self._doldur(self.c_cihaz, self.db.farkli_degerler("cihaz_id"))

    def sifirla(self):
        self.d_bas.setDate(QDate.currentDate().addDays(-7)); self.d_bit.setDate(QDate.currentDate())
        for c in (self.c_istasyon, self.c_parca, self.c_operator, self.c_cihaz, self.c_sonuc):
            c.setCurrentIndex(0)
        self.listele()

    @staticmethod
    def _secim(combo):
        return None if combo.currentIndex() <= 0 else combo.currentText()

    def listele(self):
        self.listeleri_yenile()
        self.satirlar = self.db.olcumler(
            baslangic=self.d_bas.date().toString("yyyy-MM-dd"), bitis=self.d_bit.date().toString("yyyy-MM-dd"),
            cihaz_id=self._secim(self.c_cihaz), istasyon=self._secim(self.c_istasyon),
            parca_ad=self._secim(self.c_parca), operator_ad=self._secim(self.c_operator),
            sonuc=self._secim(self.c_sonuc), limit=self.LIMIT)
        self.tablo.setUpdatesEnabled(False)
        self.tablo.setRowCount(len(self.satirlar))
        for i, r in enumerate(self.satirlar):
            alt, ust = (tolerans.sinirlar(r["nominal"], r["alt_tol"], r["ust_tol"]) if r["nominal"] is not None else (None, None))
            hs = [hucre(bicim_zaman(r["zaman"])), hucre(r["cihaz_id"]), hucre(r["istasyon"] or "—"),
                  hucre(r["operator_ad"] or "—"), hucre(r["parca_ad"] or "—"), hucre(r["sira"], Qt.AlignRight),
                  hucre(f'{r["deger"]:.3f} {r["birim"]}', Qt.AlignRight, None, None, True),
                  hucre(f'{r["nominal"]:g}' if r["nominal"] is not None else "—", Qt.AlignRight),
                  hucre(f"{alt:.3f}" if alt is not None else "—", Qt.AlignRight),
                  hucre(f"{ust:.3f}" if ust is not None else "—", Qt.AlignRight),
                  sonuc_hucre(r["sonuc"])]
            for j, h in enumerate(hs):
                self.tablo.setItem(i, j, h)
        self.tablo.setUpdatesEnabled(True)
        n = len(self.satirlar)
        u = sum(1 for r in self.satirlar if r["sonuc"] == tolerans.UYGUN)
        k = sum(1 for r in self.satirlar if r["sonuc"] == tolerans.RED)
        oran = f"  ·  uygunluk %{100 * u / (u + k):.1f}" if (u + k) else ""
        uyari = f"  ·  ilk {self.LIMIT} kayıt gösteriliyor, süzgeci daralt" if n >= self.LIMIT else ""
        self.l_ozet.setText(f"{n} ölçüm  ·  UYGUN: {u}  ·  RED: {k}{oran}{uyari}")

    def disari(self, tur):
        if not self.satirlar:
            return hata_kutusu(self, "Dışa aktarılacak ölçüm yok. Önce süzgeci ayarlayıp Listele'ye bas.")
        ad = f"olcumler_{datetime.now():%Y%m%d_%H%M}.{tur}"
        yol, _ = QFileDialog.getSaveFileName(self, "Dışa aktar", ad,
                                             "Excel (*.xlsx)" if tur == "xlsx" else "CSV (*.csv)")
        if not yol:
            return
        try:
            if tur == "xlsx":
                aciklama = (f"{self.d_bas.date().toString('dd.MM.yyyy')} – {self.d_bit.date().toString('dd.MM.yyyy')} "
                            f"tarih aralığı, {len(self.satirlar)} ölçüm")
                rapor.excel_yaz(yol, self.satirlar, aciklama)
            else:
                rapor.csv_yaz(yol, self.satirlar)
        except OSError as e:
            return hata_kutusu(self, f"Dosya yazılamadı (Excel'de açık olabilir):\n{e}")
        QMessageBox.information(self, "Tamam", f"{len(self.satirlar)} ölçüm kaydedildi:\n{yol}")


# ============================================================== Tanımlar sekmesi
class TanimSekmesi(QWidget):
    degisti = Signal()

    def __init__(self, db: Veritabani):
        super().__init__()
        self.db = db
        # operatörler
        self.l_op = QListWidget()
        self.e_op = QLineEdit(); self.e_op.setPlaceholderText("Yeni operatör adı"); self.e_op.returnPressed.connect(self.operator_ekle)
        b_op_ekle = QPushButton("Ekle"); b_op_ekle.clicked.connect(self.operator_ekle)
        b_op_sil = QPushButton("Seçiliyi sil"); b_op_sil.clicked.connect(self.operator_sil)
        sol = QGroupBox("Operatörler"); sl = QVBoxLayout(sol)
        satir = QHBoxLayout(); satir.addWidget(self.e_op); satir.addWidget(b_op_ekle)
        sl.addWidget(self.l_op, 1); sl.addLayout(satir); sl.addWidget(b_op_sil)
        # parçalar
        self.t_parca = tablo_hazirla(["Parça", "Nominal", "Alt tol.", "Üst tol.", "Birim", "Kabul aralığı"])
        self.t_parca.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.t_parca.doubleClicked.connect(lambda *_: self.parca_duzenle())
        b_p_ekle = QPushButton("Parça ekle"); b_p_ekle.setObjectName("birincil"); b_p_ekle.clicked.connect(self.parca_ekle)
        b_p_duz = QPushButton("Düzenle"); b_p_duz.clicked.connect(self.parca_duzenle)
        b_p_sil = QPushButton("Sil"); b_p_sil.clicked.connect(self.parca_sil)
        sag = QGroupBox("Parça tanımları (nominal ölçü ve tolerans)"); sg = QVBoxLayout(sag)
        bl = QHBoxLayout(); bl.addWidget(b_p_ekle); bl.addWidget(b_p_duz); bl.addWidget(b_p_sil); bl.addStretch()
        sg.addLayout(bl); sg.addWidget(self.t_parca, 1)

        lay = QHBoxLayout(self); lay.addWidget(sol, 1); lay.addWidget(sag, 3)
        self.yenile()

    def yenile(self):
        self.l_op.clear()
        for o in self.db.operatorler():
            oge = QListWidgetItem(o["ad"]); oge.setData(Qt.UserRole, o["id"]); self.l_op.addItem(oge)
        parcalar = self.db.parcalar()
        self.t_parca.setRowCount(len(parcalar))
        for i, p in enumerate(parcalar):
            a, u = tolerans.sinirlar(p["nominal"], p["alt_tol"], p["ust_tol"])
            hs = [hucre(p["ad"], None, None, None, True), hucre(f'{p["nominal"]:g}', Qt.AlignRight),
                  hucre(f'−{p["alt_tol"]:g}', Qt.AlignRight), hucre(f'+{p["ust_tol"]:g}', Qt.AlignRight),
                  hucre(p["birim"], Qt.AlignCenter), hucre(f"{a:.4f} – {u:.4f}")]
            for j, h in enumerate(hs):
                h.setData(Qt.UserRole, p["id"]); self.t_parca.setItem(i, j, h)

    def operator_ekle(self):
        try:
            self.db.operator_ekle(self.e_op.text())
        except ValueError as e:
            return hata_kutusu(self, str(e))
        except sqlite3.IntegrityError:
            return hata_kutusu(self, "Bu isimde bir operatör zaten var.")
        self.e_op.clear(); self.yenile(); self.degisti.emit()

    def operator_sil(self):
        oge = self.l_op.currentItem()
        if oge and QMessageBox.question(self, "Operatörü sil", f"'{oge.text()}' silinsin mi?\n"
                                        "Geçmiş ölçümlerdeki adı korunur.") == QMessageBox.Yes:
            self.db.operator_sil(oge.data(Qt.UserRole)); self.yenile(); self.degisti.emit()

    def _secili_parca(self):
        i = self.t_parca.currentRow()
        oge = self.t_parca.item(i, 0) if i >= 0 else None
        return self.db.parca_getir(oge.data(Qt.UserRole)) if oge else None

    def parca_ekle(self):
        self._parca_kaydet(None, ParcaDiyalogu(self))

    def parca_duzenle(self):
        p = self._secili_parca()
        if p:
            self._parca_kaydet(p["id"], ParcaDiyalogu(self, p))

    def _parca_kaydet(self, parca_id, dlg):
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            self.db.parca_kaydet(parca_id, *dlg.degerler())
        except ValueError as e:
            return hata_kutusu(self, str(e))
        except sqlite3.IntegrityError:
            return hata_kutusu(self, "Bu isimde bir parça zaten var.")
        self.yenile(); self.degisti.emit()

    def parca_sil(self):
        p = self._secili_parca()
        if p and QMessageBox.question(self, "Parçayı sil", f"'{p['ad']}' silinsin mi?\n"
                                      "Bu parçayı kullanan cihazların seçimi boşalır; geçmiş ölçümler korunur.") == QMessageBox.Yes:
            self.db.parca_sil(p["id"]); self.yenile(); self.degisti.emit()


# ================================================================= ana pencere
class Haberci(QObject):
    """MQTT iş parçacığından arayüz iş parçacığına güvenli olay aktarımı."""
    olay = Signal(str, object)


class AnaPencere(QMainWindow):
    def __init__(self, db: Veritabani, ayarlar: QSettings, mqtt_kullan=True):
        super().__init__()
        self.db, self.ayarlar, self.mqtt_kullan = db, ayarlar, mqtt_kullan
        self.setWindowTitle(f"Kumpas Hub — Ölçüm Toplama Sistemi  v{__version__}")
        self.resize(1250, 720)

        self.cihazlar = CihazSekmesi(db)
        self.gecmis = GecmisSekmesi(db)
        self.tanimlar = TanimSekmesi(db)
        self.gunluk = QPlainTextEdit(); self.gunluk.setReadOnly(True); self.gunluk.setMaximumBlockCount(2000)
        self.sekmeler = QTabWidget()
        for w, ad in ((self.cihazlar, "Cihazlar"), (self.gecmis, "Geçmiş ölçümler"),
                      (self.tanimlar, "Parça ve operatörler"), (self.gunluk, "Günlük")):
            self.sekmeler.addTab(w, ad)
        self.setCentralWidget(self.sekmeler)

        self.l_mqtt = QLabel(); self.statusBar().addPermanentWidget(self.l_mqtt)
        self.l_say = QLabel(); self.statusBar().addWidget(self.l_say)
        self._mqtt_durum(False)

        m = self.menuBar().addMenu("&Dosya")
        a1 = QAction("MQTT sunucu ayarları…", self); a1.triggered.connect(self.mqtt_ayarlari); m.addAction(a1)
        m.addSeparator()
        a2 = QAction("Çıkış", self); a2.triggered.connect(self.close); m.addAction(a2)
        y = self.menuBar().addMenu("&Yardım")
        a3 = QAction("Hakkında", self); a3.triggered.connect(self.hakkinda); y.addAction(a3)

        self.tanimlar.degisti.connect(self.tanimlar_degisti)
        self.sekmeler.currentChanged.connect(self._sekme_degisti)
        self.haberci = Haberci(); self.haberci.olay.connect(self.olay_geldi)
        self.kopru = None

        self.zamanlayici = QTimer(self); self.zamanlayici.timeout.connect(self.cihazlar.yenile); self.zamanlayici.start(30000)
        self._sayac_guncelle()
        if mqtt_kullan:
            self.mqtt_baslat()

    # ---------------------------------------------------------------- mqtt
    def mqtt_baslat(self):
        if self.kopru:
            self.kopru.durdur()
        a = self.ayarlar
        self.kopru = MqttKoprusu(Isleyici(self.db), a.value("mqtt/sunucu", "localhost"), int(a.value("mqtt/port", 1883)),
                                 a.value("mqtt/kullanici", ""), a.value("mqtt/parola", ""),
                                 geri_cagri=self.haberci.olay.emit)
        self._log(f"MQTT bağlanıyor: {a.value('mqtt/sunucu', 'localhost')}:{a.value('mqtt/port', 1883)}")
        self.kopru.baslat()

    def mqtt_ayarlari(self):
        d = MqttAyarDiyalogu(self, self.ayarlar)
        if d.exec() == QDialog.Accepted:
            d.kaydet(self.ayarlar)
            self.mqtt_baslat()

    def _mqtt_durum(self, bagli):
        self.l_mqtt.setText("  ● MQTT bağlı  " if bagli else "  ○ MQTT bağlı değil  ")
        self.l_mqtt.setStyleSheet(f"color: {'#1b7f3b' if bagli else '#b3261e'}; font-weight: 600")

    # ---------------------------------------------------------------- olaylar
    def olay_geldi(self, olay, veri):
        if olay == "baglanti":
            self._mqtt_durum(bool(veri)); self._log("MQTT bağlandı" if veri else "MQTT bağlantısı koptu, yeniden deneniyor…")
        elif olay == "olcum":
            self._log(f"{veri.cihaz_id}: sıra {veri.sira}  {veri.deger:.3f} {veri.birim}  → {veri.sonuc}"
                      + ("   (tekrar, atlandı)" if veri.durum == "tekrar" else ""))
            self.cihazlar.yenile(); self._sayac_guncelle()
            if self.sekmeler.currentWidget() is self.gecmis and veri.durum == "kaydedildi":
                self.gecmis.listele()
        elif olay == "durum":
            self.cihazlar.yenile()
        elif olay == "hata":
            self._log(f"UYARI: {veri}"); self.statusBar().showMessage(str(veri), 6000)

    def tanimlar_degisti(self):
        self.cihazlar.secenekleri_yenile(); self.cihazlar.yenile()

    def _sekme_degisti(self, i):
        if self.sekmeler.widget(i) is self.gecmis:
            self.gecmis.listele()
        elif self.sekmeler.widget(i) is self.cihazlar:
            self.cihazlar.yenile()

    def _sayac_guncelle(self):
        self.l_say.setText(f"Toplam kayıtlı ölçüm: {self.db.olcum_sayisi()}")

    def _log(self, metin):
        self.gunluk.appendPlainText(f"{datetime.now():%H:%M:%S}  {metin}")

    def hakkinda(self):
        QMessageBox.about(self, "Hakkında", f"Kumpas Ölçüm Toplama Sistemi  v{__version__}\n\n"
                          "Atölyedeki dijital kumpaslardan MQTT ile ölçüm toplar, parça toleransına göre "
                          "UYGUN/RED işaretler ve Excel/CSV olarak raporlar.")

    def closeEvent(self, e):
        if self.kopru:
            self.kopru.durdur()
        super().closeEvent(e)


def uygulama_olustur():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(STIL)
    return app
