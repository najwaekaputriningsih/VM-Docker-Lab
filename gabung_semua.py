# gabung_semua.py - Menggabungkan HASIL OLAHAN data utama (90 percobaan) dan data sekunder
# menjadi satu berkas Excel akhir.

# Yang digabung adalah hasil olahan (ringkasan, uji, tabel bersih), BUKAN baris data mentah antar-sumber:
# tiap sumber diolah dengan alurnya sendiri, lalu disatukan dalam satu tabel terpadu dan satu tabel
# perbandingan arah efek.

# Pemakaian (di folder vmdocker-lab):
#     python gabung_semua.py --primer data --docarmo hasil_docarmo --andringa hasil_andringa --keluar hasil_penelitian_gabungan.xlsx

#   --primer    folder data percobaan utama (berisi runs.csv, power_*.csv, jtl) - diolah ulang oleh pipeline.py;
#               atau folder berisi hasil_percobaan.csv dan hasil_uji_statistik.csv
#   --docarmo   folder keluaran ingest_docarmo.py (opsional)
#   --andringa  folder keluaran ingest_andringa.py (opsional)
# Sumber yang tidak diberikan/tidak ditemukan dilewati dengan catatan di sheet Ringkasan.

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

URUT_BEBAN = ["rendah", "sedang", "tinggi"]
NAMA_PLAT = {"docker": "Docker", "vm": "Mesin virtual"}


# ----------------------------------------------------------------- pembacaan
def muat_primer(folder):
    f = Path(folder)
    hp, hu = f / "hasil_percobaan.csv", f / "hasil_uji_statistik.csv"
    if hp.exists() and hu.exists():
        return pd.read_csv(hp), pd.read_csv(hu), f"dibaca dari {hp.name} dan {hu.name}"
    import pipeline  # olah ulang dari data mentah
    r = pipeline.process_experiment(str(f))
    return pd.DataFrame(r["runs"]), pd.DataFrame(r["tests"]), "diolah ulang dari data mentah oleh pipeline.py"


def muat_csv(folder, nama):
    p = Path(folder) / nama if folder else None
    return pd.read_csv(p) if p is not None and p.exists() else None


# ----------------------------------------------------------------- olahan per sumber
def ringkas_primer(h):
    h = h.copy()
    h["Platform"] = h["platform"].map(NAMA_PLAT).fillna(h["platform"])
    m = {"energi_wh": "Energi (Wh)", "daya_rata_w": "Daya rata-rata (W)", "rt_mean_ms": "Waktu tanggap rata-rata (ms)",
         "rt_p95_ms": "Persentil ke-95 (ms)", "throughput_rps": "Laju permintaan (per detik)"}
    g = h.groupby(["load", "Platform"])
    out = g.size().rename("n").to_frame()
    for k, v in m.items():
        out[v + " rerata"] = g[k].mean()
        out[v + " SD"] = g[k].std()
    out = out.reset_index()
    out["urut"] = out["load"].map({b: i for i, b in enumerate(URUT_BEBAN)})
    return out.sort_values(["urut", "Platform"]).drop(columns="urut").rename(columns={"load": "Beban"})


def terpadu(h, docarmo_k, andringa_r):
    """Satu tabel panjang: sumber, kelompok, tingkat beban, metrik, rerata/median, SD, n."""
    baris = []
    m = {"energi_wh": ("Energi", "Wh"), "daya_rata_w": ("Daya rata-rata", "W"),
         "rt_mean_ms": ("Waktu tanggap rata-rata", "ms"), "rt_p95_ms": ("Persentil ke-95 waktu tanggap", "ms"),
         "throughput_rps": ("Laju permintaan", "per detik")}
    for (plat, load), d in h.groupby(["platform", "load"]):
        for k, (nm, sat) in m.items():
            baris.append(["Primer: 90 percobaan", "Primer", NAMA_PLAT.get(plat, plat), load, nm, sat,
                          d[k].mean(), d[k].std(), len(d)])
    if docarmo_k is not None:
        d0 = docarmo_k.copy()
        d0["virt_type"] = d0["virt_type"].astype(str).str.upper()
        d0 = d0[(d0["virt_type"] != "KVM") | (d0.get("driver", "").astype(str).str.upper() == "VIRTIO")]
        nm = {"KVM": "Mesin virtual (KVM, VirtIO)", "DOCKER": "Docker", "LXC": "LXC"}
        for (vt, lt), d in d0.groupby(["virt_type", "load_type"]):
            for k, (n2, sat) in {"rtt_median": ("RTT median", "satuan dataset"), "rtt_p95": ("RTT persentil ke-95", "satuan dataset"),
                                 "cpu_hr_rata": ("CPU sisi penerima", "%")}.items():
                if k in d:
                    baris.append(["Sekunder 1: do Carmo (Zenodo)", "Sekunder", nm.get(vt, vt), "beban " + str(lt), n2, sat,
                                  d[k].mean(), d[k].std(), len(d)])
    if andringa_r is not None:
        for _, r in andringa_r.iterrows():
            for k, (n2, sat) in {"daya_rapl_w": ("Daya paket (RAPL)", "W"), "resp_rata_ms": ("Waktu tanggap rata-rata", "ms"),
                                 "resp_p95_ms": ("Persentil ke-95 waktu tanggap", "ms")}.items():
                if f"{k}_mean" in r and pd.notna(r[f"{k}_mean"]):
                    baris.append(["Sekunder 2: Andringa (Zenodo)", "Sekunder", f"pola {r['pola_beban']}",
                                  (f"{r['level_beban']} pengguna" if str(r['level_beban']).isdigit() else str(r['level_beban'])), n2, sat, r[f"{k}_mean"], r.get(f"{k}_std", np.nan),
                                  r.get(f"{k}_count", np.nan)])
    return pd.DataFrame(baris, columns=["Sumber", "Jenis", "Kelompok", "Tingkat beban", "Metrik", "Satuan",
                                        "Rerata/median", "SD antar-unit", "n unit"])


def arah_efek(uji_p, docarmo_u, andringa_u):
    r = []
    ket = {"energi_wh": "Energi (Wh)", "rt_mean_ms": "Waktu tanggap rata-rata", "rt_p95_ms": "Persentil ke-95 waktu tanggap"}
    for _, x in uji_p[uji_p["metrik"].isin(ket)].iterrows():
        p = x["p_holm"] if pd.notna(x.get("p_holm")) else x["p"]
        pk = "p (Holm)" if pd.notna(x.get("p_holm")) else "p (tanpa Holm)"
        sig = p < 0.05
        arah = ("Docker lebih rendah" if x["selisih_pct"] > 0 else "Mesin virtual lebih rendah") if sig else "Tidak berbeda bermakna"
        r.append(["Primer: 90 percobaan", ket[x["metrik"]], f"VM vs Docker, beban {x['beban']}", f"{x['selisih_pct']:+.1f}% (VM terhadap Docker)",
                  x["uji"], pk, p, x["efek"], arah, "15 ulangan per platform"])
    if docarmo_u is not None:
        k2 = {"rtt_median": "RTT median", "rtt_p95": "RTT persentil ke-95", "cpu_hr_rata": "CPU sisi penerima"}
        for _, x in docarmo_u[docarmo_u["variabel"].isin(k2)].iterrows():
            sig = x["p_holm"] < 0.05
            arah = ("Kontainer lebih rendah" if x["rasio_median_kvm_per_kontainer"] > 1 else "KVM lebih rendah") if sig else "Tidak berbeda bermakna"
            r.append(["Sekunder 1: do Carmo", k2[x["variabel"]], f"KVM vs {x['kontainer']}", f"rasio {x['rasio_median_kvm_per_kontainer']:.2f} (KVM/kontainer)",
                      "Wilcoxon berpasangan", "p (Holm)", x["p_holm"], x["efek_rank_biserial"], arah, f"{int(x['n_pasangan'])} pasangan konfigurasi"])
    if andringa_u is not None:
        for _, x in andringa_u.iterrows():
            if str(x["uji"]).startswith("Spearman"):
                sig = x["p"] < 0.05
                arah = ("Naik seiring beban" if x["statistik"] > 0 else "Turun seiring beban") if sig else "Tidak berbeda bermakna"
                r.append(["Sekunder 2: Andringa", x["variabel"], f"pola {x['pola_beban']}, pengguna vs variabel", f"rho = {x['statistik']:.2f}",
                          "Spearman", "p", x["p"], x["statistik"], arah, f"{int(x['n'])} percobaan; {x['uji']}"])
    return pd.DataFrame(r, columns=["Sumber", "Ukuran", "Perbandingan", "Selisih / rasio", "Uji", "Jenis p", "p", "Efek", "Arah", "Catatan"])


# ----------------------------------------------------------------- Excel
def tulis_excel(path, sheets, grafik):
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.styles import Alignment, Font, PatternFill
    with pd.ExcelWriter(path, engine="openpyxl") as w:
        for nm, df in sheets.items():
            df.to_excel(w, sheet_name=nm[:31], index=False)
        wb = w.book
        for ws in wb.worksheets:
            for c in ws[1]:
                c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F3864")
                c.alignment = Alignment(wrap_text=True, vertical="center")
            ws.freeze_panes = "A2"
            for col in ws.columns:
                n = max((len(str(c.value)) if c.value is not None else 0) for c in list(col)[:200])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, n + 2), 60)
            for row in ws.iter_rows(min_row=2):
                for c in row:
                    if isinstance(c.value, float):
                        c.number_format = "0.0000" if abs(c.value) < 100 else "#,##0.0"
        if grafik:
            ws = wb.create_sheet("Grafik")
            r0 = 1
            for judul, df, tipe, ytitle in grafik:
                ws.cell(r0, 1, judul).font = Font(bold=True)
                for j, c in enumerate(df.columns):
                    ws.cell(r0 + 1, 1 + j, c).font = Font(bold=True)
                for i, row in enumerate(df.itertuples(index=False)):
                    for j, v in enumerate(row):
                        ws.cell(r0 + 2 + i, 1 + j, v if not isinstance(v, (np.floating,)) else float(v))
                ch = LineChart() if tipe == "line" else BarChart()
                ch.title = judul; ch.y_axis.title = ytitle; ch.height = 7.5; ch.width = 16
                data = Reference(ws, min_col=2, max_col=1 + len(df.columns) - 1, min_row=r0 + 1, max_row=r0 + 1 + len(df))
                cats = Reference(ws, min_col=1, min_row=r0 + 2, max_row=r0 + 1 + len(df))
                ch.add_data(data, titles_from_data=True); ch.set_categories(cats)
                ws.add_chart(ch, f"{chr(65 + len(df.columns) + 1)}{r0}")
                r0 += max(len(df) + 4, 17)


def data_final(h, dk, ab):
    """SATU tabel final: satu baris per unit pengamatan dari semua sumber, kolom seragam.
    Sel kosong = ukuran itu tidak diukur oleh sumber tersebut (bukan data hilang)."""
    P = pd.DataFrame({"sumber": "Primer (90 percobaan)", "jenis": "Primer",
                      "teknologi": h["platform"].map(NAMA_PLAT), "beban": h["load"], "tingkat_beban": h["users"].astype(str) + " pengguna virtual",
                      "ulangan": h["rep"], "daya_rata_w": h["daya_rata_w"], "energi_wh": h["energi_wh"],
                      "waktu_tanggap_rata_ms": h["rt_mean_ms"], "waktu_tanggap_p95_ms": h["rt_p95_ms"],
                      "laju_permintaan_per_s": h["throughput_rps"], "tingkat_gagal_pct": h["error_rate"] * 100})
    parts = [P]
    if dk is not None:
        nm = {"KVM": "KVM (mesin virtual)", "DOCKER": "Docker", "LXC": "LXC"}
        parts.append(pd.DataFrame({"sumber": "Sekunder 1: do Carmo", "jenis": "Sekunder",
                      "teknologi": dk["virt_type"].astype(str).str.upper().map(nm), "beban": dk["load_type"].astype(str),
                      "tingkat_beban": "VM latar " + dk["vm_number"].astype(str), "ulangan": np.nan,
                      "rtt_median": dk["rtt_median"], "rtt_p95": dk["rtt_p95"], "cpu_penerima_pct": dk.get("cpu_hr_rata"),
                      "n_sampel_asal": dk["n_sampel"]}))
    if ab is not None:
        a = ab[ab["valid_energi"] | ab["valid_respons"]]
        parts.append(pd.DataFrame({"sumber": "Sekunder 2: Andringa", "jenis": "Sekunder",
                      "teknologi": "Kubernetes pada VM (OpenStack, 6 mesin fisik)", "beban": a["pola_beban"],
                      "tingkat_beban": a["level_beban"].astype(str) + np.where(a["level_beban"].astype(str).str.isdigit(), " pengguna", ""),
                      "ulangan": a["putaran"], "daya_rata_w": a["daya_rapl_w"], "energi_wh": a["energi_rapl_wh"],
                      "waktu_tanggap_rata_ms": a["resp_rata_ms"], "waktu_tanggap_p95_ms": a["resp_p95_ms"],
                      "laju_permintaan_per_s": a["rps"], "tingkat_gagal_pct": a["tingkat_gagal_pct"]}))
    f = pd.concat(parts, ignore_index=True)
    kol = ["sumber", "jenis", "teknologi", "beban", "tingkat_beban", "ulangan", "daya_rata_w", "energi_wh",
           "waktu_tanggap_rata_ms", "waktu_tanggap_p95_ms", "laju_permintaan_per_s", "tingkat_gagal_pct",
           "rtt_median", "rtt_p95", "cpu_penerima_pct", "n_sampel_asal"]
    f = f.reindex(columns=kol)
    f.insert(0, "no", range(1, len(f) + 1))
    return f


def jalankan(primer, docarmo, andringa, keluar):
    h, up, cat_p = muat_primer(primer)
    dk, dp, du = (muat_csv(docarmo, n) for n in ("docarmo_konfigurasi.csv", "docarmo_pasangan.csv", "docarmo_uji.csv"))
    ar, au, ab = (muat_csv(andringa, n) for n in ("andringa_ringkasan.csv", "andringa_uji.csv", "andringa_bersih.csv"))
    ring = pd.DataFrame([
        ["Primer: 90 percobaan", "Ada", f"{len(h)} percobaan; {cat_p}", "Data utama; semua tabel hasil memakai sumber ini sebagai acuan"],
        ["Sekunder 1: do Carmo (Zenodo, 2022)", "Ada" if du is not None else "TIDAK ADA", "KVM vs LXC vs Docker; RTT dan CPU; dirangkum per konfigurasi" if du is not None else "folder --docarmo tidak ditemukan", "Pembanding arah selisih VM dengan kontainer (latensi)"],
        ["Sekunder 2: Andringa (Zenodo, v4)", "Ada" if au is not None else "TIDAK ADA", f"{len(ab)} percobaan" if ab is not None else "folder --andringa tidak ditemukan; jalankan ingest_andringa.py", "Pembanding hubungan beban dengan energi"],
        ["DATA FINAL", "Ada", "Sheet Data_Final: satu tabel, satu baris per unit pengamatan (percobaan atau konfigurasi) dari semua sumber, dengan kolom sumber.", "Keluaran akhir yang dipakai"],
        ["Catatan metode", "", "Sumber diolah terpisah dengan alurnya sendiri lalu disatukan pada tingkat hasil olahan (sheet Data_Terpadu dan Perbandingan_Arah). Baris mentah tidak digabung karena perangkat keras, beban, dan cara ukur berbeda.", ""],
    ], columns=["Sumber", "Status", "Isi", "Peran"])
    sheets = {"Ringkasan": ring, "Data_Final": data_final(h, dk, ab), "Data_Terpadu": terpadu(h, dk, ar), "Perbandingan_Arah": arah_efek(up, du, au),
              "Primer_Hasil": h, "Primer_Ringkasan": ringkas_primer(h), "Primer_Uji": up}
    if du is not None: sheets.update({"DoCarmo_Uji": du, "DoCarmo_Pasangan": dp, "DoCarmo_Konfigurasi": dk})
    if au is not None: sheets.update({"Andringa_Ringkasan": ar, "Andringa_Uji": au, "Andringa_Bersih": ab})
    # data grafik
    g1 = h.assign(Platform=h["platform"].map(NAMA_PLAT)).pivot_table(index="load", columns="Platform", values="energi_wh", aggfunc="mean").reindex(URUT_BEBAN).reset_index().rename(columns={"load": "Beban"})
    g2 = h.assign(Platform=h["platform"].map(NAMA_PLAT)).pivot_table(index="load", columns="Platform", values="rt_p95_ms", aggfunc="mean").reindex(URUT_BEBAN).reset_index().rename(columns={"load": "Beban"})
    grafik = [("Energi rata-rata per beban (Wh), data primer", g1, "bar", "Wh"),
              ("Persentil ke-95 waktu tanggap (ms), data primer", g2, "bar", "ms")]
    if dp is not None:
        d = dp[dp["kontainer"] == "DOCKER"].groupby("vm_number")[["rtt_median_kvm", "rtt_median_kontainer"]].median().reset_index()
        d.columns = ["Jumlah VM latar", "KVM", "Docker"]; d["Jumlah VM latar"] = d["Jumlah VM latar"].astype(str)
        grafik.append(("RTT median KVM vs Docker menurut jumlah VM latar (do Carmo)", d, "line", "RTT (satuan dataset)"))
    if ar is not None:
        a = ar[ar["pengguna"].notna()][["pengguna", "daya_rapl_w_mean"]].rename(columns={"daya_rapl_w_mean": "Daya paket (W), pola constant"})
        a["pengguna"] = a["pengguna"].astype(int).astype(str)
        grafik.append(("Daya paket rata-rata menurut jumlah pengguna (Andringa, pola constant)", a, "line", "W"))
    tulis_excel(keluar, sheets, grafik)
    print("Selesai ->", Path(keluar).resolve())
    for k, v in sheets.items():
        print(f"  {k:22s} {len(v):6d} baris")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--primer", default="data")
    ap.add_argument("--docarmo", default="hasil_docarmo")
    ap.add_argument("--andringa", default="hasil_andringa")
    ap.add_argument("--keluar", default="hasil_penelitian_gabungan.xlsx")
    a = ap.parse_args()
    jalankan(a.primer, a.docarmo, a.andringa, a.keluar)
