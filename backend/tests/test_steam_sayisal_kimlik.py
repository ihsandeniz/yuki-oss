"""Oyun araçları (launch_game / update_game / close_game) sayısal Steam kimliğinde çökmemeli.

Model bazen oyun adı yerine Steam AppID'sini SAYI olarak gönderiyor (`{"game_name": 570}`).
`launch_game` `game_name.lower()` çağırdığı için `AttributeError` fırlıyor, araç sonucu
anlaşılmaz bir hataya dönüyordu. Doğru davranış: sayı (ya da yalnız rakam olan metin)
kayıttaki bir AppID ise o oyun; değilse açık bir hata. Kayıt dışı bir sayı fuzzy eşleşmeye
girmez ("2" → "Dota 2" gibi yanlış oyun açılmaz). Gerçek Steam/hyprctl çağrısı yok.
"""
from __future__ import annotations

import subprocess

import pytest

from app.services.tools import media


@pytest.fixture
def kayit(monkeypatch):
    kayit = {"Dota 2": "570", "Hollow Knight": "367520"}
    monkeypatch.setattr(media, "GAME_REGISTRY", kayit)
    cagrilar: list[list[str]] = []

    class _Popen:
        def __init__(self, argv, **kw):
            cagrilar.append(argv)

    monkeypatch.setattr(media.subprocess, "Popen", _Popen)
    monkeypatch.setattr(media, "_build_wayland_env", lambda: {})
    return cagrilar


@pytest.mark.parametrize("girdi", [570, "570", " 570 "])
def test_launch_sayisal_appid_kayittaki_oyunu_acar(kayit, girdi):
    sonuc = media.launch_game(girdi)
    assert "Dota 2" in sonuc and "570" in sonuc
    assert kayit == [["steam", "steam://rungameid/570"]]


def test_update_sayisal_appid(kayit):
    sonuc = media.update_game(367520)
    assert "Hollow Knight" in sonuc
    assert kayit == [["steam", "steam://install/367520"]]


@pytest.mark.parametrize("girdi", [2, "2", 999999])
def test_kayit_disi_sayi_oyun_acmaz(kayit, girdi):
    sonuc = media.launch_game(girdi)
    assert sonuc.startswith("Hata:")
    assert kayit == []


@pytest.mark.parametrize("girdi", [None, "", True, 3.5, ["dota"], {"ad": "dota"}])
def test_gecersiz_tip_anlasilir_hata(kayit, girdi):
    for arac in (media.launch_game, media.update_game, media.close_game):
        sonuc = arac(girdi)
        assert isinstance(sonuc, str) and sonuc.startswith("Hata:"), (arac.__name__, girdi, sonuc)
    assert kayit == []


def test_close_sayisal_appid_cokmez(kayit, monkeypatch):
    def _run(argv, **kw):
        return subprocess.CompletedProcess(argv, 0, stdout="[]", stderr="")
    monkeypatch.setattr(media.subprocess, "run", _run)
    sonuc = media.close_game(570)
    assert isinstance(sonuc, str) and not sonuc.startswith("Hata: Geçerli")


def test_ad_ile_eslesme_degismedi(kayit):
    assert "Dota 2" in media.launch_game("dota")
    assert kayit == [["steam", "steam://rungameid/570"]]
