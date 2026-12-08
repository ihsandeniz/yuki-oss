"""Web Push gönderimi olay döngüsünü kilitlememeli + ölü abonelik durum kodundan anlaşılmalı.

`pywebpush.webpush` senkron bir `requests.post` çağrısıdır ve varsayılan zaman sınırı
yoktur. `send_push_to_all` onu doğrudan olay döngüsünde çağırınca, push servisi yanıt
vermediği sürece bütün backend (sohbet, ses soketi, zamanlayıcı) duruyordu: 3 sn yanıt
vermeyen sahte servis olay döngüsünde ≈3 sn boşluk bırakıyordu.

İkinci kusur: kalıcı ölü abonelik (HTTP 404/410) hata METNİNDE "404"/"410" aranarak
bulunuyordu; uç adresinde ya da başka bir sayıda geçen rakam yanlış silmeye yol açar.
Gerçek ağ isteği yok — `pywebpush` modülü sahtesiyle değiştirilir.
"""
from __future__ import annotations

import asyncio
import sys
import time
import types

import aiosqlite
import pytest

from app.api import push


class _Yanit:
    def __init__(self, kod: int):
        self.status_code = kod


class _SahteHata(Exception):
    def __init__(self, mesaj: str, kod: int | None = None):
        super().__init__(mesaj)
        self.response = _Yanit(kod) if kod is not None else None


@pytest.fixture
async def ortam(tmp_path, monkeypatch):
    monkeypatch.setattr(push, "_DB_PATH", tmp_path / "push.db")
    monkeypatch.setattr(push, "_get_or_create_vapid_keys", lambda: ("/yok/priv.pem", "pub"))
    await push.init_push_db()
    cagrilar: list[dict] = []
    sahte = types.ModuleType("pywebpush")
    sahte.WebPushException = _SahteHata
    sahte.davranis = lambda **kw: None

    def webpush(**kw):
        cagrilar.append(kw)
        return sahte.davranis(**kw)

    sahte.webpush = webpush
    monkeypatch.setitem(sys.modules, "pywebpush", sahte)
    return sahte, cagrilar


async def _abone_ekle(*uclar: str) -> None:
    async with aiosqlite.connect(push._DB_PATH) as db:
        for uc in uclar:
            await db.execute(
                "INSERT INTO push_subscriptions (endpoint, p256dh, auth, created_at) VALUES (?,?,?,?)",
                (uc, "a", "b", "2026-01-01"))
        await db.commit()


async def _abone_uclari() -> list[str]:
    async with aiosqlite.connect(push._DB_PATH) as db:
        cur = await db.execute("SELECT endpoint FROM push_subscriptions ORDER BY endpoint")
        return [r[0] for r in await cur.fetchall()]


async def test_yanit_vermeyen_servis_olay_dongusunu_kilitlemez(ortam):
    sahte, _ = ortam
    sahte.davranis = lambda **kw: time.sleep(1.5)   # yanıt vermeyen push servisi
    await _abone_ekle("https://ornek.invalid/a")

    tikler: list[float] = []

    async def tikci():
        for _ in range(25):
            await asyncio.sleep(0.05)
            tikler.append(time.monotonic())

    t = asyncio.create_task(tikci())
    await asyncio.sleep(0.12)
    await push.send_push_to_all("b", "g")
    await t
    en_uzun = max(b - a for a, b in zip(tikler, tikler[1:]))
    assert en_uzun < 0.6, f"olay döngüsü {en_uzun:.2f} sn durdu (push senkron çağrılıyor)"


async def test_webpush_zaman_siniriyla_cagrilir(ortam):
    _, cagrilar = ortam
    await _abone_ekle("https://ornek.invalid/a")
    assert await push.send_push_to_all("b", "g") == 1
    assert cagrilar and isinstance(cagrilar[0].get("timeout"), (int, float))
    assert 0 < cagrilar[0]["timeout"] <= 30


async def test_olu_abonelik_durum_kodundan_silinir(ortam):
    sahte, _ = ortam

    def davranis(subscription_info, **kw):
        uc = subscription_info["endpoint"]
        if uc.endswith("/olu"):
            raise _SahteHata("Push failed: 410 Gone", kod=410)
        if uc.endswith("/bulunamadi"):
            raise _SahteHata("Push failed: Not Found", kod=404)
        # Geçici hata: mesajda "404" geçiyor ama yanıt 503 — abonelik SİLİNMEMELİ.
        raise _SahteHata("Push failed: 503 retry after 404 ms", kod=503)

    sahte.davranis = davranis
    await _abone_ekle("https://ornek.invalid/olu", "https://ornek.invalid/bulunamadi",
                      "https://ornek.invalid/gecici")
    assert await push.send_push_to_all("b", "g") == 0
    assert await _abone_uclari() == ["https://ornek.invalid/gecici"]


async def test_uc_adresinde_410_gecmesi_silme_sebebi_degil(ortam):
    sahte, _ = ortam

    def davranis(**kw):
        raise _SahteHata("baglanti koptu: https://push.ornek.invalid/abc410def")  # yanıt yok

    sahte.davranis = davranis
    await _abone_ekle("https://push.ornek.invalid/abc410def")
    await push.send_push_to_all("b", "g")
    assert await _abone_uclari() == ["https://push.ornek.invalid/abc410def"]
