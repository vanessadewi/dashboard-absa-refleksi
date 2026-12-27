from pathlib import Path
import pandas as pd

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
RAW_REQUIRED_BASE = {"ID_Jawaban", "ID_Siswa", "Kelas", "Jenis_Pertanyaan", "Jawaban"}

def read_table(path):
    suffix = Path(path).suffix.lower()
    if suffix == ".csv":
        try:
            return pd.read_csv(path, encoding="utf-8-sig")
        except UnicodeDecodeError:
            return pd.read_csv(path, encoding="latin-1")
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path)
    raise ValueError("Format berkas harus CSV, XLSX, atau XLS.")

def validate_raw(df):
    missing = sorted(RAW_REQUIRED_BASE - set(df.columns))
    if not ({"Materi Pertemuan", "Materi_Pertemuan"} & set(df.columns)):
        missing.append("Materi Pertemuan atau Materi_Pertemuan")
    if missing:
        raise ValueError(f"Kolom wajib data mentah tidak ditemukan: {', '.join(missing)}")
    if df.empty:
        raise ValueError("Data mentah tidak memiliki baris.")
    if df["ID_Jawaban"].isna().any():
        raise ValueError("ID_Jawaban memiliki nilai kosong.")
    if df["ID_Jawaban"].astype(str).duplicated().any():
        raise ValueError("ID_Jawaban duplikat ditemukan.")
    return {"rows": int(len(df)), "students": int(df["ID_Siswa"].nunique()),
            "missing_cells": int(df.isna().sum().sum()), "duplicate_ids": 0,
            "columns": list(df.columns)}

def validate_processed(df):
    if df.empty:
        raise ValueError("Berkas hasil pengolahan tidak memiliki baris.")
    id_col = "ID_Pasangan" if "ID_Pasangan" in df.columns else ("ID_Jawaban" if "ID_Jawaban" in df.columns else None)
    if not id_col:
        raise ValueError("Berkas hasil harus memiliki ID_Pasangan atau ID_Jawaban.")
    if df[id_col].isna().any():
        raise ValueError(f"{id_col} memiliki nilai kosong.")
    return {"rows": int(len(df)), "id_column": id_col,
            "duplicate_ids": int(df[id_col].astype(str).duplicated().sum()),
            "columns": list(df.columns)}
