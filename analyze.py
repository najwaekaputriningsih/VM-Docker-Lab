# -*- coding: utf-8 -*-
# Analisis lewat baris perintah (tanpa dashboard).
# Contoh:  python analyze.py data_contoh data_contoh/power_docker.csv

import os
import sys

import analysis as A

if len(sys.argv) < 3:
    sys.exit("Pemakaian: python analyze.py <folder_hasil> <log_daya.csv> [log2.csv ...]")
base, hw = sys.argv[1], list(sys.argv[2:])
runs = A.read_runs(os.path.join(base, "runs.csv"))
power, col = A.read_hwinfo(hw)
df = A.build_run_table(runs, power, lambda rel: os.path.join(base, rel))
res = A.compare(df)
df.to_csv(os.path.join(base, "hasil_percobaan.csv"), index=False)
res.to_csv(os.path.join(base, "hasil_uji_statistik.csv"), index=False)
print("Kolom daya:", col)
print(res.round(4).to_string())
print()
for line in A.recommend(res):
    print("-", line.replace("**", ""))
