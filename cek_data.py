# -*- coding: utf-8 -*-
# Cek data daya tiap percobaan. Jalankan di folder vmdocker-lab:  python cek_data.py [data]
import glob, os, sys
import pandas as pd
import analysis as A

base = sys.argv[1] if len(sys.argv) > 1 else "data"
runs = A.read_runs(os.path.join(base, "runs.csv"))
files = sorted(glob.glob(os.path.join(base, "power*.csv")))
print("Berkas daya:")
tot = []
for f in files:
    try:
        p, _ = A.read_hwinfo([f])
        print(f"  {os.path.basename(f):32s} {len(p):6d} sampel  {p['t'].min()} -> {p['t'].max()}")
        tot.append(p)
    except Exception as e:  # noqa: BLE001
        print(f"  {os.path.basename(f):32s} TIDAK TERBACA ({str(e)[:60]})")
power = pd.concat(tot).sort_values("t").drop_duplicates("t")
print("\nPercobaan dengan sampel daya < 0.8 x durasi:")
bad = 0
for _, r in runs.iterrows():
    dur = (r["end"] - r["start"]).total_seconds()
    n = len(A.power_window(power, r["start"], r["end"]))
    ni = len(A.power_window(power, r["idle_start"], r["idle_end"]))
    if n < 0.8 * dur or ni < 3:
        bad += 1
        print(f"  run {int(r['run_id']):3d} {r['platform']:6s} {r['load']:7s} rep {int(r['rep']):2d} | beban {n}/{dur:.0f} s, idle {ni} | {r['start']}")
print(f"\nTotal bermasalah: {bad} dari {len(runs)}")
