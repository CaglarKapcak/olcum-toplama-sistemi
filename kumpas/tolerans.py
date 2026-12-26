"""Parça toleransına göre ölçümü UYGUN / RED olarak değerlendirir."""
import math

UYGUN = "UYGUN"
RED = "RED"
TANIMSIZ = "TANIMSIZ"      # cihaza parça atanmamışsa

_EPS = 1e-9                # kayan nokta hatası payı (12.45 sınırında 12.4500000001 gibi değerler için)


def sinirlar(nominal: float, alt_tol: float, ust_tol: float) -> tuple[float, float]:
    """(alt sınır, üst sınır). Toleranslar pozitif girilir: nominal 12.5, alt 0.05, üst 0.05 → 12.45–12.55."""
    return nominal - abs(alt_tol), nominal + abs(ust_tol)


def degerlendir(deger: float, nominal: float, alt_tol: float, ust_tol: float) -> str:
    if not math.isfinite(deger):
        return RED
    alt, ust = sinirlar(nominal, alt_tol, ust_tol)
    return UYGUN if (alt - _EPS) <= deger <= (ust + _EPS) else RED
