"""PostgreSQL oturumunun "bugün"ü kullanıcının günü olmalı.

Postgres kurulumunda havuz oturum saat dilimini ayarlamıyordu; sunucu UTC'deyse
`CURRENT_DATE`, `DEFAULT CURRENT_DATE` ve `timestamptz::date` UTC gününü veriyordu.
UTC+3'te gece 00-03 arası "bugünün görevleri" dünün listesini döndürüyor, o saatte
girilen kayıt düne yazılıyordu. Kural: havuz her bağlantıya `timezone=SCHEDULER_TIMEZONE`
verir (başlangıç paketiyle gittiği için havuzun `RESET ALL`'ından sağ çıkar).

İki kat:
  A · Birim (her yerde): havuz `server_settings.timezone` ile kuruluyor.
  B · Gerçek Postgres (`YUKI_PG_E2E=1` + docker): geçici kapta (rastgele port, tmpfs, kap
      `--rm`) gece sınırı GERÇEK `CURRENT_DATE` ile üretilir. `now()` sabitlenemediği için
      `SCHEDULER_TIMEZONE` şu an UTC'den FARKLI takvim gününde olan bir bölgeye alınır
      (UTC+14 ya da UTC-12): günün her saatinde "yerel gün ≠ UTC günü" olur.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import socket
import subprocess
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

import app.config as cfg
import app.db.connection as C

_GERCEK_GET_POOL = C.get_pool


@pytest.fixture
def temiz_havuz(monkeypatch):
    # conftest her testte get_pool'u None'a yamalıyor; burada gerçeği sınanır.
    monkeypatch.setattr(C, "get_pool", _GERCEK_GET_POOL)
    monkeypatch.setattr(C, "_pool", None)
    monkeypatch.setattr(C, "_pool_fail_at", None)
    yield
    monkeypatch.setattr(C, "_pool", None)


# ── A · birim ───────────────────────────────────────────────────────────────

async def test_havuz_oturum_saat_dilimini_verir(temiz_havuz, monkeypatch):
    cagri = {}

    async def sahte_create_pool(dsn, **kw):
        cagri.update(kw)
        return object()

    monkeypatch.setattr(C, "DATABASE_URL", "postgresql://u:p@127.0.0.1:1/x")
    monkeypatch.setattr(cfg, "SCHEDULER_TIMEZONE", "Europe/Istanbul")
    monkeypatch.setattr(C.asyncpg, "create_pool", sahte_create_pool)
    assert await C.get_pool() is not None
    assert cagri.get("server_settings", {}).get("timezone") == "Europe/Istanbul"


# ── B · gerçek Postgres ─────────────────────────────────────────────────────

def _gece_bolgesi() -> str:
    """Şu an UTC günüyle farklı takvim gününde olan bölge."""
    return "Etc/GMT-14" if datetime.now(timezone.utc).hour >= 10 else "Etc/GMT+12"


def _bos_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def gecici_pg():
    if os.environ.get("YUKI_PG_E2E") != "1" or not shutil.which("docker"):
        pytest.skip("gerçek Postgres sınaması kapalı (YUKI_PG_E2E=1 + docker gerekir)")
    imaj = os.environ.get("YUKI_PG_IMAJ", "postgres:17-alpine")
    port = _bos_port()
    ad = f"yuki-test-pg-{port}"
    r = subprocess.run(["docker", "run", "-d", "--rm", "--name", ad, "-p", f"127.0.0.1:{port}:5432",
                        "-e", "POSTGRES_USER=t", "-e", "POSTGRES_PASSWORD=t", "-e", "POSTGRES_DB=t",
                        "-e", "TZ=UTC", "--tmpfs", "/var/lib/postgresql/data", imaj],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        pytest.skip(f"docker run: {r.stderr[-200:]}")
    try:
        for _ in range(60):
            if subprocess.run(["docker", "exec", ad, "pg_isready", "-U", "t", "-h", "127.0.0.1"],
                              capture_output=True).returncode == 0:
                break
            time.sleep(0.5)
        time.sleep(1.0)
        yield f"postgresql://t:t@127.0.0.1:{port}/t"
    finally:
        subprocess.run(["docker", "rm", "-f", ad], capture_output=True, timeout=60)


async def test_gercek_pg_current_date_yerel_gun(gecici_pg, temiz_havuz, monkeypatch):
    bolge = _gece_bolgesi()
    yerel = datetime.now(ZoneInfo(bolge)).date()
    utc = datetime.now(timezone.utc).date()
    assert yerel != utc  # sınamanın kendisi anlamlı mı
    monkeypatch.setattr(C, "DATABASE_URL", gecici_pg)
    monkeypatch.setattr(cfg, "SCHEDULER_TIMEZONE", bolge)
    havuz = await C.get_pool()
    assert havuz is not None
    try:
        # Havuz bağlantıyı geri alırken RESET ALL koşar; ikinci edinimde de yerel gün kalmalı.
        for _ in range(2):
            async with havuz.acquire() as conn:
                assert await conn.fetchval("SELECT CURRENT_DATE") == yerel
                await conn.execute("CREATE TEMP TABLE IF NOT EXISTS k (g DATE NOT NULL DEFAULT CURRENT_DATE)")
                await conn.execute("INSERT INTO k DEFAULT VALUES")
                assert await conn.fetchval("SELECT g FROM k LIMIT 1") == yerel
                assert await conn.fetchval("SELECT now()::date") == yerel
    finally:
        await havuz.close()
