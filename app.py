# -*- coding: utf-8 -*-

# Dashboard VM-Docker Lab.  Jalankan:  streamlit run app.py
# Membaca hasil percobaan (runs.csv, file .jtl, log daya) lalu menampilkan energi,
# waktu tanggap, uji statistik, dan rekomendasi platform.

import glob
import io
import os

import pandas as pd
import plotly.express as px
import streamlit as st

import analysis as A

HERE = os.path.dirname(os.path.abspath(__file__))
COLORS = {"Docker": "#2563eb", "Mesin Virtual": "#ea580c"}

st.set_page_config(page_title="VM-Docker Lab", page_icon="📊", layout="wide")
st.title("VM-Docker Lab")
st.caption("Perbandingan konsumsi energi listrik dan waktu tanggap layanan web: mesin virtual vs kontainer Docker")

# ------------------------------------------------------------------ sumber data
with st.sidebar:
    st.header("Sumber data")
    mode = st.radio("Ambil data dari", ["Folder hasil percobaan", "Unggah file"], index=0)
    runs_df = None
    hw_buf = None
    jtl_loader = None
    simulated = False

    if mode == "Folder hasil percobaan":
        dirs = [d for d in ("data", "data_pilot", "data_contoh") if os.path.exists(os.path.join(HERE, d, "runs.csv"))]
        if not dirs:
            st.warning("Belum ada folder hasil. Jalankan percobaan dulu, atau buat data contoh: `python make_sample_data.py`.")
        else:
            d = st.selectbox("Folder", dirs)
            base = os.path.join(HERE, d)
            simulated = d == "data_contoh"
            runs_df = A.read_runs(os.path.join(base, "runs.csv"))
            hw_files = sorted(sorted(set(glob.glob(os.path.join(base, "power*.csv")) + glob.glob(os.path.join(base, "hwinfo*.csv")))))
            if hw_files:
                hw_sel = st.multiselect("Log daya (boleh lebih dari satu)", hw_files, default=hw_files,
                                        format_func=os.path.basename)
                hw_buf = hw_sel or None
            else:
                up = st.file_uploader("Unggah log daya (.csv)", type="csv")
                hw_buf = io.BytesIO(up.getvalue()) if up else None
            jtl_loader = lambda rel, base=base: os.path.join(base, rel)
    else:
        f_runs = st.file_uploader("runs.csv", type="csv")
        f_hw = st.file_uploader("Log daya (.csv) - boleh banyak", type="csv", accept_multiple_files=True)
        f_jtl = st.file_uploader("File JMeter (.jtl) - boleh banyak", type=["jtl", "csv"], accept_multiple_files=True)
        if f_runs and f_hw and f_jtl:
            tmp = f_runs.getvalue()
            runs_df = A.read_runs(io.BytesIO(tmp))
            hw_buf = [io.BytesIO(f.getvalue()) for f in f_hw]
            store = {os.path.basename(f.name): f.getvalue() for f in f_jtl}
            jtl_loader = lambda rel, store=store: io.BytesIO(store[os.path.basename(rel)])
    alpha = st.number_input("Taraf signifikansi (alfa)", 0.001, 0.2, 0.05, 0.005, format="%.3f")

if runs_df is None or hw_buf is None or jtl_loader is None:
    st.info("Pilih sumber data di panel kiri. Dashboard butuh: **runs.csv**, **log daya**, dan **file .jtl** hasil JMeter.")
    st.stop()

if simulated:
    st.error("DATA SIMULASI: ini data palsu untuk mencoba dashboard. Jangan dipakai sebagai hasil skripsi.")

try:
    power, pcol = A.read_hwinfo(hw_buf)
except Exception as e:  # noqa: BLE001
    st.error(f"Log daya tidak bisa dibaca: {e}")
    st.stop()

df = A.build_run_table(runs_df, power, jtl_loader)
df["Platform"] = df["platform"].map(A.PLATFORM_LABEL)
order_load = list(dict.fromkeys(df.sort_values("users")["load"]))
res = A.compare(df, alpha)

miss = df["energi_wh"].isna().sum()
if miss:
    st.warning(f"{miss} percobaan tidak punya data daya yang cukup (jendela waktu tidak cocok dengan log daya). "
               "Periksa bahwa pencatatan daya aktif selama percobaan dan jam komputer tidak diubah.")
st.caption(f"Kolom daya dipakai: **{pcol}** | percobaan terbaca: **{len(df)}**")

tabs = st.tabs(["Ringkasan", "Energi", "Waktu tanggap", "Uji statistik", "Rekomendasi", "Data"])


def grouped(metric):
    g = df.groupby(["load", "Platform"])[metric].agg(["mean", "std", "count"]).reset_index()
    g["load"] = pd.Categorical(g["load"], order_load, ordered=True)
    return g.sort_values("load")


with tabs[0]:
    st.subheader("Ringkasan per tingkat beban")
    for load in order_load:
        d = df[df["load"] == load]
        c = st.columns(4)
        c[0].markdown(f"**Beban {load}**  \n{int(d['users'].iloc[0])} pengguna")
        for plat, lbl in A.PLATFORM_LABEL.items():
            x = d[d["platform"] == plat]
            c_idx = 1 if plat == "docker" else 2
            c[c_idx].metric(f"{lbl} - energi", f"{x['energi_wh'].mean():.3f} Wh",
                            help=f"waktu tanggap rata-rata {x['rt_mean_ms'].mean():.1f} ms | n = {len(x)}")
        e_d = d[d.platform == "docker"]["energi_wh"].mean()
        e_v = d[d.platform == "vm"]["energi_wh"].mean()
        if e_d and e_d == e_d:
            c[3].metric("Selisih energi (VM terhadap Docker)", f"{(e_v - e_d) / e_d * 100:+.1f}%")
    st.dataframe(df.groupby(["load", "Platform"])[["energi_wh", "daya_rata_w", "rt_mean_ms", "rt_p95_ms",
                                                    "throughput_rps", "error_rate"]].mean().round(3))

with tabs[1]:
    st.subheader("Konsumsi energi")
    g = grouped("energi_wh")
    fig = px.bar(g, x="load", y="mean", color="Platform", barmode="group", error_y="std",
                 color_discrete_map=COLORS, labels={"mean": "Energi rata-rata (Wh)", "load": "Tingkat beban"})
    st.plotly_chart(fig, width="stretch")
    fig2 = px.box(df, x="load", y="energi_wh", color="Platform", points="all", color_discrete_map=COLORS,
                  category_orders={"load": order_load}, labels={"energi_wh": "Energi per percobaan (Wh)", "load": "Tingkat beban"})
    st.plotly_chart(fig2, width="stretch")
    st.caption("Energi = integral daya paket prosesor terhadap waktu selama beban (Wh). "
               "Daya hanya mewakili prosesor, bukan seluruh komputer.")

with tabs[2]:
    st.subheader("Waktu tanggap")
    sel = st.radio("Ukuran", ["rt_mean_ms", "rt_median_ms", "rt_p95_ms"],
                   format_func=lambda k: {"rt_mean_ms": "Rata-rata", "rt_median_ms": "Median", "rt_p95_ms": "Persentil ke-95"}[k],
                   horizontal=True)
    fig = px.box(df, x="load", y=sel, color="Platform", points="all", color_discrete_map=COLORS,
                 category_orders={"load": order_load}, labels={sel: "Waktu tanggap (ms)", "load": "Tingkat beban"})
    st.plotly_chart(fig, width="stretch")
    t = df.groupby(["load", "Platform"])[["throughput_rps", "error_rate"]].mean().round(4)
    st.dataframe(t)

with tabs[3]:
    st.subheader("Uji statistik (VM dibanding Docker)")
    if "p" not in res.columns:
        st.info("Butuh minimal 3 ulangan per kelompok.")
    else:
        show = res.copy()
        show["metrik"] = show["metrik"].map(A.METRICS)
        st.dataframe(show.round(4), width="stretch")
        st.markdown(
            "- **Pemilihan uji:** jika Shapiro-Wilk kedua kelompok p > alfa, dipakai **uji t Welch**; selain itu **Mann-Whitney U**.\n"
            "- **Ukuran efek:** Cohen d (uji t) atau rank-biserial (Mann-Whitney).\n"
            "- **Koreksi Holm-Bonferroni** diterapkan pada keluarga uji energi dan waktu tanggap rata-rata di semua tingkat beban.\n"
            "- **selisih_pct** = (rata-rata VM - rata-rata Docker) / rata-rata Docker x 100. Positif berarti VM lebih tinggi."
        )

with tabs[4]:
    st.subheader("Rekomendasi berbasis data")
    for line in A.recommend(res, alpha):
        st.markdown("- " + line)
    st.caption("Rekomendasi dibuat dari aturan sederhana atas hasil uji, hanya berlaku untuk konfigurasi yang diuji. "
               "Aspek keamanan dan keterpisahan VM tidak dinilai.")

with tabs[5]:
    st.subheader("Tabel hasil per percobaan")
    st.dataframe(df.drop(columns=["Platform"]).round(4), width="stretch")
    st.download_button("Unduh tabel percobaan (CSV)", df.drop(columns=["Platform"]).to_csv(index=False).encode("utf-8"),
                       "hasil_percobaan.csv", "text/csv")
    if "p" in res.columns:
        st.download_button("Unduh hasil uji statistik (CSV)", res.to_csv(index=False).encode("utf-8"),
                           "hasil_uji_statistik.csv", "text/csv")
