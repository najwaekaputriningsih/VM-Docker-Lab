# -*- coding: utf-8 -*-
# Melihat isi ZIP dataset TANPA mengekstrak semuanya, lalu menulis ringkasan kecil ke ringkasan_zip.txt.
# Pemakaian:  python lihat_zip.py  lokasi\\dataset.zip
import json, sys, zipfile, collections

if len(sys.argv) < 2:
    sys.exit("Pemakaian: python lihat_zip.py lokasi\\dataset.zip")
z = zipfile.ZipFile(sys.argv[1])
infos = [i for i in z.infolist() if not i.is_dir()]
out = []
out.append(f"Jumlah berkas: {len(infos)}")
ext = collections.Counter(i.filename.rsplit('.', 1)[-1].lower() if '.' in i.filename else '(tanpa)' for i in infos)
out.append("Jenis berkas: " + ", ".join(f"{k}={v}" for k, v in ext.most_common()))
out.append("\n== 60 berkas pertama (nama | ukuran byte) ==")
for i in infos[:60]:
    out.append(f"{i.filename} | {i.file_size}")
tops = collections.Counter("/".join(i.filename.split("/")[:2]) for i in infos)
out.append("\n== Folder tingkat atas (jumlah berkas) ==")
for k, v in tops.most_common(40):
    out.append(f"{k} | {v}")

def shape(o, d=0):
    if d > 3: return "..."
    if isinstance(o, dict): return {k: shape(v, d + 1) for k, v in list(o.items())[:8]}
    if isinstance(o, list): return [shape(o[0], d + 1)] if o else []
    return repr(o)[:60]

out.append("\n== Contoh isi (maks. 3 berkas JSON, 2 CSV/teks) ==")
nj = nc = 0
for i in infos:
    n = i.filename.lower()
    if n.endswith(".json") and nj < 3 and i.file_size < 50_000_000:
        nj += 1
        try:
            data = json.loads(z.read(i).decode("utf-8", "replace"))
            out.append(f"\n--- {i.filename} ({i.file_size} byte) ---\n" + json.dumps(shape(data), indent=1)[:1800])
        except Exception as e:
            out.append(f"\n--- {i.filename}: gagal dibaca ({e})")
    elif (n.endswith(".csv") or n.endswith(".txt")) and nc < 2:
        nc += 1
        txt = z.read(i)[:1500].decode("utf-8", "replace")
        out.append(f"\n--- {i.filename} ({i.file_size} byte), awal berkas ---\n{txt}")
open("ringkasan_zip.txt", "w", encoding="utf-8").write("\n".join(out))
print("Selesai. Kirim berkas ringkasan_zip.txt ke Claude.")
