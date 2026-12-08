"""Bildirim ve konum izni yalnız kullanıcı hareketiyle istenir — açılışta kutu çıkmaz.

Eskiden telefonda (≤768 px) sayfa açılır açılmaz `Notification.requestPermission()`
çağrılıyordu: kullanıcı Yuki'yi görmeden tarayıcının izin kutusunu görüyordu (iOS hareketsiz
isteği zaten yok sayar). HARİTA sekmesi açılınca da `getCurrentPosition()` doğrudan
çağrılıp konum izni isteniyordu. Kural:
  · Bildirim izni yalnız HQ › BİLDİRİM "bu cihazı bağla" (`yukiBildirimBagla`) ile.
  · Konum: izin ÖNCEDEN verilmişse sessizce GPS; değilse yaklaşık IP konumu. Gerçek konum
    yalnız ⌖ "Konumumu göster" düğmesiyle istenir.

İki kat:
  A · Statik (sunucusuz): kaynakta açılış yolunda izin isteği yok, düğme ve sözlük var.
  B · Tarayıcı (YUKI_URL varsa): izin API'leri sarılır; açılışta ve HARİTA sekmesi açılırken
      yapılan HER çağrı kırmızıdır; ⌖'ye dokununca konum istenir.
      (`navigator.userActivation` ölçüt olamaz: Playwright'ın `evaluate`'i kullanıcı hareketi
      sayılır; gerçekte de sekmeye dokunmak bir harekettir ama konum isteme niyeti değildir.)

Tarayıcı katı için geçici veriyle ikinci portta sunucu:
    YUKI_DATA_DIR=$(mktemp -d) AUTH_TOKEN= uvicorn app.main:app --port 18824   # backend/ içinde
    YUKI_URL=http://127.0.0.1:18824 python -m pytest frontend/tests/test_izin_istekleri.py -q

Konum SAHTE (Ankara Kızılay), IP konum servisi taklit edilir; ağa gerçek konum gitmez.
"""
from __future__ import annotations

import os
import re
import urllib.request
from pathlib import Path

import pytest

FE = Path(__file__).resolve().parent.parent
INDEX = (FE / "index.html").read_text(encoding="utf-8")
CORE = (FE / "js/core.js").read_text(encoding="utf-8")
MOTOR = (FE / "js/map-engine.js").read_text(encoding="utf-8")
TR = (FE / "js/diller/tr.js").read_text(encoding="utf-8")
EN = (FE / "js/diller/en.js").read_text(encoding="utf-8")

BASE = os.getenv("YUKI_URL", "")
SAHTE = {"latitude": 39.9208, "longitude": 32.8541}


def _govde(kaynak: str, bas: str) -> str:
    """`bas` ile başlayan bloğun gövdesi (süslü parantez dengesiyle)."""
    i = kaynak.index(bas)
    j = kaynak.index("{", i)
    derinlik = 0
    for k in range(j, len(kaynak)):
        derinlik += {"{": 1, "}": -1}.get(kaynak[k], 0)
        if derinlik == 0:
            return kaynak[j:k + 1]
    raise AssertionError(f"blok kapanmadı: {bas}")


# ── A · statik ──────────────────────────────────────────────────────────────

def test_acilista_bildirim_izni_istenmez():
    acilis = _govde(CORE, "(async function _initWebPush()")
    assert "requestPermission" not in acilis, "açılış yolu bildirim izni istiyor"
    # Önceden verilmiş izinde sessiz abonelik sürer
    assert re.search(r"permission\s*===\s*'granted'", acilis)
    # İzin isteği yalnız kullanıcının düğmesinden
    assert "requestPermission" in _govde(CORE, "window.yukiBildirimBagla = async function")


def test_harita_acilisinda_konum_izni_istenmez():
    acilis = _govde(MOTOR, "function initLeafletMap()")
    assert "getCurrentPosition" not in acilis, "HARİTA açılışı konum izni istiyor"
    sessiz = _govde(MOTOR, "function _konumAcilis()")
    # getCurrentPosition yalnız izin 'granted' iken
    assert re.search(r"state\s*===\s*'granted'", sessiz)
    assert "fetchIPLocation" in sessiz


def test_konum_dugmesi_ve_sozluk():
    m = re.search(r'<button[^>]*id="map-konum-ac"[^>]*>', INDEX)
    assert m, "⌖ düğmesi yok"
    assert 'onclick="mapKonumumuGoster()"' in m.group(0)
    assert 'data-i18n-aria-label="harita.konumumu-goster"' in m.group(0)
    assert "window.mapKonumumuGoster = function" in MOTOR
    for anahtar in ("harita.konumumu-goster", "harita.konum-izni-yok", "harita.konum-alinamadi",
                    "harita.konum-desteklenmiyor"):
        assert f"'{anahtar}':" in TR, f"tr.js: {anahtar}"
        assert f"'{anahtar}':" in EN, f"en.js: {anahtar}"


# ── B · tarayıcı ────────────────────────────────────────────────────────────

def _sunucu_var(url: str) -> bool:
    if not url:
        return False
    try:
        urllib.request.urlopen(url + "/ui/", timeout=2)
        return True
    except Exception:
        return False


tarayici_gerek = pytest.mark.skipif(not _sunucu_var(BASE), reason="YUKI_URL yok ya da sunucu cevap vermiyor")

# İzin API'lerini sarar: her çağrının adı kaydedilir.
SARICI = """
(() => {
  window.__izin = [];
  const kayit = ad => window.__izin.push(ad);
  try { Object.defineProperty(Notification, 'permission', {get: () => 'default', configurable: true}); } catch (e) {}
  Notification.requestPermission = () => { kayit('bildirim'); return Promise.resolve('default'); };
  if (!('PushManager' in window)) window.PushManager = function () {};
  const geo = navigator.geolocation;
  geo.getCurrentPosition = (ok, hata) => { kayit('konum'); hata && hata({code: 1}); };
  geo.watchPosition = () => { kayit('konum-izle'); return 0; };
  if (navigator.permissions && navigator.permissions.query) {
    const asil = navigator.permissions.query.bind(navigator.permissions);
    navigator.permissions.query = d => (d && d.name === 'geolocation')
      ? Promise.resolve({state: 'prompt'}) : asil(d);
  }
})();
"""


@pytest.fixture(scope="module")
def tarayici():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        # YUKI_CHROMIUM: Playwright'ın beklediği sürüm kurulu değilse elde olan Chromium'un yolu
        b = p.chromium.launch(executable_path=os.getenv("YUKI_CHROMIUM") or None)
        yield b
        b.close()


def _sayfa(br, vp):
    from perdesiz import PERDESIZ_JS   # açılış animasyonu düğmelerin üstünü örtmesin
    ctx = br.new_context(viewport={"width": vp[0], "height": vp[1]}, geolocation=SAHTE)
    ctx.route("**/ipapi.co/**", lambda r: r.fulfill(json={**SAHTE, "city": "Ankara"}))
    pg = ctx.new_page()
    pg._hatalar = []
    pg.on("pageerror", lambda e: pg._hatalar.append(str(e)))
    pg.add_init_script(SARICI)
    pg.add_init_script(PERDESIZ_JS)
    pg.goto(BASE + "/ui/", wait_until="domcontentloaded")
    pg.wait_for_function("() => typeof window.switchTab === 'function'")
    pg.wait_for_timeout(1500)
    pg.evaluate("() => window.switchTab('map')")
    pg.wait_for_function("() => !document.getElementById('tab-map').hidden")
    pg.wait_for_timeout(1500)
    return pg


@tarayici_gerek
@pytest.mark.parametrize("vp", [(390, 844), (1280, 800)])
def test_acilista_ve_harita_acilisinda_izin_istegi_yok(tarayici, vp):
    pg = _sayfa(tarayici, vp)
    try:
        pg.wait_for_timeout(1500)
        cagrilar = pg.evaluate("() => window.__izin")
        assert cagrilar == [], f"{vp}: kullanıcı istemeden istenen izin: {cagrilar}"
        assert not pg._hatalar, pg._hatalar[:2]
    finally:
        pg.context.close()


@tarayici_gerek
@pytest.mark.parametrize("vp", [(390, 844), (1280, 800)])
def test_konum_dugmesi_gorunur_ve_dokununca_konum_ister(tarayici, vp):
    pg = _sayfa(tarayici, vp)
    try:
        d = pg.locator("#map-konum-ac")
        assert d.is_visible(), f"{vp}: ⌖ görünmüyor"
        k = d.bounding_box()
        assert k["width"] >= 36 and k["height"] >= 36, f"{vp}: ⌖ {k['width']}×{k['height']}"
        # Başka bir öğenin altında kalmasın: merkezdeki en üst öğe düğmenin kendisi (ya da çocuğu)
        ust = pg.evaluate("""() => { const d = document.getElementById('map-konum-ac'), r = d.getBoundingClientRect();
                const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return d.contains(e); }""")
        assert ust, f"{vp}: ⌖ örtülüyor"
        # ⌕ ile çakışmasın
        a = pg.locator("#map-ara-ac").bounding_box()
        assert (k["x"] + k["width"] <= a["x"] + 0.5 or a["x"] + a["width"] <= k["x"] + 0.5
                or k["y"] + k["height"] <= a["y"] + 0.5 or a["y"] + a["height"] <= k["y"] + 0.5), f"{vp}: ⌖ ⌕ ile çakışıyor"
        assert pg.evaluate("() => window.__izin") == []
        d.click()
        pg.wait_for_timeout(300)
        assert pg.evaluate("() => window.__izin") == ["konum"]
        assert not pg._hatalar, pg._hatalar[:2]
    finally:
        pg.context.close()
