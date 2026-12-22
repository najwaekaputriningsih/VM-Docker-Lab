# -*- coding: utf-8 -*-
"""Alur pengolahan data mentah -> data bersih -> statistik -> Excel.
Dipakai bersama oleh API (api.py), dashboard, dan baris perintah."""
import glob
import io
import os

import numpy as np
import pandas as pd
from scipy import stats

import analysis as A

HERE = os.path.dirname(os.path.abspath(__file__))


# ------------------------------------------------------------ data percobaan sendiri
def process_experiment(folder: str, alpha: float = 0.05) -> dict:
    """Mengolah data mentah satu folder: runs.csv + .jtl (JMeter) + log daya."""
    base = folder if os.path.isabs(folder) else os.path.join(HERE, folder)
    runs = A.read_runs(os.path.join(base, "runs.csv"))
    hw = sorted(glob.glob(os.path.join(base, "power*.csv")) + glob.glob(os.path.join(base, "hwinfo*.csv")))
    if not hw:
        raise FileNotFoundError("log daya (power*.csv) tidak ditemukan")
    power, col = A.read_hwinfo(hw)
    df = A.build_run_table(runs, power, lambda rel: os.path.join(base, rel))
    df["platform_label"] = df["platform"].map(A.PLATFORM_LABEL)
    res = A.compare(df, alpha)
    log = [
        ("Percobaan terbaca (runs.csv)", len(runs)),
        ("Berkas log daya", len(hw)),
        ("Sampel daya mentah", len(power)),
        ("Kolom daya dipakai", col),
        ("Percobaan tanpa data daya cukup", int(df["energi_wh"].isna().sum())),
        ("Percobaan tanpa respons JMeter", int((df["n_req"] == 0).sum())),
    ]
    return dict(runs=df, tests=res, recommendation=A.recommend(res, alpha) if "p" in res.columns else [],
                log=pd.DataFrame(log, columns=["tahap", "nilai"]))


# ------------------------------------------------------------ data eksternal (Kaggle dkk.)
def clean_external(raw: pd.DataFrame, value_col: str, group_col: str | None = None):
    """Membersihkan data mentah eksternal; mengembalikan (data_bersih, laporan_pembersihan)."""
    rep = []
    df = raw.copy()
    rep.append(("Baris mentah", len(df)))
    df.columns = [str(c).strip() for c in df.columns]
    for c in (value_col, group_col):
        if c and c not in df.columns:
            raise ValueError(f"Kolom '{c}' tidak ada. Kolom tersedia: {list(df.columns)}")
    n = len(df); df = df.drop_duplicates(); rep.append(("Baris duplikat dibuang", n - len(df)))
    df[value_col] = pd.to_numeric(df[value_col].astype(str).str.replace(",", ".", regex=False), errors="coerce")
    keep = [value_col] + ([group_col] if group_col else [])
    n = len(df); df = df.dropna(subset=keep); rep.append(("Baris kosong atau bukan angka dibuang", n - len(df)))
    n = len(df); df = df[df[value_col] >= 0]; rep.append(("Nilai negatif dibuang", n - len(df)))
    if group_col:
        df[group_col] = df[group_col].astype(str).str.strip()
    q1, q3 = df[value_col].quantile([.25, .75]); iqr = q3 - q1
    df["pencilan"] = (df[value_col] < q1 - 1.5 * iqr) | (df[value_col] > q3 + 1.5 * iqr)
    rep.append(("Pencilan ditandai (IQR 1,5; tidak dibuang)", int(df["pencilan"].sum())))
    rep.append(("Baris bersih", len(df)))
    return df.reset_index(drop=True), pd.DataFrame(rep, columns=["tahap", "nilai"])


def analyze_external(df: pd.DataFrame, value_col: str, group_col: str | None = None, alpha: float = 0.05) -> dict:
    if group_col:
        g = df.groupby(group_col)[value_col].agg(["count", "mean", "median", "std", "min", "max"]).reset_index()
    else:
        g = df[value_col].agg(["count", "mean", "median", "std", "min", "max"]).to_frame().T
    out = dict(summary=g.round(4), tests=pd.DataFrame())
    if group_col and df[group_col].nunique() == 2:
        (n1, a), (n2, b) = [(k, v[value_col].to_numpy()) for k, v in df.groupby(group_col)]
        if min(len(a), len(b)) >= 3:
            normal = all(stats.shapiro(x[:5000])[1] > alpha for x in (a, b))
            if normal:
                t = stats.ttest_ind(a, b, equal_var=False); name, p = "Welch t", t.pvalue
            else:
                u = stats.mannwhitneyu(a, b, alternative="two-sided"); name, p = "Mann-Whitney U", u.pvalue
            out["tests"] = pd.DataFrame([dict(kelompok_a=n1, kelompok_b=n2, uji=name, p=p,
                                              signifikan=bool(p < alpha), selisih_pct=(b.mean() - a.mean()) / a.mean() * 100)]).round(5)
    return out


def read_csv_bytes(b: bytes) -> pd.DataFrame:
    return pd.read_csv(io.BytesIO(b), sep=None, engine="python")


# ------------------------------------------------------------ Excel
def build_excel(exp: dict | None, ext: dict | None = None) -> bytes:
    from openpyxl.chart import BarChart, Reference
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        sheets = []
        if exp:
            runs = exp["runs"].drop(columns=["platform"], errors="ignore")
            sheets += [("Data percobaan", runs), ("Pengolahan data", exp["log"]), ("Uji statistik", exp["tests"]),
                       ("Rekomendasi", pd.DataFrame({"rekomendasi": [s.replace("**", "") for s in exp["recommendation"]]}))]
            g = exp["runs"].groupby(["load", "platform_label"])[["energi_wh", "rt_mean_ms", "rt_p95_ms", "throughput_rps", "error_rate"]].mean().round(4).reset_index()
            sheets.insert(1, ("Ringkasan", g))
        if ext:
            sheets += [("Eksternal - pembersihan", ext["log"]), ("Eksternal - ringkasan", ext["summary"]),
                       ("Eksternal - uji", ext["tests"]), ("Eksternal - data bersih", ext["clean"])]
        for name, d in sheets:
            d.to_excel(xw, sheet_name=name[:31], index=False)
        for ws in xw.book.worksheets:
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F4E78")
            for i, col in enumerate(ws.columns, 1):
                ws.column_dimensions[get_column_letter(i)].width = min(60, max(10, max(len(str(c.value or "")) for c in col) + 2))
            ws.freeze_panes = "A2"
        if exp and "Ringkasan" in xw.book.sheetnames:
            ws = xw.book["Ringkasan"]; n = ws.max_row
            for k, (title, colno, anchor) in enumerate([("Energi rata-rata (Wh)", 3, "H2"), ("Waktu tanggap rata-rata (ms)", 4, "H20")]):
                ch = BarChart(); ch.title = title; ch.type = "col"
                ch.add_data(Reference(ws, min_col=colno, min_row=1, max_row=n), titles_from_data=True)
                ch.set_categories(Reference(ws, min_col=1, min_row=2, max_row=n))
                ch.height, ch.width = 8, 14; ws.add_chart(ch, anchor)
    return buf.getvalue()
