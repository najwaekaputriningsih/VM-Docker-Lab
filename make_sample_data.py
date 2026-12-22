# -*- coding: utf-8 -*-

# Membuat DATA SIMULASI untuk mencoba dashboard tanpa menunggu percobaan asli.
# !! Data ini PALSU (dibangkitkan acak) dan TIDAK boleh dipakai sebagai hasil skripsi. !!
# Hasil: folder data_contoh/ (runs.csv, power_*.csv, jtl/*.jtl)

import os
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

import config as C
from analysis import FMT

rng = np.random.default_rng(7)
OUT = "data_contoh"
os.makedirs(os.path.join(OUT, "jtl"), exist_ok=True)

DUR, REPS = 60, 8          # dipersingkat agar cepat
t0 = datetime(2026, 11, 20, 9, 0, 0)
BASE = {"docker": 9.0, "vm": 10.2}        # watt saat idle (simulasi)
PER_USER = {"docker": 0.040, "vm": 0.058}  # tambahan watt per pengguna (simulasi)
RT = {"docker": 6.0, "vm": 8.5}            # ms dasar (simulasi)

runs, power = [], []
t = t0
rid = 0
for plat in ["docker", "vm"]:
    order = [(n, u, r) for n, u in C.LOADS.items() for r in range(1, REPS + 1)]
    rng.shuffle(order)
    for name, users, rep in order:
        rid += 1
        idle_s, idle_e = t, t + timedelta(seconds=15)
        st, en = idle_e, idle_e + timedelta(seconds=DUR)
        for s in range(0, int((en - idle_s).total_seconds()) + 1):
            ts = idle_s + timedelta(seconds=s)
            load_on = ts >= st
            p = BASE[plat] + (PER_USER[plat] * users if load_on else 0) + rng.normal(0, 0.4)
            power.append((ts, p))
        # JTL simulasi
        n = int(DUR * users / 0.55)
        ts_ms = (st.timestamp() * 1000 + np.sort(rng.uniform(0, DUR * 1000, n))).astype(np.int64)
        el = np.maximum(1, rng.gamma(2.0, (RT[plat] + 0.04 * users) / 2.0, n)).astype(int)
        jt = pd.DataFrame({"timeStamp": ts_ms, "elapsed": el, "label": "GET /", "responseCode": 200,
                           "success": "true"})
        rel = f"jtl/run_{rid:03d}_{plat}_{name}_{rep}.jtl"
        jt.to_csv(os.path.join(OUT, rel), index=False)
        runs.append(dict(run_id=rid, session=1 if plat == "docker" else 2, platform=plat, load=name, users=users,
                         rep=rep, port=0, rampup=0, duration=DUR, idle_start=idle_s.strftime(FMT),
                         idle_end=idle_e.strftime(FMT), start=st.strftime(FMT), end=en.strftime(FMT),
                         jtl=rel, exit_code=0))
        t = en + timedelta(seconds=20)
pd.DataFrame(runs).to_csv(os.path.join(OUT, "runs.csv"), index=False)

# format typeperf (PDH-CSV): waktu MM/dd/yyyy HH:mm:ss.fff, daya dalam miliwatt; satu file per platform
hw = pd.DataFrame(power, columns=["t", "p"])
head = '"(PDH-CSV 4.0)","\\\\PC\\Energy Meter(RAPL_Package0_PKG)\\Power"'
cut = pd.to_datetime([r["idle_start"] for r in runs if r["platform"] == "vm"][0], format=FMT)
for plat, part in (("docker", hw[hw["t"] < cut]), ("vm", hw[hw["t"] >= cut])):
    with open(os.path.join(OUT, f"power_{plat}.csv"), "w", encoding="utf-8", newline="") as f:
        f.write(head + "\n")
        for t_, p_ in zip(part["t"], part["p"]):
            ms = t_.microsecond // 1000
            f.write(f'"{t_:%m/%d/%Y %H:%M:%S}.{ms:03d}","{p_ * 1000:.6f}"\n')
print("Selesai: folder", OUT, "-", len(runs), "percobaan (DATA SIMULASI)")
