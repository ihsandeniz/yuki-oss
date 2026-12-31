"""İş sırası bitiş kancası / eşitleme kapılarının mutasyon sınavı — her kapıyı bir kez bilerek kırar,
testin yakaladığını ölçer. Doğrudan koşulur (pytest toplamaz):

    venv/bin/python tests/mutasyon_gorev_kuyrugu.py

Çıkış 0 = bütün mutasyonlar yakalandı. Dosyalar her adımdan sonra geri yüklenir.
"""
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
KUYRUK = "app/services/gorev_kuyrugu.py"
SERVIS = "app/services/gorev.py"
TEST = [sys.executable, "-m", "pytest", "tests/test_gorev_kuyrugu.py", "-q", "-x", "-p", "no:cacheprovider"]
KAPI = 'if g != "kosuyor" and k["gid"] in self.servis._kosan:'

MUTASYONLAR = [
    ("eşitleme kancayı bekliyor", KUYRUK, KAPI, "if False:"),
    ("eşitleme DEVAM'ı da atlıyor", KUYRUK, KAPI, 'if k["gid"] in self.servis._kosan:'),
    ("kanca sırayı ilerletmiyor", KUYRUK,
     'if kayit.get("durum") in ILERLETEN:\n            self._ilerlet()',
     'if kayit.get("durum") in ILERLETEN:\n            pass'),
    ("kanca kaydı yalnız kosuyor'da arıyor", KUYRUK,
     'and x.get("durum") in ("kosuyor", "durdu")]', 'and x.get("durum") in ("kosuyor",)]'),
    ("koşu kaydı silinmiyor", SERVIS,
     "if self._kosan.get(gid) is kosu:\n                del self._kosan[gid]",
     "if self._kosan.get(gid) is kosu:\n                pass"),
]

# Taban yeşil değilse her mutasyon "yakalandı" görünür; o sonuç anlamsızdır.
r = subprocess.run(TEST, cwd=BACKEND, capture_output=True, text=True, timeout=300)
assert r.returncode == 0, f"taban kırmızı:\n{r.stdout[-800:]}"
print("taban yeşil", flush=True)

yakalanan = 0
for ad, dosya, eski, yeni in MUTASYONLAR:
    yol = BACKEND / dosya
    asil = yol.read_text(encoding="utf-8")
    assert asil.count(eski) == 1, f"{ad}: kalıp yok ya da birden çok"
    try:
        yol.write_text(asil.replace(eski, yeni, 1), encoding="utf-8")
        r = subprocess.run(TEST, cwd=BACKEND, capture_output=True, text=True, timeout=300)
    finally:
        yol.write_text(asil, encoding="utf-8")
    tamam = r.returncode != 0
    yakalanan += tamam
    print(f"{'yakalandı' if tamam else 'KAÇTI    '}  {ad}", flush=True)
print(f"{yakalanan}/{len(MUTASYONLAR)}")
sys.exit(0 if yakalanan == len(MUTASYONLAR) else 1)
