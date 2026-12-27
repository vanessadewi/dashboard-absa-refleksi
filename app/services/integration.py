from pathlib import Path
import pandas as pd
from .validation import read_table

INTERNAL_COLUMNS = [
    "ID_Pasangan", "ID_Jawaban", "ID_Siswa", "Kelas", "Materi_Pertemuan",
    "Jenis_Pertanyaan", "Jawaban", "Aspek", "Konteks_Aspek",
    "Sentimen_Manual", "Prediksi_SVM", "Sumber_Label"
]

def normalize_raw(df):
    out = df.copy()
    if "Materi Pertemuan" in out.columns and "Materi_Pertemuan" not in out.columns:
        out = out.rename(columns={"Materi Pertemuan": "Materi_Pertemuan"})
    out["ID_Pasangan"] = out["ID_Jawaban"].astype(str) + "::BELUM_DIPETAKAN"
    out["Aspek"] = "Belum diproses"
    out["Konteks_Aspek"] = out["Jawaban"].fillna("").astype(str)
    out["Sentimen_Manual"] = pd.NA
    out["Prediksi_SVM"] = pd.NA
    out["Sumber_Label"] = pd.NA
    for col in INTERNAL_COLUMNS:
        if col not in out.columns:
            out[col] = pd.NA
    return out[INTERNAL_COLUMNS]

def normalize_processed(df):
    out = df.copy()
    rename = {}
    if "Materi Pertemuan" in out.columns and "Materi_Pertemuan" not in out.columns:
        rename["Materi Pertemuan"] = "Materi_Pertemuan"
    if "Jawaban_Asli" in out.columns and "Jawaban" not in out.columns:
        rename["Jawaban_Asli"] = "Jawaban"
    if "Sentimen" in out.columns and "Prediksi_SVM" not in out.columns:
        rename["Sentimen"] = "Prediksi_SVM"
    out = out.rename(columns=rename)
    # Notebook menghasilkan data_absa tanpa ID_Pasangan; kunci pasangan
    # dibentuk sama seperti template anotasi: ID_Jawaban + "_" + Aspek.
    if "ID_Pasangan" not in out.columns and {"ID_Jawaban", "Aspek"}.issubset(out.columns):
        out["ID_Pasangan"] = (
            out["ID_Jawaban"].astype(str).str.strip() + "_" +
            out["Aspek"].astype(str).str.strip()
        )
    if "Prediksi_SVM" in out.columns:
        out["Sumber_Label"] = out.get("Sumber_Label", "Prediksi_SVM")
    for col in INTERNAL_COLUMNS:
        if col not in out.columns:
            out[col] = pd.NA
    return out[INTERNAL_COLUMNS]

def merge_processed_files(file_paths):
    # Integrasi berdasarkan ID_Pasangan, bukan urutan baris.
    tables = [(Path(p).name.lower(), read_table(p)) for p in file_paths]
    main = next((df for name, df in tables if "data_absa" in name), None)
    if main is None:
        main = next((df for _, df in tables if "ID_Pasangan" in df.columns and "Aspek" in df.columns), None)
    if main is None:
        raise ValueError("Paket hasil perlu memuat data_absa.xlsx atau tabel utama dengan ID_Pasangan dan Aspek.")
    base = normalize_processed(main)
    if base["ID_Pasangan"].isna().any() or base["ID_Pasangan"].astype(str).duplicated().any():
        raise ValueError("ID_Pasangan pada berkas utama kosong atau duplikat.")
    for name, df in tables:
        if df is main or "ID_Pasangan" not in df.columns:
            continue
        aux = df.copy()
        aux["ID_Pasangan"] = aux["ID_Pasangan"].astype(str)
        rename = {}
        if "Sentimen" in aux.columns and ("prediksi" in name or "svm" in name):
            rename["Sentimen"] = "Prediksi_SVM"
        if "Label_Manual" in aux.columns:
            rename["Label_Manual"] = "Sentimen_Manual"
        aux = aux.rename(columns=rename)
        keep = ["ID_Pasangan"] + [c for c in ["Prediksi_SVM", "Sentimen_Manual"] if c in aux.columns]
        if len(keep) > 1:
            if aux["ID_Pasangan"].duplicated().any():
                raise ValueError(f"ID_Pasangan duplikat pada berkas pendamping {name}.")
            base = base.drop(columns=[c for c in keep[1:] if c in base.columns], errors="ignore")
            base = base.merge(aux[keep], on="ID_Pasangan", how="left", validate="one_to_one")
    if "Prediksi_SVM" in base.columns:
        base["Sumber_Label"] = base["Sumber_Label"].fillna("")
        base.loc[base["Prediksi_SVM"].notna(), "Sumber_Label"] = "Prediksi_SVM"
    return base[INTERNAL_COLUMNS]
