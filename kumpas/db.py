"""SQLite veritabanı katmanı.

Tüm SQL burada tutulur; ileride PostgreSQL'e geçilirse yalnızca bu dosya değişir.
Tek bağlantı bir kilitle paylaşılır (MQTT iş parçacığı ve arayüz aynı anda kullanır).
"""
import sqlite3
import threading
from datetime import datetime

SEMA = """
CREATE TABLE IF NOT EXISTS operator (
    id  INTEGER PRIMARY KEY AUTOINCREMENT,
    ad  TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS parca (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ad      TEXT NOT NULL UNIQUE,
    nominal REAL NOT NULL,
    alt_tol REAL NOT NULL,
    ust_tol REAL NOT NULL,
    birim   TEXT NOT NULL DEFAULT 'mm'
);
CREATE TABLE IF NOT EXISTS cihaz (
    cihaz_id    TEXT PRIMARY KEY,
    ad          TEXT NOT NULL,
    istasyon    TEXT NOT NULL DEFAULT '',
    operator_id INTEGER REFERENCES operator(id) ON DELETE SET NULL,
    parca_id    INTEGER REFERENCES parca(id)    ON DELETE SET NULL,
    cevrimici   INTEGER NOT NULL DEFAULT 0,
    pil         INTEGER,
    rssi        INTEGER,
    son_gorulme TEXT
);
-- Ölçüm satırı, kaydedildiği andaki operatör/parça/tolerans bilgisini kopyalar:
-- sonradan parça tanımı değişse bile geçmiş kayıtlar bozulmaz.
CREATE TABLE IF NOT EXISTS olcum (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    cihaz_id    TEXT    NOT NULL,
    istasyon    TEXT    NOT NULL DEFAULT '',
    operator_ad TEXT    NOT NULL DEFAULT '',
    parca_ad    TEXT    NOT NULL DEFAULT '',
    nominal     REAL,
    alt_tol     REAL,
    ust_tol     REAL,
    sira        INTEGER NOT NULL,
    deger       REAL    NOT NULL,
    birim       TEXT    NOT NULL DEFAULT 'mm',
    zaman       TEXT    NOT NULL,
    sonuc       TEXT    NOT NULL,
    kayit       TEXT    NOT NULL,
    UNIQUE (cihaz_id, sira)
);
CREATE INDEX IF NOT EXISTS ix_olcum_zaman ON olcum (zaman);
"""

ZAMAN_BICIMI = "%Y-%m-%d %H:%M:%S"


def simdi() -> str:
    return datetime.now().strftime(ZAMAN_BICIMI)


class Veritabani:
    def __init__(self, yol: str = ":memory:"):
        self.yol = yol
        self._kilit = threading.RLock()
        self._c = sqlite3.connect(yol, timeout=10, check_same_thread=False)
        self._c.row_factory = sqlite3.Row
        self._c.execute("PRAGMA foreign_keys = ON")
        if yol != ":memory:":
            self._c.execute("PRAGMA journal_mode = WAL")
        self._c.executescript(SEMA)
        self._c.commit()

    def kapat(self):
        with self._kilit:
            self._c.close()

    def _calistir(self, sql, args=()):
        with self._kilit:
            imlec = self._c.execute(sql, args)
            self._c.commit()
            return imlec

    def _sorgu(self, sql, args=()):
        with self._kilit:
            return self._c.execute(sql, args).fetchall()

    # ------------------------------------------------------------------ operatör
    def operatorler(self):
        return self._sorgu("SELECT * FROM operator ORDER BY ad COLLATE NOCASE")

    def operator_ekle(self, ad: str) -> int:
        ad = ad.strip()
        if not ad:
            raise ValueError("Operatör adı boş olamaz")
        return self._calistir("INSERT INTO operator (ad) VALUES (?)", (ad,)).lastrowid

    def operator_sil(self, op_id: int):
        self._calistir("DELETE FROM operator WHERE id = ?", (op_id,))

    # --------------------------------------------------------------------- parça
    def parcalar(self):
        return self._sorgu("SELECT * FROM parca ORDER BY ad COLLATE NOCASE")

    def parca_kaydet(self, parca_id, ad, nominal, alt_tol, ust_tol, birim="mm") -> int:
        ad = ad.strip()
        if not ad:
            raise ValueError("Parça adı boş olamaz")
        if alt_tol < 0 or ust_tol < 0:
            raise ValueError("Toleranslar pozitif girilmelidir (örn. alt 0.05, üst 0.05)")
        if parca_id is None:
            return self._calistir(
                "INSERT INTO parca (ad, nominal, alt_tol, ust_tol, birim) VALUES (?, ?, ?, ?, ?)",
                (ad, nominal, alt_tol, ust_tol, birim)).lastrowid
        self._calistir(
            "UPDATE parca SET ad=?, nominal=?, alt_tol=?, ust_tol=?, birim=? WHERE id=?",
            (ad, nominal, alt_tol, ust_tol, birim, parca_id))
        return parca_id

    def parca_sil(self, parca_id: int):
        self._calistir("DELETE FROM parca WHERE id = ?", (parca_id,))

    def parca_getir(self, parca_id):
        if parca_id is None:
            return None
        r = self._sorgu("SELECT * FROM parca WHERE id = ?", (parca_id,))
        return r[0] if r else None

    # --------------------------------------------------------------------- cihaz
    def cihazlar(self):
        """Cihazlar + atanmış operatör/parça + son ölçüm bilgisi (cihaz ekranı için)."""
        return self._sorgu("""
            SELECT c.*, o.ad AS operator_ad, p.ad AS parca_ad,
                   (SELECT deger FROM olcum WHERE cihaz_id = c.cihaz_id ORDER BY id DESC LIMIT 1) AS son_deger,
                   (SELECT birim FROM olcum WHERE cihaz_id = c.cihaz_id ORDER BY id DESC LIMIT 1) AS son_birim,
                   (SELECT sonuc FROM olcum WHERE cihaz_id = c.cihaz_id ORDER BY id DESC LIMIT 1) AS son_sonuc,
                   (SELECT zaman FROM olcum WHERE cihaz_id = c.cihaz_id ORDER BY id DESC LIMIT 1) AS son_zaman
            FROM cihaz c
            LEFT JOIN operator o ON o.id = c.operator_id
            LEFT JOIN parca    p ON p.id = c.parca_id
            ORDER BY c.cihaz_id COLLATE NOCASE""")

    def cihaz_getir(self, cihaz_id: str):
        r = self._sorgu("SELECT * FROM cihaz WHERE cihaz_id = ?", (cihaz_id,))
        return r[0] if r else None

    def cihaz_kaydet(self, cihaz_id: str, ad: str = "", istasyon: str = ""):
        """Yeni cihaz ekler; varsa yalnızca ad ve istasyonu günceller (seçimleri korur)."""
        cihaz_id = cihaz_id.strip()
        if not cihaz_id:
            raise ValueError("Cihaz kimliği boş olamaz")
        ad = ad.strip() or cihaz_id
        self._calistir("""
            INSERT INTO cihaz (cihaz_id, ad, istasyon) VALUES (?, ?, ?)
            ON CONFLICT(cihaz_id) DO UPDATE SET ad = excluded.ad, istasyon = excluded.istasyon""",
                       (cihaz_id, ad, istasyon.strip()))

    def cihaz_otomatik_ekle(self, cihaz_id: str):
        """Bilinmeyen cihazdan mesaj gelirse adını değiştirmeden ekler."""
        self._calistir("INSERT OR IGNORE INTO cihaz (cihaz_id, ad) VALUES (?, ?)", (cihaz_id, cihaz_id))

    def cihaz_sil(self, cihaz_id: str):
        self._calistir("DELETE FROM cihaz WHERE cihaz_id = ?", (cihaz_id,))

    def cihaz_secim(self, cihaz_id: str, operator_id, parca_id):
        self._calistir("UPDATE cihaz SET operator_id = ?, parca_id = ? WHERE cihaz_id = ?",
                       (operator_id, parca_id, cihaz_id))

    def cihaz_durum(self, cihaz_id: str, cevrimici=None, pil=None, rssi=None):
        self.cihaz_otomatik_ekle(cihaz_id)
        alanlar, args = ["son_gorulme = ?"], [simdi()]
        if cevrimici is not None:
            alanlar.append("cevrimici = ?"); args.append(1 if cevrimici else 0)
        if pil is not None:
            alanlar.append("pil = ?"); args.append(int(pil))
        if rssi is not None:
            alanlar.append("rssi = ?"); args.append(int(rssi))
        self._calistir(f"UPDATE cihaz SET {', '.join(alanlar)} WHERE cihaz_id = ?", (*args, cihaz_id))

    # -------------------------------------------------------------------- ölçüm
    def olcum_ekle(self, *, cihaz_id, sira, deger, birim, zaman, sonuc,
                   istasyon="", operator_ad="", parca_ad="", nominal=None, alt_tol=None, ust_tol=None) -> bool:
        """Yeni kayıtsa True; aynı (cihaz, sıra) daha önce kaydedilmişse False (tekrar eleme)."""
        imlec = self._calistir("""
            INSERT OR IGNORE INTO olcum
              (cihaz_id, istasyon, operator_ad, parca_ad, nominal, alt_tol, ust_tol,
               sira, deger, birim, zaman, sonuc, kayit)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                               (cihaz_id, istasyon, operator_ad, parca_ad, nominal, alt_tol, ust_tol,
                                sira, deger, birim, zaman, sonuc, simdi()))
        return imlec.rowcount == 1

    def olcumler(self, baslangic=None, bitis=None, cihaz_id=None, istasyon=None,
                 parca_ad=None, operator_ad=None, sonuc=None, limit=None):
        """Tarih (YYYY-MM-DD), cihaz, istasyon, parça, operatör ve sonuca göre süzülmüş ölçümler (yeniden eskiye)."""
        kosul, args = [], []
        if baslangic:
            kosul.append("zaman >= ?"); args.append(f"{baslangic} 00:00:00")
        if bitis:
            kosul.append("zaman <= ?"); args.append(f"{bitis} 23:59:59")
        for sutun, deger in (("cihaz_id", cihaz_id), ("istasyon", istasyon), ("parca_ad", parca_ad),
                             ("operator_ad", operator_ad), ("sonuc", sonuc)):
            if deger:
                kosul.append(f"{sutun} = ?"); args.append(deger)
        sql = "SELECT * FROM olcum"
        if kosul:
            sql += " WHERE " + " AND ".join(kosul)
        sql += " ORDER BY zaman DESC, id DESC"
        if limit:
            sql += f" LIMIT {int(limit)}"
        return self._sorgu(sql, args)

    def olcum_sayisi(self) -> int:
        return self._sorgu("SELECT COUNT(*) AS n FROM olcum")[0]["n"]

    def farkli_degerler(self, sutun: str):
        """Süzgeç listeleri için: ölçüm tablosundaki farklı istasyon / parça / operatör / cihaz değerleri."""
        if sutun not in ("istasyon", "parca_ad", "operator_ad", "cihaz_id"):
            raise ValueError("geçersiz sütun")
        return [r[0] for r in self._sorgu(
            f"SELECT DISTINCT {sutun} FROM olcum WHERE {sutun} <> '' ORDER BY {sutun} COLLATE NOCASE")]
