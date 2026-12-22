# -*- coding: utf-8 -*-

# PENGATURAN VM-Docker Lab
# Ubah nilai di bawah sesuai komputermu. Hanya bagian ini yang perlu kamu sentuh.


# ---- Lokasi program (cek lewat File Explorer, sesuaikan bila berbeda) ----
JMETER_BAT = r"C:\skripsi\apache-jmeter-5.6.3\apache-jmeter-5.6.3\bin\jmeter.bat"
VBOXMANAGE = r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"

# ---- Platform Docker ----
# Nama kontainer: lihat dengan perintah  docker ps -a
DOCKER_CONTAINER = "web"
DOCKER_PORT = 8080

# ---- Platform Mesin Virtual ----
# Nama VM di VirtualBox (kolom kiri jendela VirtualBox) dan port yang sudah di-forward
VM_NAME = "vmweb"
VM_PORT = 8081

# ---- Rancangan percobaan ----
# Tingkat beban = jumlah pengguna virtual yang mengakses bersamaan
LOADS = {"rendah": 10, "sedang": 50, "tinggi": 100}
REPS = 15            # jumlah ulangan tiap kombinasi (2 platform x 3 beban x 15 = 90 data)
DURATION = 300       # lama beban per percobaan (detik)
RAMP_UP = 10         # detik untuk menaikkan pengguna dari 0 sampai penuh
THINK_MS = 500       # jeda tiap pengguna antarpermintaan (milidetik)

# ---- Waktu tunggu antartahap (detik) ----
WARMUP = 30          # setelah layanan siap, sebelum diukur
IDLE_BASELINE = 30   # lama pengukuran daya saat menganggur (garis dasar)
COOLDOWN = 30        # jeda sesudah percobaan agar suhu/daya kembali normal
READY_TIMEOUT = 240  # batas menunggu layanan siap (detik)

# ---- Pengacakan (supaya urutan percobaan tidak bias) ----
SEED = 42

# ---- Pencatat daya (bawaan Windows, tanpa aplikasi tambahan) ----
POWER_COUNTER = r"\Energy Meter(RAPL_Package0_PKG)\Power"   # satuan: miliwatt
POWER_INTERVAL = 1   # detik antarpembacaan

# ---- Folder hasil ----
DATA_DIR = "data"
