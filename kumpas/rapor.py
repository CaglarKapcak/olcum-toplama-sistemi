"""Ölçümleri CSV ve Excel (xlsx) olarak dışa aktarır."""
import csv
import statistics
from collections import defaultdict

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

BASLIKLAR = ["Zaman", "Cihaz", "İstasyon", "Operatör", "Parça", "Sıra", "Değer", "Birim",
             "Nominal", "Alt tol.", "Üst tol.", "Sonuç"]


def _satir(r) -> list:
    return [r["zaman"], r["cihaz_id"], r["istasyon"], r["operator_ad"], r["parca_ad"], r["sira"],
            r["deger"], r["birim"], r["nominal"], r["alt_tol"], r["ust_tol"], r["sonuc"]]


def csv_yaz(yol: str, olcumler) -> int:
    """Türkçe Excel'in doğrudan açabilmesi için ';' ayırıcı ve UTF-8 BOM kullanır."""
    with open(yol, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(BASLIKLAR)
        for r in olcumler:
            w.writerow(["" if x is None else x for x in _satir(r)])
    return len(olcumler)


def ozet_hesapla(olcumler) -> list[dict]:
    """Parça bazında adet, UYGUN/RED sayısı, ortalama, standart sapma, min, max."""
    gruplar = defaultdict(list)
    for r in olcumler:
        gruplar[(r["parca_ad"] or "(parça atanmamış)", r["birim"])].append(r)
    cikti = []
    for (parca, birim), liste in sorted(gruplar.items()):
        degerler = [r["deger"] for r in liste]
        cikti.append({
            "parca": parca, "birim": birim, "adet": len(liste),
            "uygun": sum(1 for r in liste if r["sonuc"] == "UYGUN"),
            "red": sum(1 for r in liste if r["sonuc"] == "RED"),
            "ortalama": statistics.fmean(degerler),
            "std": statistics.stdev(degerler) if len(degerler) > 1 else 0.0,
            "min": min(degerler), "max": max(degerler),
        })
    return cikti


def excel_yaz(yol: str, olcumler, aciklama: str = "") -> int:
    wb = Workbook()
    ws = wb.active
    ws.title = "Ölçümler"
    ws.append(BASLIKLAR)
    baslik_dolgu = PatternFill("solid", fgColor="1F3A5F")
    for hucre in ws[1]:
        hucre.font = Font(bold=True, color="FFFFFF")
        hucre.fill = baslik_dolgu
        hucre.alignment = Alignment(horizontal="center")
    yesil = PatternFill("solid", fgColor="D5F0DC")
    kirmizi = PatternFill("solid", fgColor="F8D2D2")
    for r in olcumler:
        ws.append(_satir(r))
        sonuc_hucre = ws.cell(row=ws.max_row, column=len(BASLIKLAR))
        sonuc_hucre.fill = yesil if r["sonuc"] == "UYGUN" else kirmizi if r["sonuc"] == "RED" else PatternFill()
    genislik = [20, 16, 14, 16, 18, 8, 10, 7, 10, 9, 9, 11]
    for i, g in enumerate(genislik, start=1):
        ws.column_dimensions[get_column_letter(i)].width = g
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    oz = wb.create_sheet("Özet")
    if aciklama:
        oz.append([aciklama]); oz.append([])
    oz.append(["Parça", "Birim", "Adet", "UYGUN", "RED", "Ortalama", "Std. sapma", "Min", "Maks", "Uygunluk %"])
    for h in oz[oz.max_row]:
        h.font = Font(bold=True, color="FFFFFF"); h.fill = baslik_dolgu
    for s in ozet_hesapla(olcumler):
        oz.append([s["parca"], s["birim"], s["adet"], s["uygun"], s["red"],
                   round(s["ortalama"], 4), round(s["std"], 4), s["min"], s["max"],
                   round(100 * s["uygun"] / s["adet"], 1)])
    for i, g in enumerate([22, 8, 8, 9, 7, 11, 12, 9, 9, 12], start=1):
        oz.column_dimensions[get_column_letter(i)].width = g
    wb.save(yol)
    return len(olcumler)
