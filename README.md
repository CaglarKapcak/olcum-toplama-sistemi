<p align="center"><img src="assets/logo.png" width="120" alt="Kumpas Hub"></p>

# Kumpas Hub — Ölçüm Toplama Sistemi

Atölyedeki dijital kumpaslardan Wi-Fi/MQTT ile ölçüm toplayan, parça toleransına göre **UYGUN / RED** işaretleyen,
SQLite'a kaydeden ve Excel/CSV raporlayan Windows masaüstü uygulaması (Python + PySide6).

    Kumpas → ESP32 (Wi-Fi) → MQTT (Mosquitto) → Masaüstü uygulama + SQLite

## Özellikler
- Tüm cihazlar tek ekranda: son ölçüm, sonuç, çevrimiçi durumu, pil, Wi-Fi sinyali
- Aynı sıra numaralı ölçüm iki kez kaydedilmez (UNIQUE + onay mesajı ile cihaz kuyruğu temizlenir)
- Parça tanımı: nominal + alt/üst tolerans; her ölçüm kayıt anındaki operatör/parça/tolerans ile saklanır
- İstasyon bazında operatör ve parça seçimi, cihaz ekleme/adlandırma
- Geçmiş: tarih, istasyon, cihaz, parça, operatör, sonuç süzgeçleri; Excel ve CSV dışa aktarma
- Donanımsız deneme için sahte kumpas simülatörü (kopma ve tekrar gönderim simülasyonu dahil)

## MQTT mesajları
| Konu | Yön | İçerik |
|---|---|---|
| `kumpas/<cihaz_id>/olcum` | cihaz → uygulama | `{"cihaz_id":"istasyon-03","deger":12.45,"birim":"mm","zaman":"...","sira":152}` |
| `kumpas/<cihaz_id>/durum` | cihaz → uygulama | çevrimiçi/çevrimdışı (LWT), pil, Wi-Fi sinyali |
| `kumpas/<cihaz_id>/onay` | uygulama → cihaz | `kaydedildi` / `tekrar` / `gecersiz` |

## Hızlı başlangıç
Ayrıntılar: [docs/kurulum.md](docs/kurulum.md)

    python -m pip install -r requirements.txt
    python -m kumpas --ornek-veri
    python simulator/simulator.py --cihaz-sayisi 3

## Durum
Çekirdek, simülatör ve arayüz otomatik testlerden geçti (MQTT gidiş-dönüş dahil). Gerçek ESP32/kumpas donanımıyla
henüz denenmedi; firmware bu depoda yoktur.
