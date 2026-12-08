"""Elle eklenen anı (POST /api/memory) kapsamını kategorisinden almalı.

`add_memory` servise `scope` geçirmiyordu; servisin varsayılanı `conversation`.
Sonuç: "Kahveyi şekersiz içerim" gibi elle eklenen kalıcı bir bilgi "bu konuşmaya ait"
sayılıyor, hibrit aramada en düşük ağırlığı (conversation 0.4) alıp az çıkıyordu.
Kural: açık `scope` > kategoriden türetilen; `task` için ayrı kapsam yok → `fact`.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.api import memory as memory_api


class _SahteServis:
    def __init__(self):
        self.cagrilar: list[dict] = []

    async def add(self, **kw):
        self.cagrilar.append(kw)
        return 7


@pytest.fixture
def servis(mocker):
    s = _SahteServis()
    for kapi in ("_check_enabled", "_require_semantic", "_require_motor"):
        mocker.patch.object(memory_api, kapi, lambda: None)
    mocker.patch.object(memory_api, "get_memory_service", return_value=s)
    return s


async def _ekle(**alanlar):
    req = memory_api.AddMemoryRequest(content="Kahveyi şekersiz içerim", **alanlar)
    return await memory_api.add_memory.__wrapped__(None, req)


@pytest.mark.parametrize("kategori,kapsam", [
    ("fact", "fact"),
    ("preference", "preference"),
    ("task", "fact"),
    ("conversation", "conversation"),
])
async def test_kapsam_kategoriden_turetilir(servis, kategori, kapsam):
    assert (await _ekle(category=kategori))["id"] == 7
    assert servis.cagrilar[-1].get("scope") == kapsam


async def test_varsayilan_kategori_kalici_bilgi(servis):
    await _ekle()
    assert servis.cagrilar[-1].get("scope") == "fact"


async def test_acik_kapsam_kategoriden_once_gelir(servis):
    await _ekle(category="fact", scope="skill")
    assert servis.cagrilar[-1].get("scope") == "skill"


def test_gecersiz_kapsam_reddedilir():
    with pytest.raises(ValidationError):
        memory_api.AddMemoryRequest(content="x", scope="herkes")
