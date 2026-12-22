# -*- coding: utf-8 -*-
# Menghapus percobaan tertentu dari data\\runs.csv agar diulang oleh run_experiment.py.
# Pemakaian (di folder vmdocker-lab):  python ulang_percobaan.py 33 46 56
# runs.csv dicadangkan dulu.
import csv, os, shutil, sys
from datetime import datetime
ids = {int(x) for x in sys.argv[1:]}
if not ids:
    sys.exit("Sebutkan nomor percobaan, mis: python ulang_percobaan.py 33 46 56")
p = os.path.join("data", "runs.csv")
bak = os.path.join("data", f"runs_cadangan_{datetime.now():%m%d_%H%M%S}.csv")
shutil.copy(p, bak)
rows = list(csv.DictReader(open(p, encoding="utf-8")))
keep = [r for r in rows if int(r["run_id"]) not in ids]
with open(p, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(keep)
print(f"Cadangan: {bak}\nDihapus: {len(rows)-len(keep)} baris; tersisa {len(keep)} percobaan.")
