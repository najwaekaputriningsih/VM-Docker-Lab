# VM-Docker Lab

Produk skripsi: **pengujian otomatis + dashboard analisis** untuk membandingkan konsumsi energi listrik dan
waktu tanggap layanan web pada **Mesin Virtual (VirtualBox)** dan **kontainer Docker**.

Alurnya: `run_experiment.py` menjalankan 90 percobaan secara acak -> JMeter menghasilkan file `.jtl` ->
skrip mencatat daya (Windows Energy Meter) -> `app.py` (dashboard) menghitung energi, waktu tanggap, uji statistik, dan rekomendasi.

## 1. Persiapan (sekali saja)
1. Pasang Python 3.11 atau lebih baru (python.org). Centang **Add python.exe to PATH**.
2. Buka PowerShell di folder ini, lalu jalankan:
   `pip install -r requirements.txt`
3. Buka `config.py`, cocokkan:
   - `JMETER_BAT` (lokasi `jmeter.bat`), `VBOXMANAGE` (lokasi `VBoxManage.exe`)
   - `VM_NAME` (nama VM di VirtualBox), `VM_PORT` (8081)
   - `DOCKER_CONTAINER` (nama kontainer, lihat dengan `docker ps -a`), `DOCKER_PORT` (8080)
4. Pastikan Nginx di VM sudah aktif otomatis saat VM menyala, dan kontainer Docker sudah dibuat (`docker ps -a`).

## 2. Coba dashboard dulu (data simulasi)
```
python make_sample_data.py
python -m streamlit run app.py
```
Pilih folder `data_contoh`. Data ini **palsu**, hanya untuk melihat tampilan. Jangan dipakai di skripsi.

## 3. Pencatat daya (otomatis)
Daya dibaca dari **Energy Meter bawaan Windows** lewat `typeperf`. Tidak perlu memasang aplikasi apa pun.
Skrip percobaan menjalankannya sendiri dan menyimpan `data\power_docker.csv` dan `data\power_vm.csv`.
Cek manual (hasilnya angka dalam miliwatt):
`typeperf "\Energy Meter(RAPL_Package0_PKG)\Power" -sc 5`
Jangan mengubah jam komputer saat percobaan berjalan. Dashboard mencocokkan log daya dengan jam percobaan.

## 4. Menjalankan percobaan
Dari PowerShell di folder ini:

| Perintah | Fungsi |
|---|---|
| `python run_experiment.py --dry-run` | Hanya menampilkan rencana. Aman, tidak menjalankan apa pun. |
| `python run_experiment.py --pilot` | Uji coba cepat (1 ulangan, 30 detik per percobaan). Lakukan ini dulu. |
| `python run_experiment.py` | Percobaan sebenarnya (90 percobaan). |

Hal yang perlu diketahui:
- Ada **dua sesi** (Docker dan VM), urutannya diacak. Di awal tiap sesi skrip berhenti dan memberi petunjuk. Untuk sesi VM, **tutup Docker Desktop** dan jalankan `wsl --shutdown` dulu.
- Tiap percobaan: layanan dinyalakan, menunggu siap, pemanasan, pengukuran daya idle (garis dasar), beban JMeter, layanan dimatikan, pendinginan.
- Bila terhenti (komputer mati, Ctrl+C), jalankan lagi perintah yang sama. Percobaan yang sudah selesai dilewati.
- Waktu: dengan `DURATION = 300` kira-kira 11 jam untuk 90 percobaan. Untuk lebih singkat turunkan `DURATION` di `config.py` (mis. 120, sekitar 6 jam). Jangan ubah di tengah percobaan.
- Selama percobaan, jangan memakai komputer untuk hal lain (tutup browser dan aplikasi berat), dan sambungkan charger.

## 5. Melihat hasil
```
python -m streamlit run app.py
```
Pilih folder `data`. Tab yang tersedia: Ringkasan, Energi, Waktu tanggap, Uji statistik, Rekomendasi, Data (bisa diunduh CSV).
Tanpa dashboard: `python analyze.py data data\power_docker.csv data\power_vm.csv`

## 6. Cara kerja perhitungan
- **Energi (Wh)** = integral daya paket prosesor terhadap waktu selama beban (aturan trapesium) / 3600.
- **Energi bersih** = (daya rata-rata saat beban - daya idle) x durasi / 3600.
- **Waktu tanggap** dari kolom `elapsed` file JMeter (detik ramp-up dibuang): rata-rata, median, persentil ke-95.
- **Uji statistik** per tingkat beban: Shapiro-Wilk, Levene, lalu uji t Welch (bila normal) atau Mann-Whitney U; ukuran efek (Cohen d atau rank-biserial); koreksi Holm-Bonferroni.
- **Rekomendasi** dibuat dengan aturan sederhana dari hasil uji.

## 7. Batasan yang harus ditulis di skripsi
- Yang terukur adalah **daya paket prosesor** (Energy Meter/RAPL), bukan daya seluruh komputer.
- JMeter berjalan di komputer yang sama dengan layanan yang diuji.
- Docker Desktop dan VirtualBox tidak dijalankan bersamaan, jadi dua sesi terpisah waktu. Urutan percobaan diacak di dalam sesi, bukan antarsesi.
- Berlaku untuk satu komputer, satu layanan web statis, dan tiga tingkat beban.
- Keamanan dan keterpisahan VM tidak dinilai.

## 8. Masalah umum
- **"Pembaca daya Windows tidak berfungsi"**: jalankan perintah typeperf di bagian 3 secara manual. Bila gagal, komputer tidak menyediakan Energy Meter.
- **"percobaan tidak punya data daya"**: pencatatan daya terhenti atau jam komputer diubah saat percobaan.
- **Layanan tidak siap**: cek `localhost:8080` (Docker) dan `localhost:8081` (VM) di browser, dan port forwarding VirtualBox.
- **JMeter tidak ditemukan**: perbaiki `JMETER_BAT` di `config.py`.

## API, data eksternal, dan keluaran Excel
Semua data mentah (JMeter .jtl, log daya, dan CSV dari sumber lain seperti Kaggle) diolah lewat `pipeline.py`:
pembersihan -> ringkasan -> uji statistik -> Excel. Jalankan API:

    pip install -r requirements.txt
    uvicorn api:app --port 8000

Buka http://localhost:8000/docs lalu coba:
- `POST /proses/percobaan`  (folder = data) : olah 90 percobaan, hasil JSON
- `POST /proses/eksternal`  (unggah CSV mentah, kolom_nilai, kolom_kelompok) : bersihkan + ringkas + uji
- `POST /excel` : unduh `hasil_penelitian.xlsx` (percobaan sendiri + data eksternal)
- `POST /excel/gabungan` : unduh `hasil_penelitian_gabungan.xlsx`, berisi sheet `Data_Final` (satu tabel akhir dari data utama dan dua dataset sekunder) beserta sheet pendukung. Jalankan `ingest_docarmo.py` dan `ingest_andringa.py` lebih dulu.

Data eksternal diperlakukan sebagai data pendukung/pembanding, tidak digabung dengan 90 percobaan.
