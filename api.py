# -*- coding: utf-8 -*-
"""API pengolahan VM-Docker Lab.  Jalankan:  uvicorn api:app --port 8000
Dokumentasi interaktif: http://localhost:8000/docs"""
import io

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

import pipeline as P

app = FastAPI(title="VM-Docker Lab API", version="1.0")


def _df(d):
    return d.where(d.notna(), None).to_dict(orient="records")


@app.get("/")
def root():
    return {"layanan": "VM-Docker Lab API", "docs": "/docs"}


@app.post("/proses/percobaan")
def proses_percobaan(folder: str = Form("data"), alpha: float = Form(0.05)):
    """Mengolah data mentah percobaan (runs.csv, .jtl, log daya) dalam satu folder."""
    try:
        r = P.process_experiment(folder, alpha)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return {"pengolahan": _df(r["log"]), "percobaan": _df(r["runs"]), "uji": _df(r["tests"]), "rekomendasi": r["recommendation"]}


@app.post("/proses/eksternal")
async def proses_eksternal(file: UploadFile = File(...), kolom_nilai: str = Form(...),
                           kolom_kelompok: str = Form(""), alpha: float = Form(0.05)):
    """Mengolah CSV mentah dari sumber lain (mis. Kaggle): bersihkan, ringkas, uji."""
    try:
        raw = P.read_csv_bytes(await file.read())
        clean, log = P.clean_external(raw, kolom_nilai, kolom_kelompok or None)
        a = P.analyze_external(clean, kolom_nilai, kolom_kelompok or None, alpha)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return {"pembersihan": _df(log), "ringkasan": _df(a["summary"]), "uji": _df(a["tests"])}


@app.post("/excel")
async def excel(folder: str = Form("data"), file: UploadFile | None = File(None),
                kolom_nilai: str = Form(""), kolom_kelompok: str = Form(""), alpha: float = Form(0.05)):
    """Menghasilkan hasil_penelitian.xlsx (percobaan sendiri + data eksternal bila diunggah)."""
    try:
        exp = P.process_experiment(folder, alpha)
        ext = None
        if file is not None and kolom_nilai:
            raw = P.read_csv_bytes(await file.read())
            clean, log = P.clean_external(raw, kolom_nilai, kolom_kelompok or None)
            ext = P.analyze_external(clean, kolom_nilai, kolom_kelompok or None, alpha); ext["log"] = log; ext["clean"] = clean
        data = P.build_excel(exp, ext)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=hasil_penelitian.xlsx"})


@app.post("/excel/gabungan")
def excel_gabungan(primer: str = Form("data"), docarmo: str = Form("hasil_docarmo"), andringa: str = Form("hasil_andringa")):
    """Excel final: data utama (90 percobaan) + dua dataset sekunder yang sudah diolah dari data mentah
    (jalankan ingest_docarmo.py dan ingest_andringa.py lebih dulu). Isi: sheet Data_Final dan sheet pendukung."""
    import tempfile
    from pathlib import Path

    import gabung_semua as G
    try:
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "hasil_penelitian_gabungan.xlsx"
            G.jalankan(primer, docarmo, andringa, str(out))
            data = out.read_bytes()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, str(e))
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": "attachment; filename=hasil_penelitian_gabungan.xlsx"})
