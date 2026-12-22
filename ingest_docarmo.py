# ingest_docarmo.py - Pengolah data sekunder #2 (do Carmo dkk., Zenodo 6459234)
# Perbandingan KVM (mesin virtual) vs LXC/Docker (kontainer): RTT dan penggunaan CPU.

# Pemakaian:  python ingest_docarmo.py "path\\file.csv ATAU file.zip" [folder_keluaran]
# Hasil (default 'hasil_docarmo'):
#   docarmo_bersih.csv      data setelah dibersihkan (baris per sampel)
#   docarmo_konfigurasi.csv satu baris per konfigurasi percobaan (median/P95 RTT, rata-rata CPU)
#   docarmo_pasangan.csv    pasangan KVM vs Docker pada konfigurasi yang sama
#   docarmo_uji.csv         uji statistik (Wilcoxon berpasangan, rasio median, efek)
#   docarmo_log.txt         catatan pembersihan
# Unit analisis = KONFIGURASI, bukan baris sampel (1,6 juta sampel bukan ulangan bebas).

import io, sys, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats

ALIAS = {  # nama kolom bisa sedikit berbeda antar versi
    "vm_number": "vm_number", "vmnumber": "vm_number", "cpuaffinity": "cpu_affinity",
    "loadlocation": "load_location", "loadtype": "load_type", "frequency": "frequency",
    "driver": "driver", "virttype": "virt_type", "cpu_hs_usage": "cpu_hs", "cpu_hr_usage": "cpu_hr",
    "rtt_ping": "rtt", "rtt": "rtt",
}
KUNCI = ["vm_number", "cpu_affinity", "load_location", "load_type", "frequency"]


def baca(path):
    p = Path(path)
    if p.suffix.lower() == ".zip":
        z = zipfile.ZipFile(p)
        cs = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if not cs:
            sys.exit("Tidak ada CSV di dalam ZIP.")
        cs.sort()
        print("Membaca", len(cs), "berkas CSV:", *cs, sep="\n  ")
        kolom, bagian = None, []
        for n in cs:  # sebagian bagian dataset tidak punya baris judul kolom
            raw = z.read(n)
            punya = b"rtt" in raw[:400].lower()
            d = pd.read_csv(io.BytesIO(raw)) if punya else pd.read_csv(io.BytesIO(raw), header=None)
            if punya:
                kolom = list(d.columns)
            else:
                if kolom is None:
                    sys.exit("Berkas pertama tanpa judul kolom; urutan kolom tidak diketahui.")
                d.columns = kolom
            bagian.append(d)
        df = pd.concat(bagian, ignore_index=True)
        return df.loc[:, ~df.columns.astype(str).str.startswith("Unnamed")]
    df = pd.read_csv(p)
    return df.loc[:, ~df.columns.astype(str).str.startswith("Unnamed")]


def holm(ps):
    ps = np.asarray(ps, float); o = np.argsort(ps); m = len(ps); adj = np.empty(m); run = 0
    for r, i in enumerate(o):
        run = max(run, (m - r) * ps[i]); adj[i] = min(1, run)
    return adj


def main(src, out):
    out.mkdir(parents=True, exist_ok=True)
    log = []
    df = baca(src)
    log.append(f"baris awal: {len(df)}; kolom: {list(df.columns)}")
    df.columns = [ALIAS.get(str(c).strip().lower().replace(" ", "_"), str(c).strip().lower()) for c in df.columns]
    perlu = ["virt_type", "rtt"] + KUNCI
    hilang = [c for c in perlu if c not in df.columns]
    if hilang:
        sys.exit(f"Kolom tidak ditemukan: {hilang}. Kolom yang ada: {list(df.columns)}")

    df["virt_type"] = df["virt_type"].astype(str).str.strip().str.upper()
    n0 = len(df)
    log.append("duplikat tidak dibuang: nilai RTT/CPU yang sama pada konfigurasi yang sama adalah sampel sah (RTT dibulatkan 3 desimal)")
    n0 = len(df)
    df["rtt"] = pd.to_numeric(df["rtt"], errors="coerce")
    df = df[df["rtt"].notna() & (df["rtt"] >= 0)]; log.append(f"RTT kosong/negatif dibuang: {n0 - len(df)}")
    for c in ("cpu_hs", "cpu_hr"):
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="coerce").clip(0, 100)
    # pencilan ekstrem RTT per konfigurasi (di atas Q3 + 3 x IQR) ditandai, bukan dibuang
    k_all = KUNCI + ["virt_type"] + (["driver"] if "driver" in df else [])
    q = df.groupby(k_all)["rtt"].transform
    q1, q3 = q(lambda s: s.quantile(.25)), q(lambda s: s.quantile(.75))
    df["pencilan_rtt"] = df["rtt"] > q3 + 3 * (q3 - q1)
    log.append(f"pencilan ekstrem RTT ditandai: {int(df['pencilan_rtt'].sum())} (tidak dibuang; median/P95 tahan pencilan)")
    df.to_csv(out / "docarmo_bersih.csv", index=False, encoding="utf-8-sig")

    agg = {"rtt_median": ("rtt", "median"), "rtt_p95": ("rtt", lambda s: s.quantile(.95)),
           "rtt_rata": ("rtt", "mean"), "n_sampel": ("rtt", "size")}
    if "cpu_hs" in df: agg["cpu_hs_rata"] = ("cpu_hs", "mean")
    if "cpu_hr" in df: agg["cpu_hr_rata"] = ("cpu_hr", "mean")
    kf = df.groupby(k_all).agg(**agg).reset_index()
    kf.to_csv(out / "docarmo_konfigurasi.csv", index=False, encoding="utf-8-sig")

    # pasangan: KVM (VirtIO bila ada, jika tidak semua driver dirata-ratakan) vs Docker / LXC
    METR = [c for c in ["rtt_median", "rtt_p95", "rtt_rata", "cpu_hs_rata", "cpu_hr_rata"] if c in kf.columns]
    kvm = kf[kf["virt_type"] == "KVM"].copy()
    if "driver" in kvm and kvm["driver"].astype(str).str.upper().eq("VIRTIO").any():
        kvm = kvm[kvm["driver"].astype(str).str.upper() == "VIRTIO"]; log.append("KVM dibatasi pada driver VirtIO (paling umum)")
    kvm = kvm.groupby(KUNCI, as_index=False)[METR].mean()
    hasil, pas = [], []
    for kont in ("DOCKER", "LXC"):
        d = kf[kf["virt_type"] == kont].groupby(KUNCI, as_index=False)[METR].mean()
        m = kvm.merge(d, on=KUNCI, suffixes=("_kvm", "_kontainer"))
        m["kontainer"] = kont
        pas.append(m)
        for var in [c for c in ["rtt_median", "rtt_p95", "cpu_hs_rata", "cpu_hr_rata"] if f"{c}_kvm" in m]:
            a, b = m[f"{var}_kvm"].values, m[f"{var}_kontainer"].values
            ok = np.isfinite(a) & np.isfinite(b); a, b = a[ok], b[ok]
            if len(a) < 6: continue
            try: p = stats.wilcoxon(a, b).pvalue
            except ValueError: p = np.nan
            diff = a - b
            hasil.append(dict(kontainer=kont, variabel=var, n_pasangan=len(a),
                              median_kvm=np.median(a), median_kontainer=np.median(b),
                              rasio_median_kvm_per_kontainer=np.median(a) / np.median(b) if np.median(b) else np.nan,
                              proporsi_kvm_lebih_besar=float(np.mean(diff > 0)),
                              efek_rank_biserial=float((np.sum(diff > 0) - np.sum(diff < 0)) / max(1, np.sum(diff != 0))),
                              p_wilcoxon=p))
    uji = pd.DataFrame(hasil)
    if len(uji): uji["p_holm"] = holm(uji["p_wilcoxon"].fillna(1).values)
    pd.concat(pas).to_csv(out / "docarmo_pasangan.csv", index=False, encoding="utf-8-sig")
    uji.to_csv(out / "docarmo_uji.csv", index=False, encoding="utf-8-sig")
    log.append(f"konfigurasi: {len(kf)}; pasangan KVM-Docker: {sum(len(x) for x in pas if (x['kontainer']=='DOCKER').any())}")
    (out / "docarmo_log.txt").write_text("\n".join(log), encoding="utf-8")
    print("\n".join(log)); print("Hasil di:", out.resolve())


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('Pemakaian: python ingest_docarmo.py "path\\file.csv|zip" [folder_keluaran]')
    main(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else Path("hasil_docarmo"))
