"""
ingest_andringa.py  -  Pengolah data sekunder (Andringa dkk., Zenodo 14935965)

Membaca ZIP dataset LANGSUNG (tanpa ekstrak), lalu:
  1. membersihkan  : JSON Prometheus + CSV Locust  ->  satu baris per percobaan
  2. mengolah      : counter joule -> energi (J) & daya rata-rata (W); respons dari Locust
  3. meringkas     : per pola beban x jumlah pengguna
  4. menguji       : korelasi Spearman & Kruskal-Wallis (beban -> energi / respons)

Pemakaian (di folder vmdocker-lab):
    python ingest_andringa.py "C:\\skripsi\\...v4.zip"  [folder_keluaran]

Hasil (default folder 'hasil_andringa'):
    andringa_bersih.csv     satu baris per percobaan (data setelah diolah)
    andringa_ringkasan.csv  rata-rata, SD, n per pola beban x pengguna
    andringa_uji.csv        hasil uji statistik
    info_tambahan.txt       cuplikan README, log eksperimen, label metrik (untuk verifikasi)
Skrip ini hanya MEMBACA zip; tidak mengubah apa pun.
"""
import io
import json
import math
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

# --- metrik yang dipakai --------------------------------------------------
# counter kumulatif (joule) -> energi = jumlah kenaikan selama pengujian
COUNTER = {
    "energi_rapl_j": "node_rapl_package_joules_total.json",     # utama (RAPL package, setara metode utama)
    "energi_kepler_j": "kepler_node_package_joules_total.json",  # pembanding silang
}
# gauge (watt/mikrowatt) -> rata-rata waktu
GAUGE = {
    "daya_scaph_w": ("scaph_host_power_microwatts.json", 1e-6),
}
POLA_SAH = ("constant", "linear", "direct")
RE_USERS = re.compile(r"^(\d+)_users_round_(\d+)$")


def baca_json(zf, nama):
    try:
        with zf.open(nama) as f:
            j = json.load(f)
    except Exception:
        return []
    if not isinstance(j, dict) or str(j.get("status", "")).strip("'\"") != "success":
        return []
    return j.get("data", {}).get("result", []) or []


def nilai_series(r):
    out = []
    for t, v in r.get("values", []):
        try:
            x = float(v)
            if math.isfinite(x):
                out.append((float(t), x))
        except (TypeError, ValueError):
            pass
    return out


def delta_counter(seri):
    """Jumlah kenaikan counter; reset (nilai turun) ditangani."""
    v = [x for _, x in seri]
    tot = 0.0
    for a, b in zip(v, v[1:]):
        d = b - a
        tot += d if d >= 0 else b
    return tot


def olah_counter(zf, nama):
    res = baca_json(zf, nama)
    series = [nilai_series(r) for r in res]
    series = [s for s in series if len(s) >= 2]
    if not series:
        return np.nan, np.nan, 0
    total = sum(delta_counter(s) for s in series)
    ts = [t for s in series for t, _ in s]
    return total, max(ts) - min(ts), len(series)


def olah_gauge(zf, nama, skala):
    res = baca_json(zf, nama)
    series = [nilai_series(r) for r in res]
    series = [s for s in series if s]
    if not series:
        return np.nan
    return sum(np.mean([x for _, x in s]) for s in series) * skala


def baca_locust(zf, nama):
    with zf.open(nama) as f:
        df = pd.read_csv(io.TextIOWrapper(f, encoding="utf-8", errors="replace"))
    if df.empty:
        return None
    agg = df[df["Name"].astype(str).str.lower() == "aggregated"]
    if len(agg):
        r = agg.iloc[-1]
        return dict(
            n_request=r["Request Count"], n_gagal=r["Failure Count"],
            resp_rata_ms=r["Average Response Time"], resp_median_ms=r["Median Response Time"],
            resp_p95_ms=r.get("95%", np.nan), rps=r["Requests/s"],
            sumber_locust="Aggregated",
        )
    n = df["Request Count"].sum()          # cadangan: gabungkan per-endpoint
    w = df["Request Count"] / n if n else 0
    return dict(
        n_request=n, n_gagal=df["Failure Count"].sum(),
        resp_rata_ms=(df["Average Response Time"] * w).sum(),
        resp_median_ms=(df["Median Response Time"] * w).sum(),
        resp_p95_ms=(df["95%"] * w).sum() if "95%" in df else np.nan,
        rps=df["Requests/s"].sum(), sumber_locust="gabungan_endpoint",
    )


def olah(df, out):
    """Tahap pembersihan, ringkasan, dan uji. Masukan: satu baris per percobaan."""
    # ---- pembersihan & turunan ------------------------------------------
    cat = []
    for _, r in df.iterrows():
        if not np.isfinite(r.get("energi_rapl_j", np.nan)):
            cat.append("tanpa_energi_rapl")
        elif not (r.get("durasi_s", 0) > 0):
            cat.append("durasi_tidak_valid")
        elif r["energi_rapl_j"] <= 0:
            cat.append("energi_nol")
        else:
            cat.append("ok")
    df["catatan"] = cat
    df["daya_rapl_w"] = df["energi_rapl_j"] / df["durasi_s"]
    df["energi_rapl_wh"] = df["energi_rapl_j"] / 3600.0
    # Kepler: counter sering 0 / tidak konsisten antar putaran -> dinilai tidak andal, tidak dipakai
    df["kepler_andal"] = df["energi_kepler_j"].fillna(0) > 0
    df["daya_kepler_w"] = np.where(df["kepler_andal"], df["energi_kepler_j"] / df["durasi_s"], np.nan)
    df["tingkat_gagal_pct"] = np.where(df["n_request"] > 0, 100 * df["n_gagal"] / df["n_request"], np.nan)
    df["valid_energi"] = df["catatan"].eq("ok")
    df["valid_respons"] = df["n_request"].fillna(0) > 0
    # label tingkat beban: constant = jumlah pengguna; linear/direct = satu profil beban naik bertahap
    df["level_beban"] = np.where(df["pengguna"].notna(), df["pengguna"].fillna(0).astype(int).astype(str),
                                 np.where(df["pola_beban"] == "linear", "naik 0-100 pengguna", "naik 1-29 replika"))
    df.to_csv(out / "andringa_bersih.csv", index=False, encoding="utf-8-sig")

    # ---- ringkasan (daya rata-rata, BUKAN energi total: durasi tiap pola berbeda) ----
    v = df[df["valid_energi"] | df["valid_respons"]]
    metr = ["daya_rapl_w", "energi_rapl_wh", "resp_rata_ms", "resp_p95_ms", "rps", "tingkat_gagal_pct"]
    g = v.groupby(["pola_beban", "level_beban"], sort=False)
    rg = g[metr].agg(["count", "mean", "std"])
    rg.columns = [f"{a}_{b}" for a, b in rg.columns]
    rg = rg.reset_index()
    rg["pengguna"] = pd.to_numeric(rg["level_beban"], errors="coerce")
    rg["_u"] = rg["pengguna"].fillna(1e9)
    rg = rg.sort_values(["pola_beban", "_u"]).drop(columns="_u")
    rg.to_csv(out / "andringa_ringkasan.csv", index=False, encoding="utf-8-sig")

    # ---- uji statistik (hanya pola constant: punya beberapa tingkat pengguna) ----
    uji = []
    c = v[v["pola_beban"] == "constant"]
    for var in ["daya_rapl_w", "resp_rata_ms", "resp_p95_ms", "tingkat_gagal_pct"]:
        for nama_uji, dd in (("semua tingkat", c), ("tanpa 0 pengguna", c[c["pengguna"] > 0])):
            dd = dd.dropna(subset=["pengguna", var])
            if dd["pengguna"].nunique() >= 3 and len(dd) >= 6:
                rho, p = stats.spearmanr(dd["pengguna"], dd[var])
                uji.append(dict(pola_beban="constant", variabel=var, uji=f"Spearman (pengguna vs variabel; {nama_uji})",
                                n=len(dd), statistik=rho, p=p))
        dd = c.dropna(subset=["pengguna", var])
        grp = [x[var].values for _, x in dd.groupby("pengguna") if len(x) >= 2]
        if len(grp) >= 2:
            h, p = stats.kruskal(*grp)
            uji.append(dict(pola_beban="constant", variabel=var, uji="Kruskal-Wallis (antar tingkat pengguna)",
                            n=len(dd), statistik=h, p=p))
    # perubahan daya relatif terhadap 0 pengguna (0 pengguna = sistem tanpa aplikasi uji yang dibebani)
    dasar = c.loc[c["pengguna"] == 0, "daya_rapl_w"].mean()
    for u, x in c[c["pengguna"] > 0].groupby("pengguna"):
        if np.isfinite(dasar) and dasar > 0:
            uji.append(dict(pola_beban="constant", variabel="daya_rapl_w",
                            uji=f"perubahan vs 0 pengguna (%), pengguna={int(u)}",
                            n=len(x), statistik=100 * (x["daya_rapl_w"].mean() / dasar - 1), p=np.nan))
    pd.DataFrame(uji).to_csv(out / "andringa_uji.csv", index=False, encoding="utf-8-sig")


def proses(path_zip, out):
    out.mkdir(parents=True, exist_ok=True)
    zf = zipfile.ZipFile(path_zip)
    nama = [n for n in zf.namelist() if not n.endswith("/")]

    # kelompokkan per (pola, folder_run)
    runs = {}
    for n in nama:
        p = n.split("/")
        if len(p) >= 4 and p[1] in POLA_SAH:      # folder 'scripts' bukan data percobaan
            runs.setdefault((p[1], p[2]), []).append(n)

    baris = []
    for (pola, run), files in sorted(runs.items()):
        m = RE_USERS.match(run)
        rec = dict(sumber="Andringa_Zenodo", pola_beban=pola, folder=run,
                   pengguna=int(m.group(1)) if m else np.nan,
                   putaran=int(m.group(2)) if m else np.nan)
        peta = {f.split("/")[-1]: f for f in files}

        durasi = np.nan
        for kol, fn in COUNTER.items():
            if fn in peta:
                e, d, ns = olah_counter(zf, peta[fn])
                rec[kol] = e
                rec[kol.replace("_j", "_nseri")] = ns
                if kol == "energi_rapl_j":
                    durasi = d
                elif not np.isfinite(durasi):
                    durasi = d
            else:
                rec[kol] = np.nan
        rec["durasi_s"] = durasi
        for kol, (fn, skala) in GAUGE.items():
            rec[kol] = olah_gauge(zf, peta[fn], skala) if fn in peta else np.nan

        csvs = sorted(f for f in peta if f.startswith("requests_") and f.endswith(".csv"))
        loc = baca_locust(zf, peta[csvs[0]]) if csvs else None
        rec.update(loc or {k: np.nan for k in
                           ["n_request", "n_gagal", "resp_rata_ms", "resp_median_ms",
                            "resp_p95_ms", "rps"]})
        baris.append(rec)

    df = pd.DataFrame(baris)
    if df.empty:
        sys.exit("Tidak ada folder percobaan yang terbaca. Cek nama ZIP/struktur folder.")

    olah(df, out)

    # ---- info tambahan (untuk verifikasi struktur) -------------------------
    with open(out / "info_tambahan.txt", "w", encoding="utf-8") as f:
        for kunci in ("README.md", "experiments_log.txt"):
            hit = [n for n in nama if n.endswith("/" + kunci)]
            if hit:
                txt = zf.read(hit[0]).decode("utf-8", "replace").splitlines()
                f.write(f"===== {kunci} (80 baris pertama) =====\n" + "\n".join(txt[:80]) + "\n\n")
        # label metrik node RAPL dari satu percobaan
        contoh = next((n for n in nama if n.endswith("node_rapl_package_joules_total.json")), None)
        if contoh:
            f.write(f"===== label series {contoh} =====\n")
            for r in baca_json(zf, contoh)[:6]:
                f.write(json.dumps(r.get("metric", {}), ensure_ascii=False) + f"  | n_nilai={len(r.get('values', []))}\n")
        f.write("\n===== catatan percobaan =====\n" + df["catatan"].value_counts().to_string() + "\n")
        f.write("\n===== jumlah percobaan per pola x pengguna =====\n")
        f.write(df.groupby(["pola_beban", "pengguna"]).size().to_string() + "\n")

    print(f"Percobaan terbaca : {len(df)} (hanya folder constant/linear/direct)")
    print(df["catatan"].value_counts().to_string())
    print(f"Hasil disimpan di : {out.resolve()}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Pemakaian: python ingest_andringa.py "path\\file.zip" [folder_keluaran]')
    proses(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else Path("hasil_andringa"))
