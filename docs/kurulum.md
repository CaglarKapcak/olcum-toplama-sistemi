# Kurulum ve deneme

## 1. Python bağımlılıkları
    python -m pip install -r requirements.txt

## 2. MQTT sunucusu (Mosquitto)
1. https://mosquitto.org/download/ adresinden Windows kurulumunu yapın.
2. `mosquitto.conf` dosyasına şunları ekleyin (yerel ağda anonim erişim; üretimde kullanıcı/parola önerilir):

       listener 1883
       allow_anonymous true

3. Mosquitto servisini başlatın (`net start mosquitto`) ve Windows Güvenlik Duvarı'nda 1883 portuna izin verin.

## 3. Uygulamayı çalıştırma
    python -m kumpas --ornek-veri          # ilk denemede örnek operatör/parça/cihaz yükler
    python -m kumpas                       # sonraki açılışlar

Dosya > MQTT sunucu ayarları'ndan sunucu adresini girin (varsayılan `localhost:1883`).
Veritabanı: `%USERPROFILE%\KumpasOlcum\olcumler.db` (`KUMPAS_VERI` ortam değişkeni ya da `--db` ile değişir).

## 4. Donanım olmadan deneme
    python simulator/simulator.py --cihaz-sayisi 3 --nominal 12.5 --sapma 0.04

Kopma ve tekrar gönderimi denemek için: `--kopma-orani 0.2 --tekrar-orani 0.2`

## 5. Testler
    python -m pip install -r requirements-dev.txt
    python -m pytest tests -q

## 6. Tek .exe üretme
    python -m pip install pyinstaller
    pyinstaller --noconsole --name KumpasOlcum --paths . kumpas/__main__.py

(Bu adım henüz denenmedi.)
