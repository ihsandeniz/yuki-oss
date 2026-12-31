"""Parola değişince eski parolayla açılmış öbür oturumlar düşer; değiştirenin oturumu kalır.

Parola sızdıysa değiştirmek, eski parolayla açılmış oturumu (ör. ağdaki başka cihaz) da kapatmalı.
İlk kurulum (kilit henüz yokken) hiçbir oturumu kapatmaz.
"""
from __future__ import annotations

import pytest

from app.services import app_lock, login_guard


@pytest.fixture
def gecici_kilit(tmp_path, monkeypatch):
    from app.limiter import limiter
    monkeypatch.setattr(app_lock, "KILIT_DOSYASI", tmp_path / "app_lock.json")
    monkeypatch.setattr(app_lock, "DATA_DIR", tmp_path)
    app_lock.tum_oturumlari_kapat()
    login_guard._sifirla()
    limiter.reset()
    yield
    app_lock.tum_oturumlari_kapat()
    login_guard._sifirla()
    limiter.reset()


@pytest.mark.anyio
async def test_parola_degisince_diger_oturumlar_duser(client, gecici_kilit):
    app_lock.parola_kur("eski-parola")
    benim = (await client.post("/api/lock/unlock", json={"parola": "eski-parola"})).json()["token"]
    diger = (await client.post("/api/lock/unlock", json={"parola": "eski-parola"})).json()["token"]

    r = await client.post("/api/lock/set", headers={"Authorization": f"Bearer {benim}"},
                          json={"mevcut": "eski-parola", "yeni": "yeni-parola"})
    assert r.status_code == 200, r.text
    assert app_lock.oturum_gecerli(diger) is False, "eski parolayla açılmış oturum düşmeli"
    assert app_lock.oturum_gecerli(benim) is True, "parolayı değiştiren kendi ekranından atılmamalı"
