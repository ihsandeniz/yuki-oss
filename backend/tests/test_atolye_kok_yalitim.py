"""Test takımı geliştiricinin gerçek atölye köküne yazamaz — kabukta `YUKI_ATOLYE_KOK` tanımlı olsa bile.

Atölye kökü `YUKI_ATOLYE_KOK`'tan, yoksa `DATA_DIR/atolye`'den gelir (`gorev._varsayilan_kok`).
`conftest.py` `DATA_DIR`'i her testte geçiciye çeviriyor ama ortam değişkenine dokunmuyordu:
geliştirici kabuğunda `YUKI_ATOLYE_KOK` tanımlıysa (atölyeyi gerçek bir klasörde kullanıyorsa),
görev servisini kökü vermeden kuran her test GERÇEK klasöre görev/kuyruk dosyası yazardı.

Ölçüm alt süreçte: pytest, kabukta `YUKI_ATOLYE_KOK=<nöbet klasörü>` varmış gibi başlatılır,
içteki test görev servisini kökü vermeden kurar; nöbet klasörü boş kalmalı.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
ICERDE = os.environ.get("YUKI_TEST_ATOLYE_NOBET")


@pytest.mark.skipif(not ICERDE, reason="yalnız alt süreçte koşar (aşağıdaki test başlatır)")
def test__icerde_varsayilan_kok_nobet_klasoru_degil():
    from app.services import gorev
    nobet = os.path.realpath(ICERDE)
    kok = os.path.realpath(gorev._varsayilan_kok())
    assert not (kok == nobet or kok.startswith(nobet + os.sep)), f"test kökü gerçek klasör: {kok}"
    servis = gorev.GorevServisi(bildir=lambda *a, **k: None)
    (servis.kok / ".yalitim-denemesi").parent.mkdir(parents=True, exist_ok=True)
    (servis.kok / ".yalitim-denemesi").write_text("x")


def test_kabuktaki_atolye_koku_test_surecine_sizmaz(tmp_path):
    nobet = tmp_path / "gercek-atolye"
    nobet.mkdir()
    env = {**os.environ, "YUKI_ATOLYE_KOK": str(nobet), "YUKI_TEST_ATOLYE_NOBET": str(nobet)}
    r = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-W", "ignore",
         f"tests/{Path(__file__).name}::test__icerde_varsayilan_kok_nobet_klasoru_degil"],
        cwd=BACKEND, env=env, capture_output=True, text=True, timeout=180,
    )
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-800:]
    assert "1 passed" in r.stdout, r.stdout[-800:]
    assert list(nobet.rglob("*")) == [], f"gerçek köke yazıldı: {list(nobet.rglob('*'))[:5]}"
