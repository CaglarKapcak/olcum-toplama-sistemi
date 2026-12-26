"""paho-mqtt ile broker'a bağlanır, mesajları Isleyici'ye iletir ve onay gönderir.

Arayüzden bağımsızdır: olaylar `geri_cagri(olay, veri)` ile bildirilir
(olay: "baglanti" | "olcum" | "durum" | "hata"). Geri çağrı MQTT iş parçacığında çalışır;
Qt'de bunu bir Signal.emit() ile arayüz iş parçacığına aktar.
"""
import json
from typing import Callable, Optional

import paho.mqtt.client as mqtt

from .isleyici import Isleyici, ONEK


class MqttKoprusu:
    def __init__(self, isleyici: Isleyici, sunucu="localhost", port=1883, kullanici="", parola="",
                 geri_cagri: Optional[Callable[[str, object], None]] = None, istemci_id="kumpas-uygulama"):
        self.isleyici = isleyici
        self.sunucu, self.port = sunucu, int(port)
        self.geri_cagri = geri_cagri or (lambda olay, veri: None)
        self.bagli = False
        self._c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=istemci_id)
        if kullanici:
            self._c.username_pw_set(kullanici, parola)
        self._c.reconnect_delay_set(min_delay=1, max_delay=15)    # kopunca kendiliğinden yeniden bağlanır
        self._c.on_connect = self._baglandi
        self._c.on_disconnect = self._koptu
        self._c.on_message = self._mesaj

    # ------------------------------------------------------------ yaşam döngüsü
    def baslat(self):
        try:
            self._c.connect_async(self.sunucu, self.port, keepalive=30)
            self._c.loop_start()
        except Exception as e:                                     # noqa: BLE001
            self.geri_cagri("hata", f"MQTT başlatılamadı: {e}")

    def durdur(self):
        try:
            self._c.loop_stop()
            self._c.disconnect()
        except Exception:                                          # noqa: BLE001
            pass
        self.bagli = False

    def onay_gonder(self, cihaz_id: str, yuk: dict):
        self._c.publish(f"{ONEK}/{cihaz_id}/onay", json.dumps(yuk, ensure_ascii=False), qos=1)

    # ---------------------------------------------------------------- paho olayları
    def _baglandi(self, istemci, kullanici_verisi, bayraklar, neden, ozellikler):
        if getattr(neden, "is_failure", False):
            self.geri_cagri("hata", f"Broker bağlantıyı reddetti: {neden}")
            return
        self.bagli = True
        istemci.subscribe([(f"{ONEK}/+/olcum", 1), (f"{ONEK}/+/durum", 1)])
        self.geri_cagri("baglanti", True)

    def _koptu(self, istemci, kullanici_verisi, bayraklar, neden, ozellikler):
        self.bagli = False
        self.geri_cagri("baglanti", False)

    def _mesaj(self, istemci, kullanici_verisi, mesaj):
        try:
            islem = self.isleyici.isle(mesaj.topic, mesaj.payload)
        except Exception as e:                                     # noqa: BLE001  (bir mesaj uygulamayı durdurmamalı)
            self.geri_cagri("hata", f"{mesaj.topic}: işlenemedi: {e}")
            return
        if islem.hata:
            self.geri_cagri("hata", f"{mesaj.topic}: {islem.hata}")
        onay = islem.onay_yuku()
        if onay is not None:
            self.onay_gonder(islem.cihaz_id, onay)
        if islem.tur in ("olcum", "durum"):
            self.geri_cagri(islem.tur, islem)
