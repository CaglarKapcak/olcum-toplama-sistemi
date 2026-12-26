"""Uygulamayı başlatır:  python -m kumpas   (yardım için: python -m kumpas --help)"""
import argparse
import os
import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtGui import QIcon

from .arayuz import AnaPencere, uygulama_olustur
from .db import Veritabani


def varsayilan_db_yolu() -> str:
    klasor = Path(os.environ.get("KUMPAS_VERI") or Path.home() / "KumpasOlcum")
    klasor.mkdir(parents=True, exist_ok=True)
    return str(klasor / "olcumler.db")


def ornek_veri_yukle(db: Veritabani):
    """Deneme için örnek operatör, parça ve cihaz tanımları (simülatörün istasyon-01..03 cihazlarıyla uyumlu)."""
    for ad in ("Ayşe Yılmaz", "Mehmet Demir", "Zeynep Kaya"):
        try:
            db.operator_ekle(ad)
        except Exception:                                  # zaten varsa geç
            pass
    try:
        db.parca_kaydet(None, "Mil Ø12.5", 12.5, 0.05, 0.05)
        db.parca_kaydet(None, "Burç Ø30", 30.0, 0.10, 0.10)
    except Exception:
        pass
    ops = db.operatorler()
    mil = next(p for p in db.parcalar() if p["ad"] == "Mil Ø12.5")      # simülatörün varsayılan nominali (12.5 mm)
    for i, (cid, ad, ist) in enumerate((("istasyon-01", "Torna kumpası", "Torna-1"),
                                        ("istasyon-02", "Freze kumpası", "Freze-1"),
                                        ("istasyon-03", "Montaj kumpası", "Montaj-1"))):
        db.cihaz_kaydet(cid, ad, ist)
        db.cihaz_secim(cid, ops[i % len(ops)]["id"], mil["id"])


def main(argv=None):
    p = argparse.ArgumentParser(prog="kumpas", description="Kumpas Ölçüm Toplama Sistemi")
    p.add_argument("--db", help="veritabanı dosyası (varsayılan: ~/KumpasOlcum/olcumler.db)")
    p.add_argument("--mqtt-yok", action="store_true", help="MQTT'ye bağlanmadan aç (yalnızca geçmişe bakmak için)")
    p.add_argument("--ornek-veri", action="store_true", help="örnek operatör/parça/cihaz tanımlarını yükle")
    a = p.parse_args(argv)

    app = uygulama_olustur()
    app.setOrganizationName("Kumpas"); app.setApplicationName("OlcumToplama")
    db = Veritabani(a.db or varsayilan_db_yolu())
    if a.ornek_veri:
        ornek_veri_yukle(db)
    ikon = Path(__file__).resolve().parent.parent / "assets" / "icon.png"
    if ikon.exists():
        app.setWindowIcon(QIcon(str(ikon)))
    pencere = AnaPencere(db, QSettings("Kumpas", "OlcumToplama"), mqtt_kullan=not a.mqtt_yok)
    pencere.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
