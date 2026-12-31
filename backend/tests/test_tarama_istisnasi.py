"""Bağımlılık taramasındaki süreli istisnanın sınırları.

`dependency-scan.yml` CVE-2026-137940'ı (Pillow ImageMath tamsayı bölme/mod)
süreli olarak yok sayıyor. Gerekçe: Yuki ImageMath'i hiç kullanmıyor. Bu dosya
o gerekçeyi ve istisnanın darlığını sabitler:

- ImageMath (ya da _imagingmath) depoda kullanılmaya başlarsa istisna artık
  doğru değildir → burada kırmızı.
- İstisna yalnız bu kimliği kapsar, üç tarama adımının üçüne de aynı bayrak
  gider, son tarih yazılıdır ve 120 günden uzun değildir.
"""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent.parent
AKIS = KOK / ".github" / "workflows" / "dependency-scan.yml"
IZINLI = {"CVE-2026-137940"}
ISTISNA_EKLENDI = dt.date(2026, 12, 31)
ATLA = {".git", "node_modules", "venv", ".venv", "__pycache__"}


def _metin() -> str:
    return AKIS.read_text(encoding="utf-8")


def _py_dosyalari():
    for yol in KOK.rglob("*.py"):
        parcalar = set(yol.relative_to(KOK).parts)
        if parcalar & ATLA or any(p.startswith("pybundle") for p in parcalar):
            continue
        if yol.resolve() == Path(__file__).resolve():
            continue
        yield yol


def test_imagemath_kullanilmiyor():
    desen = re.compile(r"\bImageMath\b|_imagingmath")
    bulunan = [
        str(y.relative_to(KOK))
        for y in _py_dosyalari()
        if desen.search(y.read_text(encoding="utf-8", errors="ignore"))
    ]
    assert not bulunan, (
        "ImageMath kullanılıyor; dependency-scan.yml'deki CVE-2026-137940 "
        f"istisnasının gerekçesi artık geçersiz: {bulunan}"
    )


def test_istisna_yalniz_izinli_kimlik():
    kimlikler = set(re.findall(r"--ignore-vuln[ =]+([A-Za-z0-9-]+)", _metin()))
    assert kimlikler == IZINLI


def test_uc_tarama_adimi_ayni_bayragi_aliyor():
    kosular = re.findall(r"run:\s*(pip-audit\s[^\n]*)", _metin())
    assert len(kosular) == 3, kosular
    for k in kosular:
        assert k.rstrip().endswith("$PIP_AUDIT_ISTISNA"), k
        assert "--ignore-vuln" not in k, k


def test_istisna_son_tarihli_ve_kisa():
    m = re.search(r"SON=(\d{8})", _metin())
    assert m, "istisnanın son tarihi yok"
    son = dt.datetime.strptime(m.group(1), "%Y%m%d").date()
    assert 0 < (son - ISTISNA_EKLENDI).days <= 120
    assert re.search(r'date -u \+%Y%m%d\)" -le "\$SON"', _metin()), (
        "son tarih denetimi bayrağı koşula bağlamıyor"
    )
