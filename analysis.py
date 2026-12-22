# -*- coding: utf-8 -*-
"""
Modul analisis: mengolah file JMeter (.jtl) dan log daya (.csv; typeperf Windows atau HWiNFO)
menjadi energi, waktu tanggap, uji statistik, dan rekomendasi.
Dipakai oleh dashboard (app.py) dan bisa dijalankan lewat analyze.py.
"""
from __future__ import annotations
import os
import numpy as np
import pandas as pd
from scipy import stats

FMT = "%Y-%m-%d %H:%M:%S.%f"
PLATFORMS = ["docker", "vm"]
PLATFORM_LABEL = {"docker": "Docker", "vm": "Mesin Virtual"}


# ---------------------------------------------------------------- pembaca file
def read_runs(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    for c in ("idle_start", "idle_end", "start", "end"):
        df[c] = pd.to_datetime(df[c], format=FMT)
    return df


def read_hwinfo(src, power_col: str | None = None) -> tuple[pd.DataFrame, str]:
    """Baca satu atau beberapa CSV HWiNFO (daftar). Mengembalikan (tabel [t, power_w], nama kolom daya)."""
    srcs = src if isinstance(src, (list, tuple)) else [src]
    parts, col = [], power_col
    for s_ in srcs:
        if hasattr(s_, "seek"):
            s_.seek(0)
        part, col = _read_hwinfo_one(s_, col)
        parts.append(part)
    out = pd.concat(parts).sort_values("t").drop_duplicates("t").reset_index(drop=True)
    return out, col


def _read_pdh(path_or_buf) -> tuple[pd.DataFrame, str] | None:
    """Format typeperf (PDH-CSV): kolom 1 = waktu 'MM/dd/yyyy HH:mm:ss.fff', kolom 2 = daya (miliwatt)."""
    df = pd.read_csv(path_or_buf, encoding="latin-1", engine="python", on_bad_lines="skip")
    cols = [str(c).strip() for c in df.columns]
    if not cols or "pdh-csv" not in cols[0].lower() or len(cols) < 2:
        return None
    t = pd.to_datetime(df.iloc[:, 0].astype(str).str.strip(), format="%m/%d/%Y %H:%M:%S.%f", errors="coerce")
    p = pd.to_numeric(df.iloc[:, 1], errors="coerce") / 1000.0
    out = pd.DataFrame({"t": t, "power_w": p}).dropna().sort_values("t").reset_index(drop=True)
    return out, "Energy Meter RAPL_Package0_PKG (mW -> W)"


def _read_hwinfo_one(path_or_buf, power_col: str | None = None) -> tuple[pd.DataFrame, str]:
    if hasattr(path_or_buf, "seek"):
        path_or_buf.seek(0)
    pdh = _read_pdh(path_or_buf)
    if pdh is not None:
        return pdh
    if hasattr(path_or_buf, "seek"):
        path_or_buf.seek(0)
    df = pd.read_csv(path_or_buf, encoding="latin-1", engine="python", on_bad_lines="skip")
    df.columns = [str(c).strip() for c in df.columns]
    if "Date" not in df.columns or "Time" not in df.columns:
        raise ValueError("File log daya tidak dikenali. Format HWiNFO harus punya kolom 'Date' dan 'Time' (centang 'Date' dan 'Time' saat logging).")
    if power_col is None:
        cands = [c for c in df.columns if "cpu package power" in c.lower()]
        if not cands:
            cands = [c for c in df.columns if "power [w]" in c.lower()]
        if not cands:
            raise ValueError("Kolom daya tidak ditemukan. Pastikan sensor 'CPU Package Power' ikut dicatat.")
        power_col = cands[0]
    ds = df["Date"].astype(str).str.strip() + " " + df["Time"].astype(str).str.strip()
    t = pd.to_datetime(ds, dayfirst=True, errors="coerce", format="mixed")
    p = pd.to_numeric(df[power_col], errors="coerce")
    out = pd.DataFrame({"t": t, "power_w": p}).dropna().sort_values("t").reset_index(drop=True)
    return out, power_col


def summarize_jtl(path_or_buf, rampup_s: float = 0, window_ms=None) -> dict:
    """Ringkas satu berkas JTL.

    window_ms = (mulai, selesai) dalam milidetik epoch. Bila diberikan, hanya sampel yang
    dimulai di dalam jendela percobaan (setelah ramp-up) yang dihitung. Ini mencegah sampel
    susulan atau sisa percobaan lain di berkas yang sama ikut terhitung dan merusak laju permintaan.
    """
    df = pd.read_csv(path_or_buf)
    if df.empty:
        return dict(n=0)
    df = df.sort_values("timeStamp")
    if window_ms is not None:
        w0 = window_ms[0] + rampup_s * 1000
        df = df[(df["timeStamp"] >= w0) & (df["timeStamp"] <= window_ms[1])]
        span = (window_ms[1] - w0) / 1000.0
    else:
        t0 = df["timeStamp"].iloc[0] + rampup_s * 1000
        df = df[df["timeStamp"] >= t0]
        span = (df["timeStamp"].iloc[-1] - df["timeStamp"].iloc[0]) / 1000.0 if len(df) else 0
    if df.empty:
        return dict(n=0)
    ok = df["success"].astype(str).str.lower().eq("true")
    el = df["elapsed"].astype(float)
    return dict(
        n=int(len(df)),
        rt_mean_ms=float(el.mean()),
        rt_median_ms=float(el.median()),
        rt_p95_ms=float(np.percentile(el, 95)),
        throughput_rps=float(len(df) / span) if span > 0 else np.nan,
        error_rate=float(1 - ok.mean()),
    )


def power_window(p: pd.DataFrame, start, end) -> pd.DataFrame:
    return p[(p["t"] >= start) & (p["t"] <= end)]


def energy_wh(w: pd.DataFrame) -> tuple[float, float]:
    """Integrasi daya terhadap waktu (aturan trapesium). Mengembalikan (Wh, rata-rata W)."""
    if len(w) < 3:
        return np.nan, np.nan
    sec = (w["t"] - w["t"].iloc[0]).dt.total_seconds().to_numpy()
    pw = w["power_w"].to_numpy()
    e_j = np.trapezoid(pw, sec) if hasattr(np, "trapezoid") else np.trapz(pw, sec)
    return float(e_j / 3600.0), float(pw.mean())


def build_run_table(runs: pd.DataFrame, power: pd.DataFrame, jtl_loader) -> pd.DataFrame:
    """jtl_loader(nama_file) -> path atau buffer file .jtl"""
    rows = []
    for _, r in runs.iterrows():
        w = power_window(power, r["start"], r["end"])
        e, pmean = energy_wh(w)
        idle_w = power_window(power, r["idle_start"], r["idle_end"])
        pidle = float(idle_w["power_w"].median()) if len(idle_w) >= 3 else np.nan
        dur = (r["end"] - r["start"]).total_seconds()
        net = max((pmean - pidle) * dur / 3600.0, 0.0) if not (np.isnan(pmean) or np.isnan(pidle)) else np.nan
        try:
            # waktu mulai/selesai di runs.csv adalah waktu lokal komputer; JTL memakai epoch UTC
            win = (r["start"].to_pydatetime().astimezone().timestamp() * 1000,
                   r["end"].to_pydatetime().astimezone().timestamp() * 1000)
            j = summarize_jtl(jtl_loader(r["jtl"]), float(r.get("rampup", 0)), win)
        except Exception:
            j = dict(n=0)
        n = j.get("n", 0)
        rows.append(dict(
            run_id=r["run_id"], platform=r["platform"], load=r["load"], users=r["users"], rep=r["rep"],
            durasi_s=dur, energi_wh=e, daya_rata_w=pmean, daya_idle_w=pidle, energi_bersih_wh=net,
            energi_per_1000_req_wh=(e / (n / 1000.0)) if n and not np.isnan(e) else np.nan,
            n_req=n, rt_mean_ms=j.get("rt_mean_ms", np.nan), rt_median_ms=j.get("rt_median_ms", np.nan),
            rt_p95_ms=j.get("rt_p95_ms", np.nan), throughput_rps=j.get("throughput_rps", np.nan),
            error_rate=j.get("error_rate", np.nan),
        ))
    return pd.DataFrame(rows)


# ----------------------------------------------------------- statistik
METRICS = {
    "energi_wh": "Energi (Wh)",
    "energi_bersih_wh": "Energi bersih (Wh)",
    "rt_mean_ms": "Waktu tanggap rata-rata (ms)",
    "rt_p95_ms": "Waktu tanggap P95 (ms)",
    "energi_per_1000_req_wh": "Energi per 1.000 permintaan (Wh)",
    "daya_idle_w": "Daya idle (W)",
}
PRIMARY = ["energi_wh", "rt_mean_ms"]  # keluarga uji untuk koreksi Holm


def _cohen_d(a, b):
    na, nb = len(a), len(b)
    sp = np.sqrt(((na - 1) * np.var(a, ddof=1) + (nb - 1) * np.var(b, ddof=1)) / (na + nb - 2))
    return (np.mean(a) - np.mean(b)) / sp if sp > 0 else np.nan


def _holm(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = np.argsort(pvals)
    adj = np.empty(m)
    prev = 0.0
    for rank, idx in enumerate(order):
        v = min((m - rank) * pvals[idx], 1.0)
        prev = max(prev, v)
        adj[idx] = prev
    return list(adj)


def compare(df: pd.DataFrame, alpha: float = 0.05) -> pd.DataFrame:
    """Bandingkan VM terhadap Docker untuk tiap tingkat beban dan metrik."""
    out = []
    loads = list(dict.fromkeys(df.sort_values("users")["load"]))
    for load in loads:
        for m in METRICS:
            a = df[(df["load"] == load) & (df["platform"] == "docker")][m].dropna().to_numpy()
            b = df[(df["load"] == load) & (df["platform"] == "vm")][m].dropna().to_numpy()
            row = dict(beban=load, metrik=m, n_docker=len(a), n_vm=len(b))
            if len(a) < 3 or len(b) < 3:
                out.append(row)
                continue
            sw_a = stats.shapiro(a).pvalue if len(a) >= 3 else np.nan
            sw_b = stats.shapiro(b).pvalue if len(b) >= 3 else np.nan
            lev = stats.levene(a, b).pvalue
            normal = (sw_a > alpha) and (sw_b > alpha)
            if normal:
                tname = "Welch t"
                p = stats.ttest_ind(a, b, equal_var=False).pvalue
                eff = _cohen_d(b, a)
                ename = "Cohen d"
            else:
                tname = "Mann-Whitney U"
                u = stats.mannwhitneyu(b, a, alternative="two-sided")
                p = u.pvalue
                eff = 2 * u.statistic / (len(a) * len(b)) - 1
                ename = "rank-biserial"
            mean_a, mean_b = a.mean(), b.mean()
            row.update(
                mean_docker=mean_a, mean_vm=mean_b, selisih_pct=(mean_b - mean_a) / mean_a * 100 if mean_a else np.nan,
                shapiro_docker=sw_a, shapiro_vm=sw_b, levene=lev, uji=tname, p=p, efek=eff, jenis_efek=ename,
            )
            out.append(row)
    res = pd.DataFrame(out)
    if "p" in res.columns:
        mask = res["metrik"].isin(PRIMARY) & res["p"].notna()
        res["p_holm"] = np.nan
        if mask.any():
            res.loc[mask, "p_holm"] = _holm(res.loc[mask, "p"].tolist())
        # metrik pendukung: koreksi Holm per metrik pada ketiga tingkat beban
        for m in res["metrik"].unique():
            if m in PRIMARY:
                continue
            mk = (res["metrik"] == m) & res["p"].notna()
            if mk.any():
                res.loc[mk, "p_holm"] = _holm(res.loc[mk, "p"].tolist())
        res["bermakna"] = res["p_holm"] < alpha
    return res


def _fp(p):
    return "< 0.001" if p < 0.001 else f"= {p:.3f}"


def recommend(res: pd.DataFrame, alpha: float = 0.05) -> list[str]:
    """Kalimat rekomendasi berbasis aturan dari hasil uji (bukan keputusan akhir)."""
    lines = []
    if "p_holm" not in res.columns:
        return ["Data belum cukup untuk uji statistik (minimal 3 ulangan per kelompok)."]
    for load in dict.fromkeys(res["beban"]):
        e = res[(res["beban"] == load) & (res["metrik"] == "energi_wh")]
        t = res[(res["beban"] == load) & (res["metrik"] == "rt_mean_ms")]
        if e.empty or t.empty or e["p_holm"].isna().all() or t["p_holm"].isna().all():
            continue
        e, t = e.iloc[0], t.iloc[0]

        def verdict(r, unit):
            if not r["bermakna"]:
                return f"tidak berbeda bermakna (p Holm {_fp(r['p_holm'])})"
            who = "Docker" if r["selisih_pct"] > 0 else "Mesin Virtual"
            return (f"{who} lebih rendah {abs(r['selisih_pct']):.1f}% "
                    f"(p Holm {_fp(r['p_holm'])}, {r['jenis_efek']} = {r['efek']:.2f})")

        ev, tv = verdict(e, "Wh"), verdict(t, "ms")
        if e["bermakna"] and t["bermakna"] and ((e["selisih_pct"] > 0) == (t["selisih_pct"] > 0)):
            who = "Docker" if e["selisih_pct"] > 0 else "Mesin Virtual"
            kes = f"**{who} unggul pada kedua ukuran.**"
        elif e["bermakna"] and t["bermakna"]:
            kes = "**Ada pertukaran:** satu platform lebih hemat energi, yang lain lebih cepat."
        elif e["bermakna"] or t["bermakna"]:
            kes = "**Hanya satu ukuran yang berbeda bermakna.**"
        else:
            kes = "**Belum ada perbedaan yang terbukti bermakna pada beban ini** (tidak berarti kedua platform setara)."
        lines.append(f"Beban **{load}**: energi {ev}; waktu tanggap {tv}. {kes}")
    return lines or ["Belum ada pasangan data yang cukup."]
