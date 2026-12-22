# VM-Docker Lab

Pengujian otomatis dan dashboard analisis untuk membandingkan **konsumsi energi listrik** dan **waktu tanggap** layanan web pada mesin virtual (VirtualBox) dan kontainer Docker. Proyek ini adalah produk METOPEN.

## Tampilan Dashboard

![Ringkasan](Picture/1-ringkasan.png)

![Energi](Picture/2-energi.png)

![Waktu tanggap](Picture/4-waktu-tanggap.png)

![Uji statistik](Picture/6-uji-statistik.png)

## Fitur

- Menjalankan 90 percobaan otomatis dengan urutan acak
- Mencatat daya prosesor lewat Energy Meter bawaan Windows
- Menampilkan energi, waktu tanggap, uji statistik, dan rekomendasi
- Menyediakan API dan hasil dalam bentuk Excel

## Hasil Utama

| Beban | Energi Docker | Energi VM | Selisih VM | p (Holm) | Bermakna? |
|---|---:|---:|---:|---:|:---:|
| Rendah (10 pengguna) | 0,370 Wh | 0,511 Wh | +37,9% | 0,014 | Ya |
| Sedang (50 pengguna) | 0,424 Wh | 0,496 Wh | +16,9% | 0,008 | Ya |
| Tinggi (100 pengguna) | 0,595 Wh | 0,518 Wh | -13,0% | 0,934 | Tidak |

Docker lebih hemat energi total pada beban rendah dan sedang. Rata-rata waktu tanggap tidak berbeda bermakna pada ketiga beban.

## Cara Menjalankan Dashboard

Butuh Python 3.11 atau lebih baru.

```bash
git clone https://github.com/najwaekaputriningsih/VM-Docker-Lab.git
cd VM-Docker-Lab
pip install -r requirements.txt
python -m zipfile -e data/jtl.zip data
python -m streamlit run app.py
```

Buka http://localhost:8501, lalu pilih folder `data`.

## Menjalankan Percobaan

Khusus Windows, dengan JMeter, Docker Desktop, dan VirtualBox. Sesuaikan `config.py` lebih dulu.

| Perintah | Fungsi |
|---|---|
| `python run_experiment.py --dry-run` | Melihat rencana saja |
| `python run_experiment.py --pilot` | Uji coba cepat |
| `python run_experiment.py` | Percobaan lengkap (sekitar 11 jam) |

## Menjalankan API

```bash
pip install fastapi uvicorn python-multipart openpyxl
python -m uvicorn api:app --port 8000
```

Dokumentasi API: http://localhost:8000/docs

## Batasan

- Yang diukur adalah daya prosesor, bukan daya seluruh komputer.
- JMeter berjalan di komputer yang sama dengan layanan yang diuji.
- Hasil berlaku untuk satu komputer, satu layanan web statis, dan tiga tingkat beban.
