"""Uçtan uca test: gerçek bir MQTT broker'ı (amqtt, yalnızca geliştirme için) + MqttKoprusu + paho istemcisi.

Mosquitto kurulu olmasa da çalışır:  pip install amqtt
amqtt kurulu değilse test atlanır.
"""
import asyncio
import json
import os
import socket
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
amqtt_broker = pytest.importorskip("amqtt.broker")

import paho.mqtt.client as mqtt

from kumpas.db import Veritabani
from kumpas.isleyici import Isleyici
from kumpas.mqtt_koprusu import MqttKoprusu


def bos_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def broker():
    port = bos_port()
    cfg = {"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}},
           "sys_interval": 0,
           "auth": {"allow-anonymous": True, "plugins": ["auth_anonymous"]},
           "topic-check": {"enabled": False}}
    dongu = asyncio.new_event_loop()
    b = amqtt_broker.Broker(cfg, loop=dongu) if "loop" in amqtt_broker.Broker.__init__.__code__.co_varnames \
        else amqtt_broker.Broker(cfg)
    hazir = threading.Event()

    def kos():
        asyncio.set_event_loop(dongu)
        dongu.run_until_complete(b.start())
        hazir.set()
        dongu.run_forever()

    t = threading.Thread(target=kos, daemon=True)
    t.start()
    assert hazir.wait(15), "broker başlamadı"
    yield port
    dongu.call_soon_threadsafe(dongu.stop)


def bekle(kosul, sure=8.0):
    bitis = time.time() + sure
    while time.time() < bitis:
        if kosul():
            return True
        time.sleep(0.05)
    return False


def test_olcum_kaydedilir_onay_gelir_tekrar_elenir(broker):
    db = Veritabani(":memory:")
    olaylar = []
    kopru = MqttKoprusu(Isleyici(db), "127.0.0.1", broker, geri_cagri=lambda o, v: olaylar.append(o))
    kopru.baslat()
    assert bekle(lambda: kopru.bagli), "uygulama broker'a bağlanamadı"

    onaylar = []
    cihaz = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test-cihaz")
    cihaz.on_message = lambda c, u, m: onaylar.append(json.loads(m.payload))
    cihaz.connect("127.0.0.1", broker)
    cihaz.subscribe("kumpas/istasyon-03/onay", qos=1)
    cihaz.loop_start()
    time.sleep(0.5)

    yuk = json.dumps({"cihaz_id": "istasyon-03", "deger": 12.45, "birim": "mm", "sira": 152})
    cihaz.publish("kumpas/istasyon-03/olcum", yuk, qos=1)
    cihaz.publish("kumpas/istasyon-03/olcum", yuk, qos=1)                 # aynı mesaj tekrar
    cihaz.publish("kumpas/istasyon-03/durum", json.dumps({"cevrimici": True, "pil": 90, "rssi": -55}), qos=1)

    assert bekle(lambda: len(onaylar) >= 2), f"onay gelmedi: {onaylar}"
    assert [o["durum"] for o in onaylar[:2]] == ["kaydedildi", "tekrar"]    # ikisi de onaylandı
    assert all(o["sira"] == 152 for o in onaylar)
    assert db.olcum_sayisi() == 1                                            # ama tek kayıt
    assert bekle(lambda: (db.cihaz_getir("istasyon-03") or {"pil": None})["pil"] == 90)
    assert "olcum" in olaylar and "baglanti" in olaylar

    cihaz.loop_stop(); cihaz.disconnect(); kopru.durdur()
