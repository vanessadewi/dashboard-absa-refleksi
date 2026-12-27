from pathlib import Path
import re
import unicodedata
import numpy as np
import pandas as pd
import joblib

PLACEHOLDERS = {"", "-", "—", "–", "--", "...", "…", "n/a", "na", "null", "none"}

TOPIC_ASPECT = {
    0: "Pemahaman Materi Informatika",
    1: "Pemahaman Materi Informatika",
    2: "Faktor Pendukung dan Penghambat Pembelajaran",
    3: "Respons Afektif terhadap Pembelajaran",
    4: None,  # T5: evaluasi umum; tidak dipetakan otomatis
    5: "Pemahaman Materi Informatika",
    6: "Pemahaman Materi Informatika",
    7: "Kejelasan Penyampaian Materi",
    8: "Kolaborasi Siswa",
}
THRESHOLD = 0.20

ASPEK_RESMI = [
    "Respons Afektif terhadap Pembelajaran",
    "Pemahaman Materi Informatika",
    "Faktor Pendukung dan Penghambat Pembelajaran",
    "Kejelasan Penyampaian Materi",
    "Kolaborasi Siswa",
]

NORMALIZATION_DICT = {
    "gak": "tidak", "ga": "tidak", "nggak": "tidak", "enggak": "tidak",
    "tdk": "tidak", "kalo": "kalau", "aja": "saja", "krn": "karena",
    "yg": "yang", "dgn": "dengan", "udah": "sudah", "blm": "belum",
    "bgt": "banget", "pake": "pakai", "gimana": "bagaimana"
}
NEGATIONS = {"tidak", "belum", "bukan", "kurang", "jangan"}

def _preprocessor():
    try:
        from nltk.tokenize import wordpunct_tokenize
        from Sastrawi.Stemmer.StemmerFactory import StemmerFactory
        from Sastrawi.StopWordRemover.StopWordRemoverFactory import StopWordRemoverFactory
    except ImportError as exc:
        raise RuntimeError(
            "Dependensi preprocessing notebook belum terpasang. Jalankan "
            "`pip install -r requirements.txt` (termasuk Sastrawi)."
        ) from exc
    stemmer = StemmerFactory().create_stemmer()
    stop_words = set(StopWordRemoverFactory().get_stop_words()) - NEGATIONS
    return wordpunct_tokenize, stemmer, stop_words

def preprocess_one(text, tokenizer, stemmer, stop_words):
    # Disalin dari fungsi clean_text + normalize_tokens + preprocess_one notebook.
    cleaned = unicodedata.normalize("NFKC", str(text)).lower()
    cleaned = re.sub(r"http\S+|www\.\S+", " ", cleaned)
    cleaned = re.sub(r"[^a-zA-Z\s]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    tokens = [NORMALIZATION_DICT.get(t, t) for t in tokenizer(cleaned)]
    tokens = [t for t in tokens if t.isalpha() and (t not in stop_words or t in NEGATIONS)]
    stemmed = [stemmer.stem(t) if t not in NEGATIONS else t for t in tokens]
    return " ".join(stemmed)

def _load_artifacts(model_dir):
    lda_path = Path(model_dir) / "model_lda.joblib"
    svm_path = Path(model_dir) / "model_svm.joblib"
    missing = [str(p.name) for p in [lda_path, svm_path] if not p.exists()]
    if missing:
        raise FileNotFoundError(
            "Artefak model final belum tersedia di folder models/: "
            + ", ".join(missing)
            + ". Jalankan notebook final sampai sel penyimpanan model, lalu salin "
              "kedua file tersebut ke folder models/ dashboard."
        )
    lda_artifact = joblib.load(lda_path)
    svm_model = joblib.load(svm_path)
    required = {"model", "vectorizer", "K_FINAL", "BOW_CONFIG"}
    if not isinstance(lda_artifact, dict) or not required.issubset(lda_artifact):
        raise ValueError("Format model_lda.joblib tidak sesuai artefak notebook final.")
    if int(lda_artifact["K_FINAL"]) != 9:
        raise ValueError(f"Model LDA harus K=9; ditemukan K={lda_artifact['K_FINAL']}.")
    if getattr(lda_artifact["model"], "n_components", None) != 9:
        raise ValueError("Model LDA di dalam artefak tidak memiliki sembilan topik.")
    if not hasattr(svm_model, "predict"):
        raise ValueError("Artefak model_svm.joblib tidak memiliki metode predict.")
    svm_classes = set(map(str, getattr(svm_model, "classes_", [])))
    if svm_classes != {"Positif", "Negatif"}:
        raise ValueError(
            "Model SVM dashboard harus memiliki tepat dua kelas "
            "Positif dan Negatif; kelas ditemukan: "
            + ", ".join(sorted(svm_classes))
        )
    if not hasattr(svm_model, "named_steps") or not {"tfidf", "svm"}.issubset(svm_model.named_steps):
        raise ValueError(
            "Model SVM harus berupa Pipeline TF-IDF dan SVM seperti pada notebook."
        )
    return lda_artifact, svm_model

def infer_raw_reflections(df, model_dir):
    """
    Meniru alur notebook final:
    seleksi placeholder -> preprocessing Sastrawi -> CountVectorizer+LDA K=9
    -> pemetaan multi-topik threshold 0.20 (T5 tidak dipetakan)
    -> agregasi ID_Jawaban-Aspek dengan probabilitas tertinggi
    -> SVM pada jawaban asli (Konteks_Aspek), bukan teks stemming.
    """
    required = ["ID_Jawaban", "ID_Siswa", "Kelas", "Materi Pertemuan",
                "Jenis_Pertanyaan", "Jawaban"]
    data = df.copy()
    data.columns = [str(c).strip() for c in data.columns]
    if "Materi_Pertemuan" in data.columns and "Materi Pertemuan" not in data.columns:
        data = data.rename(columns={"Materi_Pertemuan": "Materi Pertemuan"})
    missing = [c for c in required if c not in data.columns]
    if missing:
        raise ValueError(f"Kolom data mentah tidak lengkap: {missing}")
    if data["ID_Jawaban"].isna().any() or data["ID_Jawaban"].astype(str).duplicated().any():
        raise ValueError("ID_Jawaban kosong atau duplikat; sama seperti pengamanan notebook.")
    data["Jawaban"] = data["Jawaban"].fillna("").astype(str)
    trimmed = data["Jawaban"].str.strip()
    is_placeholder = trimmed.str.casefold().isin(PLACEHOLDERS)
    placeholders = data.loc[is_placeholder].copy()
    data = data.loc[~is_placeholder].copy().reset_index(drop=True)
    if data.empty:
        raise ValueError("Tidak ada jawaban yang tersisa setelah seleksi placeholder.")

    tokenizer, stemmer, stop_words = _preprocessor()
    data["Jawaban_Preprocessed"] = data["Jawaban"].map(
        lambda x: preprocess_one(x, tokenizer, stemmer, stop_words)
    )
    lda_data = data.loc[
        data["Jawaban_Preprocessed"].fillna("").astype(str).str.strip().ne("")
    ].copy().reset_index(drop=True)
    if lda_data.empty:
        raise ValueError("Semua jawaban kosong setelah preprocessing.")

    lda_artifact, svm_model = _load_artifacts(model_dir)
    vectorizer = lda_artifact["vectorizer"]
    lda_model = lda_artifact["model"]
    bow = vectorizer.transform(lda_data["Jawaban_Preprocessed"].astype(str).tolist())
    doc_topic = lda_model.transform(bow)
    if doc_topic.shape[1] != 9:
        raise ValueError(f"Output LDA memiliki {doc_topic.shape[1]} topik, seharusnya 9.")
    if not np.isfinite(doc_topic).all() or not np.allclose(doc_topic.sum(axis=1), 1, atol=1e-5):
        raise ValueError("Probabilitas topik LDA tidak valid.")

    mapping_rows, unassigned_rows = [], []
    for row_idx, probs in enumerate(doc_topic):
        source = lda_data.iloc[row_idx]
        assigned = [
            (topic_id, float(prob))
            for topic_id, prob in enumerate(probs)
            if prob >= THRESHOLD and TOPIC_ASPECT[topic_id] is not None
        ]
        if not assigned:
            unassigned_rows.append({
                "ID_Jawaban": source["ID_Jawaban"],
                "ID_Siswa": source["ID_Siswa"],
                "Jawaban": source["Jawaban"],
                "Alasan": f"Tidak ada topik aspek resmi mencapai threshold {THRESHOLD}; T5 tidak dipetakan."
            })
        for topic_id, prob in assigned:
            mapping_rows.append({
                "ID_Jawaban": source["ID_Jawaban"],
                "ID_Siswa": source["ID_Siswa"],
                "Kelas": source["Kelas"],
                "Materi_Pertemuan": source["Materi Pertemuan"],
                "Jenis_Pertanyaan": source["Jenis_Pertanyaan"],
                "Topik_ID_Internal": topic_id,
                "Aspek": TOPIC_ASPECT[topic_id],
                "Probabilitas_Topik": prob,
                "Jawaban_Asli": source["Jawaban"],
                "Jawaban_Preprocessed": source["Jawaban_Preprocessed"]
            })
    if not mapping_rows:
        raise ValueError("Tidak ada pasangan jawaban–aspek yang terbentuk.")

    mapped = pd.DataFrame(mapping_rows).sort_values(
        "Probabilitas_Topik", ascending=False
    )
    # Sama seperti notebook: satu baris per ID_Jawaban-Aspek,
    # simpan topik/probabilitas tertinggi sebagai representasi pasangan.
    grouped = mapped.groupby(["ID_Jawaban", "Aspek"], as_index=False, sort=False).agg(
        ID_Siswa=("ID_Siswa", "first"),
        Kelas=("Kelas", "first"),
        Materi_Pertemuan=("Materi_Pertemuan", "first"),
        Jenis_Pertanyaan=("Jenis_Pertanyaan", "first"),
        Topik_ID_Internal=("Topik_ID_Internal", "first"),
        Probabilitas_Topik=("Probabilitas_Topik", "first"),
        Jawaban_Asli=("Jawaban_Asli", "first"),
        Jawaban_Preprocessed=("Jawaban_Preprocessed", "first"),
        Topik_ID_Sumber=("Topik_ID_Internal", lambda x: ", ".join(map(str, sorted(set(x))))),
        Seluruh_Probabilitas_Topik=("Probabilitas_Topik", lambda x: ", ".join(f"{v:.4f}" for v in x)),
        Jumlah_Topik_Pemetaan=("Topik_ID_Internal", "nunique")
    )
    grouped["ID_Pasangan"] = (
        grouped["ID_Jawaban"].astype(str).str.strip() + "_" +
        grouped["Aspek"].astype(str).str.strip()
    )
    grouped["Konteks_Aspek"] = grouped["Jawaban_Asli"].fillna("").astype(str).str.strip()

    # Notebook melatih SVM pada Konteks_Aspek yang berasal dari jawaban asli.
    grouped["Prediksi_SVM"] = svm_model.predict(grouped["Konteks_Aspek"].astype(str))
    grouped["Sumber_Label"] = "Prediksi_SVM"
    grouped["Sentimen_Manual"] = pd.NA
    grouped["Aspek_Terverifikasi"] = False
    grouped["Status_Konteks"] = "Jawaban utuh; bukan ekstraksi klausa aspek"

    # Tabel keluaran internal dashboard.
    output_cols = [
        "ID_Pasangan", "ID_Jawaban", "ID_Siswa", "Kelas", "Materi_Pertemuan",
        "Jenis_Pertanyaan", "Aspek", "Topik_ID_Internal", "Probabilitas_Topik",
        "Jawaban_Asli", "Jawaban_Preprocessed", "Konteks_Aspek",
        "Prediksi_SVM", "Sentimen_Manual", "Sumber_Label",
        "Aspek_Terverifikasi", "Status_Konteks", "Topik_ID_Sumber",
        "Seluruh_Probabilitas_Topik", "Jumlah_Topik_Pemetaan"
    ]
    grouped = grouped[output_cols]
    summary = {
        "raw_rows": int(len(df)),
        "placeholder_rows_excluded": int(len(placeholders)),
        "eligible_answers": int(len(data)),
        "preprocessed_answers": int(len(lda_data)),
        "mapped_answer_aspect_pairs": int(len(grouped)),
        "unassigned_answers": int(len(unassigned_rows)),
        "aspects": sorted(grouped["Aspek"].unique().tolist()),
        "lda_topics": 9,
        "topic_threshold": THRESHOLD,
        "svm_predictions": int(grouped["Prediksi_SVM"].notna().sum()),
        "context_note": "SVM menerima jawaban asli utuh, sama dengan Konteks_Aspek pada notebook; bukan ekstraksi klausa aspek."
    }
    return grouped, pd.DataFrame(unassigned_rows), placeholders, summary
