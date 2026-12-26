"""Sahte kumpas simülatörü.

Gerçek ESP32 donanımı olmadan masaüstü uygulamasını denemek için MQTT'ye rastgele ölçüm gönderir.
Cihaz yazılımının davranışını taklit eder:
  - her ölçüme artan sıra numarası verir,
  - ölçümü kuyruğa koyar; uygulamadan ONAY gelene kadar silmez, gelmezse yeniden gönderir,
  - zaman zaman (--tekrar-orani) aynı mesajı iki kez gönderir (QoS 1 tekrarı),
  - zaman zaman (--kopma-orani) bağlantıyı koparır; bu sırada ölçümler kuyrukta birikir,
    bağlantı gelince sırayla gönderilir,
  - çevrimiçi/çevrimdışı durumunu, pil ve Wi-Fi sinyalini yayınlar (LWT dahil).

Kullanım:
    python simulator/simulator.py --cihaz-sayisi 3
    python simulator/simulator.py --sunucu 192.168.1.50 --nominal 12.5 --sapma 0.04
"""
import argparse
import json
import random
import sys
import time
from collections import deque

import paho.mqtt.client as mqtt

ONAY_BEKLEME = 3.0          # sn: onay gelmezse aynı ölçümü yeniden gönder
KUYRUK_KAPASITE = 100


class SahteKumpas:
    def __init__(self, cihaz_id: str, a):
        self.id = cihaz_id
        self.a = a
        self.sira = 0
        self.kuyruk = deque(maxlen=KUYRUK_KAPASITE)
        self.son_gonderim = 0.0
        self.bagli = False
        self.sonraki_olcum = time.time() + random.uniform(0.2, a.aralik)
        self.yeniden_baglan = 0.0           # kopma sonrası bağlanma zamanı (0 = kopma yok)
        self.sonraki_durum = 0.0
        self.pil = random.randint(60, 100)
        self.gonderilen = 0

        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{cihaz_id}")
        if a.kullanici:
            self.c.username_pw_set(a.kullanici, a.parola)
        self.c.will_set(self._konu("durum"), json.dumps({"cevrimici": False}), qos=1, retain=True)
        self.c.on_connect = self._baglandi
        self.c.on_disconnect = lambda *x: setattr(self, "bagli", False)
        self.c.on_message = self._onay
        self.c.reconnect_delay_set(1, 5)

    def _konu(self, tur):
        return f"kumpas/{self.id}/{tur}"

    def baslat(self):
        self.c.connect_async(self.a.sunucu, self.a.port, keepalive=20)
        self.c.loop_start()

    def durdur(self):
        self._durum_yayinla(False)
        time.sleep(0.2)
        self.c.loop_stop()
        self.c.disconnect()

    # ----------------------------------------------------------------- paho
    def _baglandi(self, c, kv, bayrak, neden, ozellik):
        self.bagli = True
        c.subscribe(self._konu("onay"), qos=1)
        self._durum_yayinla(True)

    def _onay(self, c, kv, mesaj):
        try:
            yuk = json.loads(mesaj.payload)
        except ValueError:
            return
        if self.kuyruk and yuk.get("sira") == self.kuyruk[0]["sira"]:
            self.kuyruk.popleft()
            self.son_gonderim = 0.0         # sıradakini hemen gönderebilir

    def _durum_yayinla(self, cevrimici: bool):
        yuk = {"cevrimici": cevrimici, "pil": self.pil, "rssi": random.randint(-80, -45)}
        self.c.publish(self._konu("durum"), json.dumps(yuk), qos=1, retain=True)

    # ------------------------------------------------------------- davranış
    def olcum_al(self):
        self.sira += 1
        self.kuyruk.append({
            "cihaz_id": self.id,
            "deger": round(random.gauss(self.a.nominal, self.a.sapma), 2),
            "birim": "mm",
            "zaman": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "sira": self.sira,
        })

    def adim(self, simdi: float):
        # planlı kopma bitti mi?
        if self.yeniden_baglan and simdi >= self.yeniden_baglan:
            self.yeniden_baglan = 0.0
            print(f"[{self.id}] bağlantı geri geldi, kuyrukta {len(self.kuyruk)} ölçüm var")
            self.c.reconnect()
            self.c.loop_start()          # kasıtlı disconnect() ağ iş parçacığını sonlandırır; yeniden başlat

        if simdi >= self.sonraki_olcum:
            self.olcum_al()
            self.sonraki_olcum = simdi + random.uniform(self.a.aralik * 0.5, self.a.aralik * 1.5)
            if self.bagli and random.random() < self.a.kopma_orani:
                print(f"[{self.id}] bağlantı koptu (kuyruk birikecek)")
                self._durum_yayinla(False)
                self.bagli = False       # cihaz kopmayı bilir; kopukken yayın yapmaz
                self.c.disconnect()
                self.c.loop_stop()
                self.yeniden_baglan = simdi + random.uniform(6, 12)

        if self.bagli and self.kuyruk and simdi - self.son_gonderim > ONAY_BEKLEME:
            m = self.kuyruk[0]
            self.c.publish(self._konu("olcum"), json.dumps(m), qos=1)
            self.son_gonderim = simdi
            self.gonderilen += 1
            if random.random() < self.a.tekrar_orani:       # QoS 1 tekrarını taklit et
                self.c.publish(self._konu("olcum"), json.dumps(m), qos=1)
            print(f"[{self.id}] ölçüm gönderildi: sıra={m['sira']} değer={m['deger']}")

        if self.bagli and simdi >= self.sonraki_durum:
            self.pil = max(0, self.pil - (1 if random.random() < 0.1 else 0))
            self._durum_yayinla(True)
            self.sonraki_durum = simdi + 20


def main():
    # Windows konsolunda (cp1254) Türkçe ve özel karakterler hata vermesin
    for akis in (sys.stdout, sys.stderr):
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Sahte kumpas simülatörü")
    p.add_argument("--sunucu", default="localhost")
    p.add_argument("--port", type=int, default=1883)
    p.add_argument("--kullanici", default="")
    p.add_argument("--parola", default="")
    p.add_argument("--cihaz-sayisi", type=int, default=3)
    p.add_argument("--nominal", type=float, default=12.5, help="ölçülen parçanın nominal ölçüsü (mm)")
    p.add_argument("--sapma", type=float, default=0.04, help="ölçüm standart sapması (mm)")
    p.add_argument("--aralik", type=float, default=2.0, help="ortalama ölçüm aralığı (sn)")
    p.add_argument("--tekrar-orani", type=float, default=0.10, help="aynı mesajı iki kez gönderme olasılığı")
    p.add_argument("--kopma-orani", type=float, default=0.05, help="her ölçümden sonra bağlantı kopma olasılığı")
    p.add_argument("--sure", type=float, default=0, help="saniye; 0 = Ctrl+C'ye kadar")
    a = p.parse_args()

    cihazlar = [SahteKumpas(f"istasyon-{i:02d}", a) for i in range(1, a.cihaz_sayisi + 1)]
    for c in cihazlar:
        c.baslat()
    print(f"{len(cihazlar)} sahte cihaz başladı: {a.sunucu}:{a.port}  (durdurmak için Ctrl+C)")
    bitis = time.time() + a.sure if a.sure else None
    try:
        while bitis is None or time.time() < bitis:
            simdi = time.time()
            for c in cihazlar:
                c.adim(simdi)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass
    finally:
        for c in cihazlar:
            c.durdur()
        print("simülatör durdu")


if __name__ == "__main__":
    main()
