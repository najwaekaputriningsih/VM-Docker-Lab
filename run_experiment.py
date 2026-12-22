# -*- coding: utf-8 -*-

# Pengujian otomatis VM vs Docker.

# Cara pakai (di Terminal/PowerShell, dari folder ini):
#     python run_experiment.py --dry-run     # hanya menampilkan rencana, tidak menjalankan apa pun
#     python run_experiment.py --pilot       # uji coba cepat: 1 ulangan, 30 detik per percobaan
#     python run_experiment.py               # percobaan sebenarnya (90 percobaan)

# Daya dicatat otomatis oleh skrip ini lewat pembaca bawaan Windows (typeperf, Energy Meter)
# ke data\\power_<platform>_<waktu>.csv (satu file baru tiap sesi dimulai/dilanjutkan). Tidak perlu aplikasi tambahan.
# Bila terhenti, jalankan lagi: percobaan yang sudah selesai dilewati.

import argparse
import csv
import os
import random
import subprocess
import sys
import time
import urllib.request
from datetime import datetime

import config as C

FMT = "%Y-%m-%d %H:%M:%S.%f"
HERE = os.path.dirname(os.path.abspath(__file__))


def now():
    return datetime.now().strftime(FMT)


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


# ------------------------------------------------------------ rencana acak
def make_schedule(reps, seed):
    """Dua sesi (satu per platform). Urutan sesi dan urutan percobaan di dalam sesi diacak."""
    rng = random.Random(seed)
    platforms = ["docker", "vm"]
    rng.shuffle(platforms)
    rows, rid = [], 0
    for session, plat in enumerate(platforms, 1):
        items = [(name, users, rep) for name, users in C.LOADS.items() for rep in range(1, reps + 1)]
        rng.shuffle(items)
        for name, users, rep in items:
            rid += 1
            rows.append(dict(run_id=rid, session=session, platform=plat, load=name, users=users, rep=rep))
    return rows


# ------------------------------------------------------------ kontrol platform
def run_cmd(cmd, check=True):
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def wait_http(port, timeout):
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://localhost:{port}/", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def wait_http_down(port, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(f"http://localhost:{port}/", timeout=2)
        except Exception:
            return True
        time.sleep(2)
    return False


def start_platform(plat):
    if plat == "docker":
        last = ""
        for k in range(1, 6):
            r = run_cmd(["docker", "start", C.DOCKER_CONTAINER], check=False)
            if r.returncode == 0:
                return C.DOCKER_PORT
            last = (r.stderr or r.stdout or "").strip()
            log(f"docker start gagal (coba {k}/5): {last[:300]}")
            time.sleep(15)
        raise RuntimeError("docker start gagal 5 kali. Pesan terakhir: " + last)
    run_cmd([C.VBOXMANAGE, "startvm", C.VM_NAME, "--type", "headless"])
    return C.VM_PORT


def stop_platform(plat):
    if plat == "docker":
        run_cmd(["docker", "stop", "-t", "5", C.DOCKER_CONTAINER], check=False)
        return
    run_cmd([C.VBOXMANAGE, "controlvm", C.VM_NAME, "acpipoweroff"], check=False)
    end = time.time() + 120
    while time.time() < end:
        info = run_cmd([C.VBOXMANAGE, "showvminfo", C.VM_NAME, "--machinereadable"], check=False).stdout
        if 'VMState="poweroff"' in info:
            return
        time.sleep(3)
    run_cmd([C.VBOXMANAGE, "controlvm", C.VM_NAME, "poweroff"], check=False)
    time.sleep(5)


# ------------------------------------------------------------ satu percobaan
def jmeter_cmd(port, users, duration, jtl, logfile):
    return [
        C.JMETER_BAT, "-n", "-t", os.path.join(HERE, "jmeter", "uji.jmx"),
        f"-Jthreads={users}", f"-Jrampup={C.RAMP_UP}", f"-Jduration={duration}",
        f"-Jhost=localhost", f"-Jport={port}", f"-Jthink={C.THINK_MS}",
        "-l", jtl, "-j", logfile,
    ]


def start_power_log(path):
    return subprocess.Popen(
        ["typeperf", C.POWER_COUNTER, "-si", str(C.POWER_INTERVAL), "-f", "CSV", "-o", path, "-y"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def stop_power_log(proc):
    if proc is None:
        return
    time.sleep(C.POWER_INTERVAL + 1)   # pastikan data terakhir tertulis
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except Exception:
        proc.kill()


def check_power():
    """Uji singkat: pastikan pembaca daya Windows berfungsi sebelum percobaan dimulai."""
    try:
        res = subprocess.run(["typeperf", C.POWER_COUNTER, "-sc", "2"], capture_output=True, text=True, timeout=30)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"typeperf tidak bisa dijalankan: {e}")
    nums = [ln for ln in res.stdout.splitlines() if ln.count('"') >= 4 and "PDH" not in ln]
    if res.returncode != 0 or not nums:
        raise SystemExit("Pembaca daya Windows tidak berfungsi:\n" + res.stdout + res.stderr)
    log("Pembaca daya OK: " + nums[-1])


def run_one(r, out, duration, warmup, idle, cooldown, dry):
    plat = r["platform"]
    jtl_rel = f"jtl/run_{int(r['run_id']):03d}_{plat}_{r['load']}_{r['rep']}.jtl"
    jtl = os.path.join(out, jtl_rel)
    port = C.DOCKER_PORT if plat == "docker" else C.VM_PORT
    cmd = jmeter_cmd(port, r["users"], duration, jtl, os.path.join(out, "jmeter.log"))
    log(f"Percobaan {r['run_id']}: {PLAT[plat]} | beban {r['load']} ({r['users']} pengguna) | ulangan {r['rep']}")
    if dry:
        print("   ->", " ".join(cmd))
        return None
    start_platform(plat)
    if not wait_http(port, C.READY_TIMEOUT):
        raise RuntimeError(f"Layanan di port {port} tidak siap dalam {C.READY_TIMEOUT} detik.")
    time.sleep(warmup)
    idle_start = now()
    time.sleep(idle)
    idle_end = now()
    t_start = now()
    res = subprocess.run(cmd, capture_output=True, text=True)
    t_end = now()
    stop_platform(plat)
    wait_http_down(port)
    time.sleep(cooldown)
    if res.returncode != 0:
        log(f"  PERINGATAN: JMeter keluar dengan kode {res.returncode}")
    return dict(
        run_id=r["run_id"], session=r["session"], platform=plat, load=r["load"], users=r["users"], rep=r["rep"],
        port=port, rampup=C.RAMP_UP, duration=duration, idle_start=idle_start, idle_end=idle_end,
        start=t_start, end=t_end, jtl=jtl_rel, exit_code=res.returncode,
    )


PLAT = {"docker": "Docker", "vm": "Mesin Virtual"}
FIELDS = ["run_id", "session", "platform", "load", "users", "rep", "port", "rampup", "duration",
          "idle_start", "idle_end", "start", "end", "jtl", "exit_code"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="tampilkan rencana tanpa menjalankan")
    ap.add_argument("--pilot", action="store_true", help="uji coba cepat (1 ulangan, 30 detik)")
    a = ap.parse_args()

    reps, duration = (1, 30) if a.pilot else (C.REPS, C.DURATION)
    warmup, idle, cooldown = (10, 10, 10) if a.pilot else (C.WARMUP, C.IDLE_BASELINE, C.COOLDOWN)
    out = os.path.join(HERE, C.DATA_DIR + ("_pilot" if a.pilot else ""))
    os.makedirs(os.path.join(out, "jtl"), exist_ok=True)

    sched = make_schedule(reps, C.SEED)
    with open(os.path.join(out, "schedule.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(sched[0].keys()))
        w.writeheader()
        w.writerows(sched)

    runs_path = os.path.join(out, "runs.csv")
    done = set()
    if os.path.exists(runs_path) and not a.dry_run:
        with open(runs_path, encoding="utf-8") as f:
            done = {int(r["run_id"]) for r in csv.DictReader(f)}
    per = duration + warmup + idle + cooldown + 60
    todo = [r for r in sched if r["run_id"] not in done]
    log(f"Total percobaan: {len(sched)} | tersisa: {len(todo)} | perkiraan waktu: {len(todo) * per / 3600:.1f} jam")
    if a.dry_run:
        for r in sched[: min(6, len(sched))]:
            run_one(r, out, duration, warmup, idle, cooldown, dry=True)
        log("Dry-run selesai. Lihat jadwal lengkap di " + os.path.join(out, "schedule.csv"))
        return

    if not done:
        with open(runs_path, "w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writeheader()

    if not a.dry_run:
        check_power()
    current = None
    plog = None
    for r in todo:
        if r["session"] != current:
            stop_power_log(plog)
            current = r["session"]
            if r["platform"] == "docker":
                print("\n=== SESI DOCKER ===\nPastikan: Docker Desktop menyala, VM mati.")
            else:
                print("\n=== SESI MESIN VIRTUAL ===\nPastikan: Docker Desktop DITUTUP (klik kanan ikon > Quit), "
                      "jalankan `wsl --shutdown`.")
            print("Charger tetap terpasang, jangan ubah jam Windows, jangan pakai komputer untuk hal lain.")
            input("Tekan Enter bila sudah siap... ")
            plog = start_power_log(os.path.join(out, f"power_{r['platform']}_{datetime.now():%m%d_%H%M%S}.csv"))
            time.sleep(3)
        try:
            row = run_one(r, out, duration, warmup, idle, cooldown, dry=False)
        except BaseException:
            stop_power_log(plog)
            raise
        with open(runs_path, "a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=FIELDS).writerow(row)
    stop_power_log(plog)
    log("SELESAI. Buka dashboard: python -m streamlit run app.py")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nDihentikan. Jalankan lagi untuk melanjutkan.")
        sys.exit(1)
