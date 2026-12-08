"""Çok araçlı adımda mesaj sırası: araç (`tool`) cevapları assistant'ı ARALIKSIZ izlemeli.

Ekran görüntüsü döndüren bir araç, aynı adımdaki başka bir araçla birlikte
çağrıldığında runner resim (`user`) mesajını o aracın `tool` cevabının hemen
ardına ekliyordu: `assistant(tool_calls: A,B) · tool A · user(resim) · tool B`.
OpenAI uyumlu uçların bir kısmı (ör. Anthropic'in uyumlu ucu) bu sırayı 400 ile
reddeder: "An assistant message with 'tool_calls' must be followed by tool messages
responding to each 'tool_call_id'". Doğru sıra: önce bütün `tool` cevapları, sonra resim.
"""
from unittest.mock import AsyncMock, patch

import pytest

from app.services import runner as r
from tests.atolye_yardimci import _arac_akisi, _icerik_akisi, _sahte_client, _sahte_router


def _arac_cevaplari_araliksiz(mesajlar: list[dict]) -> list[str]:
    """Her tool_calls'lu assistant için cevapsız kalan id'leri döndürür (boş = kurala uygun)."""
    eksik: list[str] = []
    for i, m in enumerate(mesajlar):
        if m.get("role") == "assistant" and m.get("tool_calls"):
            beklenen = [tc["id"] for tc in m["tool_calls"]]
            gelen = []
            for s in mesajlar[i + 1:]:
                if s.get("role") != "tool":
                    break
                gelen.append(s["tool_call_id"])
            eksik += [x for x in beklenen if x not in gelen]
    return eksik


async def _arac(ad, args):
    return "SCREENSHOT_DATA:QUJD" if ad == "take_screenshot" else "ok"


@pytest.mark.asyncio
async def test_resim_mesaji_tum_arac_cevaplarindan_sonra_gelir():
    client = _sahte_client([
        _arac_akisi([("c1", "take_screenshot", {}), ("c2", "list_tabs", {})]),
        _icerik_akisi("bitti"),
    ])
    run = r.LLMRunner(client, "m", [{"type": "function", "function": {"name": "x"}}])
    with patch("app.services.llm_router.get_router", return_value=_sahte_router(client)), \
         patch("app.services.runner.call_tool", new=AsyncMock(side_effect=_arac)), \
         patch("app.services.runner._inject_screen_context", side_effect=lambda m: m):
        metin = "".join([c async for c in run.run([{"role": "user", "content": "ekrana bak"}])])
    assert metin.strip() == "bitti"

    ikinci = client.chat.completions.create.await_args_list[1].kwargs["messages"]
    assert _arac_cevaplari_araliksiz(ikinci) == []
    # Resim yine gönderiliyor, yalnız yeri değişti: son araç cevabının ardından.
    roller = [m["role"] for m in ikinci]
    son_arac = max(i for i, x in enumerate(roller) if x == "tool")
    resimler = [i for i, m in enumerate(ikinci)
                if m["role"] == "user" and isinstance(m.get("content"), list)]
    assert len(resimler) == 1 and resimler[0] > son_arac
    assert ikinci[resimler[0]]["content"][1]["image_url"]["url"].endswith("QUJD")


@pytest.mark.asyncio
async def test_iki_ekran_goruntusu_de_sona_eklenir():
    client = _sahte_client([
        _arac_akisi([("c1", "take_screenshot", {}), ("c2", "list_tabs", {}),
                     ("c3", "take_screenshot", {})]),
        _icerik_akisi("bitti"),
    ])
    run = r.LLMRunner(client, "m", [])
    with patch("app.services.llm_router.get_router", return_value=_sahte_router(client)), \
         patch("app.services.runner.call_tool", new=AsyncMock(side_effect=_arac)), \
         patch("app.services.runner._inject_screen_context", side_effect=lambda m: m):
        "".join([c async for c in run.run([{"role": "user", "content": "ekrana bak"}])])
    ikinci = client.chat.completions.create.await_args_list[1].kwargs["messages"]
    assert _arac_cevaplari_araliksiz(ikinci) == []
    assert [m["role"] for m in ikinci[-2:]] == ["user", "user"]
