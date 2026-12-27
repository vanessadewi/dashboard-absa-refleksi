from pathlib import Path
from uuid import uuid4
from functools import wraps
import json
import io
import tempfile
import posixpath

import pandas as pd

from flask import (
    Blueprint,
    current_app,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    session as web_session,
    send_file,
)

from flask_login import (
    login_user,
    logout_user,
    login_required,
    current_user,
)

from werkzeug.security import (
    check_password_hash,
    generate_password_hash,
)

from werkzeug.utils import secure_filename

from .extensions import db
from .models import User, AnalysisSession
from .services.validation import (
    read_table,
    validate_raw,
    ALLOWED_EXTENSIONS,
)
from .services.inference import infer_raw_reflections
from .services.storage import put_file, get_file, delete_file, delete_prefix


bp = Blueprint("main", __name__)


# ============================================================
# SIDEBAR DATA
# ============================================================

def _latest_inferred_session():
    """
    Mengambil sesi inferensi terbaru yang boleh diakses pengguna.

    Admin:
        Dapat melihat sesi seluruh pengguna.

    Guru:
        Hanya dapat melihat sesi miliknya sendiri.
    """

    if not current_user.is_authenticated:
        return None

    query = AnalysisSession.query.filter_by(status="inferred")

    if current_user.role != "admin":
        query = query.filter_by(owner_id=current_user.id)

    return query.order_by(
        AnalysisSession.created_at.desc(),
        AnalysisSession.id.desc(),
    ).first()


@bp.app_context_processor
def inject_sidebar_data():
    """
    Menyediakan data untuk sidebar pada seluruh halaman
    yang menggunakan template base.html.
    """

    return {
        "sidebar_recommendation_session": _latest_inferred_session()
    }


# ============================================================
# ACCESS CONTROL
# ============================================================

def roles_required(*roles):
    def decorator(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args, **kwargs):
            if current_user.role not in roles:
                abort(403)

            return fn(*args, **kwargs)

        return wrapped

    return decorator


def _can_view(record):
    """
    Admin dapat melihat seluruh sesi.
    Guru hanya dapat melihat sesi miliknya.
    """

    return (
        current_user.role == "admin"
        or record.owner_id == current_user.id
    )


def _visible_sessions_query():
    """
    Query sesi yang boleh dilihat pengguna aktif.
    """

    query = AnalysisSession.query

    if current_user.role != "admin":
        query = query.filter_by(owner_id=current_user.id)

    return query


# ============================================================
# DATA PROCESSING HELPERS
# ============================================================

def _guess(columns, candidates):
    """
    Mencari nama kolom berdasarkan kandidat nama kolom.
    """

    normalized = {
        str(column).strip().casefold(): column
        for column in columns
    }

    for candidate in candidates:
        candidate_normalized = candidate.casefold()

        if candidate_normalized in normalized:
            return normalized[candidate_normalized]

    for column in columns:
        column_normalized = str(column).casefold()

        if any(
            term.casefold() in column_normalized
            for term in candidates
        ):
            return column

    return ""


def _wide_to_long(df, mapping):
    """
    Mengubah tabel refleksi format wide menjadi format long
    pada tingkat jawaban siswa.
    """

    id_col = mapping.get("student_id", "")
    class_col = mapping.get("class", "")
    material_col = mapping.get("material", "")
    answer_cols = mapping.get("answer_columns", [])

    if not answer_cols:
        raise ValueError(
            "Pilih minimal satu kolom jawaban refleksi."
        )

    missing = [
        column
        for column in [id_col, class_col, material_col]
        if column and column not in df.columns
    ]

    missing += [
        column
        for column in answer_cols
        if column not in df.columns
    ]

    if missing:
        raise ValueError(
            "Kolom pemetaan tidak ditemukan: "
            + ", ".join(missing)
        )

    rows = []

    for idx, row in df.iterrows():

        student = (
            str(row[id_col]).strip()
            if id_col and pd.notna(row[id_col])
            else f"SISWA_{idx + 1:05d}"
        )

        kelas = (
            str(row[class_col]).strip()
            if class_col and pd.notna(row[class_col])
            else "Tidak dicantumkan"
        )

        materi = (
            str(row[material_col]).strip()
            if material_col and pd.notna(row[material_col])
            else "Tidak dicantumkan"
        )

        for q_idx, column in enumerate(answer_cols, start=1):

            answer = row[column]

            if pd.isna(answer) or not str(answer).strip():
                continue

            rows.append({
                "ID_Jawaban": f"R{idx + 1:06d}_Q{q_idx:02d}",
                "ID_Siswa": student,
                "Kelas": kelas,
                "Materi Pertemuan": materi,
                "Jenis_Pertanyaan": str(column).strip(),
                "Jawaban": str(answer).strip(),
            })

    result = pd.DataFrame(rows)

    if result.empty:
        raise ValueError(
            "Tidak ada jawaban refleksi yang terisi "
            "pada kolom yang dipilih."
        )

    return result


# ============================================================
# GENERAL ROUTES
# ============================================================

@bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    return redirect(url_for("main.login"))


# ============================================================
# ADMIN INITIAL SETUP
# ============================================================

@bp.route("/setup-admin", methods=["GET", "POST"])
def setup_admin():

    if User.query.count() > 0:
        return redirect(url_for("main.login"))

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        password = request.form.get(
            "password", ""
        )

        confirmation = request.form.get(
            "password_confirmation", ""
        )

        if not username or not email or not password:
            flash(
                "Semua kolom wajib diisi.",
                "danger",
            )

        elif password != confirmation:
            flash(
                "Konfirmasi password tidak sama.",
                "danger",
            )

        elif len(password) < 8:
            flash(
                "Password minimal 8 karakter.",
                "danger",
            )

        elif User.query.filter(
            (User.username == username)
            | (User.email == email)
        ).first():

            flash(
                "Username atau email sudah digunakan.",
                "danger",
            )

        else:

            user = User(
                username=username,
                email=email,
                role="admin",
                password_hash=generate_password_hash(password),
            )

            db.session.add(user)
            db.session.commit()

            login_user(user)

            flash(
                "Akun admin pertama berhasil dibuat.",
                "success",
            )

            return redirect(url_for("main.dashboard"))

    return render_template("setup_admin.html")


# ============================================================
# LOGIN
# ============================================================

@bp.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        user = User.query.filter_by(
            username=username
        ).first()

        if (
            user
            and user.is_active
            and check_password_hash(
                user.password_hash,
                password,
            )
        ):

            login_user(user)

            return redirect(url_for("main.dashboard"))

        flash(
            "Username atau password tidak sesuai.",
            "danger",
        )

    return render_template(
        "login.html",
        needs_setup=(User.query.count() == 0),
    )


# ============================================================
# LOGOUT
# ============================================================

@bp.route("/logout", methods=["POST"])
@login_required
def logout():

    logout_user()

    flash(
        "Anda telah logout.",
        "success",
    )

    return redirect(url_for("main.login"))


# ============================================================
# DASHBOARD
# ============================================================

@bp.route("/dashboard")
@login_required
def dashboard():

    sessions = (
        _visible_sessions_query()
        .order_by(AnalysisSession.created_at.desc())
        .limit(50)
        .all()
    )

    total_rows = sum(
        record.row_count or 0
        for record in sessions
    )

    completed = sum(
        record.status == "inferred"
        for record in sessions
    )

    return render_template(
        "dashboard.html",
        sessions=sessions,
        total_rows=total_rows,
        completed=completed,
        session_count=len(sessions),
    )


# ============================================================
# ANALYSIS HISTORY
# ============================================================

@bp.route("/history")
@login_required
def analysis_history():
    """Riwayat analisis ditampilkan pada bagian Ringkasan dashboard."""
    return redirect(url_for("main.dashboard") + "#riwayat")


# ============================================================
# UPLOAD DATA
# ============================================================

@bp.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "POST":
        uploaded = request.files.get("file")
        if not uploaded or not uploaded.filename:
            flash("Pilih satu file CSV atau Excel.", "danger")
            return redirect(url_for("main.upload"))
        name = secure_filename(uploaded.filename)
        if Path(name).suffix.lower() not in ALLOWED_EXTENSIONS:
            flash("Format file harus CSV, XLSX, atau XLS.", "danger")
            return redirect(url_for("main.upload"))

        stage_id = str(uuid4())
        stage_key = f"staging/{stage_id}_{name}"
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                stage_path = Path(temp_dir) / name
                uploaded.save(stage_path)
                df = read_table(stage_path)
                if df.empty:
                    raise ValueError("File tidak memiliki baris data.")
                columns = [str(column).strip() for column in df.columns]
                df.columns = columns
                title = request.form.get("title", "").strip() or "Analisis refleksi baru"
                put_file(stage_key, stage_path)

            web_session["pending_upload"] = {"id": stage_id, "storage_key": stage_key,
                                               "filename": name, "title": title}
            defaults = {
                "student_id": _guess(columns, ["ID_Siswa", "ID Siswa", "No. Presensi", "Nomor Presensi", "Email Address", "Email", "Nama Lengkap"]),
                "class": _guess(columns, ["Kelas", "Class"]),
                "material": _guess(columns, ["Materi Pertemuan", "Materi_Pertemuan", "Materi"]),
            }
            answer_cols = [column for column in columns if any(term in column.casefold() for term in
                ["refleksi", "apa saja yang kamu", "bagaimana perasaan", "pembelajaran", "kesulitan", "materi", "pengalaman"])]
            excluded = {defaults["student_id"], defaults["class"], defaults["material"],
                        "Timestamp", "Email Address", "Nama Lengkap", "No. Presensi"}
            answer_cols = [column for column in answer_cols if column not in excluded]
            if not answer_cols:
                answer_cols = [column for column in columns if column not in excluded and df[column].dtype == object]
            return render_template("map_columns.html", columns=columns, defaults=defaults,
                                   answer_defaults=answer_cols, filename=name, title=title)
        except Exception as exc:
            try:
                delete_file(stage_key)
            except Exception:
                current_app.logger.exception("Gagal membersihkan file staging.")
            web_session.pop("pending_upload", None)
            current_app.logger.exception("Gagal membaca file unggahan.")
            flash(f"File tidak dapat dibaca: {exc}", "danger")
            return redirect(url_for("main.upload"))
    return render_template("upload.html")


# ============================================================
# PROCESS UPLOAD
# ============================================================

@bp.route("/process-upload", methods=["POST"])
@login_required
def process_upload():
    pending = web_session.get("pending_upload")
    if not pending:
        flash("Sesi pemetaan berakhir. Silakan unggah ulang file.", "warning")
        return redirect(url_for("main.upload"))

    session_prefix = f"sessions/{uuid4()}"
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            stage_path = get_file(pending["storage_key"], temp / pending["filename"])
            df = read_table(stage_path)
            df.columns = [str(column).strip() for column in df.columns]
            selected_answers = request.form.getlist("answer_columns")
            mapping = {"student_id": request.form.get("student_id", ""),
                       "class": request.form.get("class", ""),
                       "material": request.form.get("material", ""),
                       "answer_columns": selected_answers}
            raw = _wide_to_long(df, mapping)
            summary = validate_raw(raw)
            normalized_path = temp / "normalized_input.csv"
            raw.to_csv(normalized_path, index=False, encoding="utf-8-sig")
            model_dir = Path(current_app.config["MODEL_FOLDER"])
            lda_model, svm_model = model_dir / "model_lda.joblib", model_dir / "model_svm.joblib"
            if lda_model.exists() and svm_model.exists():
                integrated, unassigned, placeholders, inference_summary = infer_raw_reflections(raw, model_dir)
                integrated.to_csv(temp / "integrated_results.csv", index=False, encoding="utf-8-sig")
                unassigned.to_csv(temp / "aspek_tidak_terpetakan.csv", index=False, encoding="utf-8-sig")
                placeholders.to_csv(temp / "placeholder_dikeluarkan.csv", index=False, encoding="utf-8-sig")
                summary.update(inference_summary)
                summary["input_format"] = "Wide-to-long mapping"
                status, primary_name = "inferred", "integrated_results.csv"
                for filename in ["integrated_results.csv", "aspek_tidak_terpetakan.csv", "placeholder_dikeluarkan.csv"]:
                    put_file(f"{session_prefix}/{filename}", temp / filename)
            else:
                status, primary_name = "validated_waiting_model", "normalized_input.csv"
                summary["model_status"] = "Model LDA/SVM belum tersedia; inferensi belum dijalankan."
            put_file(f"{session_prefix}/normalized_input.csv", normalized_path)

        record = AnalysisSession(title=pending["title"], input_mode="raw", status=status,
            source_filename=pending["filename"], storage_path=f"{session_prefix}/{primary_name}",
            row_count=int(summary.get("mapped_answer_aspect_pairs", summary.get("rows", 0))),
            summary_json=json.dumps(summary, ensure_ascii=False), owner_id=current_user.id)
        db.session.add(record)
        db.session.commit()
        delete_file(pending["storage_key"])
        web_session.pop("pending_upload", None)
        flash("Data berhasil dipetakan dan diproses.", "success")
        return redirect(url_for("main.session_detail", session_id=record.id))
    except Exception as exc:
        db.session.rollback()
        try:
            delete_file(pending["storage_key"])
            delete_prefix(session_prefix)
        except Exception:
            current_app.logger.exception("Gagal membersihkan file setelah pemrosesan gagal.")
        web_session.pop("pending_upload", None)
        current_app.logger.exception("Gagal memproses unggahan.")
        flash(f"Pemrosesan gagal: {exc}", "danger")
        return redirect(url_for("main.upload"))


# ============================================================
# ANALYSIS SESSION DETAIL
# ============================================================

@bp.route("/sessions/<int:session_id>")
@login_required
def session_detail(session_id):

    record = (
        db.session.get(
            AnalysisSession,
            session_id,
        )
        or abort(404)
    )

    if not _can_view(record):
        abort(403)

    summary = json.loads(
        record.summary_json or "{}"
    )

    aspect_counts = {}
    sentiment_counts = {}
    preview = []

    if record.status == "inferred":
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                result_path = get_file(record.storage_path, Path(temp_dir) / "results.csv")
                result_df = pd.read_csv(result_path)

                if "Aspek" in result_df.columns:
                    aspect_counts = result_df["Aspek"].value_counts().to_dict()
                if "Prediksi_SVM" in result_df.columns:
                    sentiment_counts = result_df["Prediksi_SVM"].value_counts().to_dict()
                preview = result_df.head(12).fillna("").to_dict(orient="records")

        except Exception:

            current_app.logger.exception(
                "Gagal membaca hasil analisis."
            )

            flash(
                "Sebagian hasil analisis tidak dapat ditampilkan.",
                "warning",
            )

    return render_template(
        "session_detail.html",
        session=record,
        summary=summary,
        aspect_counts=aspect_counts,
        sentiment_counts=sentiment_counts,
        preview=preview,
    )


# ============================================================
# LEARNING RECOMMENDATIONS
# ============================================================

@bp.route("/sessions/<int:session_id>/recommendations")
@login_required
def recommendations(session_id):
    """Build cautious, SVM-only recommendation drafts for one session."""

    record = db.session.get(AnalysisSession, session_id) or abort(404)

    if not _can_view(record):
        abort(403)

    if record.status != "inferred":
        flash(
            "Rekomendasi belum tersedia karena inferensi LDA–SVM belum dijalankan.",
            "warning",
        )
        return redirect(url_for("main.session_detail", session_id=record.id))

    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            result_path = get_file(
                record.storage_path,
                Path(temp_dir) / "results.csv",
            )
            df = pd.read_csv(result_path)
    except Exception as exc:
        current_app.logger.exception("Gagal membaca hasil untuk rekomendasi.")
        flash(f"Hasil analisis tidak dapat dibaca: {exc}", "danger")
        return redirect(url_for("main.session_detail", session_id=record.id))

    required = {"Aspek", "Prediksi_SVM"}
    if not required.issubset(df.columns):
        flash(
            "Kolom aspek atau prediksi sentimen tidak tersedia pada hasil analisis.",
            "danger",
        )
        return redirect(url_for("main.session_detail", session_id=record.id))

    aspects = [
        "Respons Afektif terhadap Pembelajaran",
        "Pemahaman Materi Informatika",
        "Faktor Pendukung dan Penghambat Pembelajaran",
        "Kejelasan Penyampaian Materi",
        "Kolaborasi Siswa",
    ]

    text_col = next(
        (col for col in ("Jawaban_Asli", "Konteks_Aspek") if col in df.columns),
        None,
    )

    # Tindakan selalu spesifik terhadap aspek. Kelas mayoritas hanya digunakan
    # untuk mendeskripsikan kecenderungan prediksi, bukan menentukan tindakan.
    aspect_actions = {
        "Respons Afektif terhadap Pembelajaran": (
            "Tinjau contoh jawaban Positif dan Negatif untuk mengenali pengalaman "
            "belajar yang disebut siswa, seperti ketertarikan, rasa bosan, atau "
            "kenyamanan mengikuti kegiatan. Guru dapat menggunakan refleksi terbuka "
            "atau diskusi singkat untuk menggali konteksnya, kemudian mempertimbangkan "
            "variasi aktivitas yang relevan dengan kebutuhan kelas."
        ),
        "Pemahaman Materi Informatika": (
            "Periksa jawaban dari kedua kelas prediksi untuk mengidentifikasi konsep "
            "yang disebut telah dipahami maupun yang masih membingungkan. Guru dapat "
            "mempertimbangkan contoh konkret, demonstrasi, latihan bertahap, dan "
            "pertanyaan pemeriksaan pemahaman sebelum melanjutkan ke materi berikutnya."
        ),
        "Faktor Pendukung dan Penghambat Pembelajaran": (
            "Tinjau isi jawaban untuk memastikan faktor yang benar-benar disebut siswa, "
            "misalnya kondisi kelas, waktu, perangkat, fasilitas, atau sumber belajar. "
            "Tindak lanjut dapat diarahkan pada faktor yang muncul dalam jawaban; jangan "
            "mengasumsikan hambatan tertentu apabila tidak dinyatakan oleh siswa."
        ),
        "Kejelasan Penyampaian Materi": (
            "Periksa jawaban untuk menemukan bagian penyampaian yang disebut siswa, "
            "seperti tempo penjelasan, kejelasan instruksi, urutan materi, atau penggunaan "
            "media. Guru dapat mempertimbangkan penyesuaian tempo, jeda untuk mencatat "
            "dan bertanya, pengulangan konsep penting, atau demonstrasi bertahap sesuai "
            "konteks jawaban."
        ),
        "Kolaborasi Siswa": (
            "Tinjau jawaban untuk mengidentifikasi pengalaman siswa terkait diskusi, "
            "pembagian tugas, komunikasi, dan partisipasi anggota kelompok. Guru dapat "
            "mempertimbangkan pembagian peran yang jelas, target kontribusi individu, "
            "serta refleksi singkat setelah kegiatan kelompok apabila hal tersebut "
            "sesuai dengan kendala yang ditemukan."
        ),
    }

    cards = []

    for aspect_index, aspect in enumerate(aspects):
        subset = df.loc[
            df["Aspek"].astype(str).str.strip().eq(aspect)
        ].copy()

        labels = (
            subset["Prediksi_SVM"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.casefold()
            .map({"positif": "Positif", "negatif": "Negatif"})
        )

        unexpected_labels = sorted(
            str(value).strip()
            for value in subset.loc[labels.isna(), "Prediksi_SVM"].dropna().unique()
            if str(value).strip()
        )
        if unexpected_labels:
            flash(
                "Hasil memuat label di luar kelas SVM biner (Positif/Negatif): "
                + ", ".join(unexpected_labels)
                + ". Periksa hasil inferensi sebelum menggunakan rekomendasi.",
                "danger",
            )
            return redirect(url_for("main.session_detail", session_id=record.id))

        total = int(len(subset))
        positive = int(labels.eq("Positif").sum())
        negative = int(labels.eq("Negatif").sum())
        classified_total = positive + negative

        if classified_total:
            positive_pct = positive / classified_total * 100
            negative_pct = negative / classified_total * 100
        else:
            positive_pct = negative_pct = 0.0

        if total == 0:
            rationale = (
                "Belum ditemukan pasangan jawaban–aspek untuk aspek ini pada sesi "
                "analisis yang sedang ditinjau."
            )
            recommendation = (
                "Belum ada dasar dari hasil inferensi untuk menyusun draf tindakan. "
                "Periksa kembali data refleksi dan hasil pemetaan aspek."
            )
        elif positive > negative:
            rationale = (
                f"Prediksi Positif lebih banyak ({positive}; {positive_pct:.1f}%) "
                f"daripada prediksi Negatif ({negative}; {negative_pct:.1f}%). "
                "Ini hanya menggambarkan kecenderungan label yang dihasilkan SVM, "
                "bukan ukuran kepuasan, pemahaman, atau keberhasilan pembelajaran."
            )
            recommendation = aspect_actions[aspect]
        elif negative > positive:
            rationale = (
                f"Prediksi Negatif lebih banyak ({negative}; {negative_pct:.1f}%) "
                f"daripada prediksi Positif ({positive}; {positive_pct:.1f}%). "
                "Kecenderungan ini dapat digunakan untuk menentukan jawaban yang "
                "perlu ditinjau, tetapi tidak membuktikan adanya masalah atau "
                "penyebab tertentu dalam pembelajaran."
            )
            recommendation = aspect_actions[aspect]
        else:
            rationale = (
                f"Jumlah prediksi Positif dan Negatif sama-sama {positive} "
                f"({positive_pct:.1f}% masing-masing). Hasil ini menunjukkan "
                "kecenderungan campuran dan tidak cukup untuk menetapkan kondisi "
                "pembelajaran hanya dari distribusi sentimen."
            )
            recommendation = aspect_actions[aspect]

        evidence = []
        if text_col and total:
            # Pemilihan deterministik dan seimbang: maksimal dua contoh per kelas.
            # Ini bukan pemilihan bukti yang telah diverifikasi secara manual.
            for label_index, label in enumerate(("Negatif", "Positif")):
                candidates = subset.loc[labels.eq(label), [text_col]].copy()
                candidates[text_col] = candidates[text_col].fillna("").astype(str).str.strip()
                candidates = candidates.loc[candidates[text_col].ne("")]
                candidates = candidates.drop_duplicates(subset=[text_col])
                if not candidates.empty:
                    selected = candidates.sample(
                        n=min(2, len(candidates)),
                        random_state=42 + aspect_index * 10 + label_index,
                    )
                    for value in selected[text_col].tolist():
                        evidence.append({
                            "label": label,
                            "text": value[:600],
                        })

        cards.append({
            "aspect": aspect,
            "total": total,
            "positive": positive,
            "negative": negative,
            "positive_pct": positive_pct,
            "negative_pct": negative_pct,
            "recommendation": recommendation,
            "rationale": rationale,
            "evidence": evidence,
        })

    return render_template(
        "recommendations.html",
        session=record,
        cards=cards,
        has_text=bool(text_col),
    )


# ============================================================
# DATA REFLEKSI, HASIL ANALISIS, DAN RIWAYAT
# ============================================================

def _session_prefix(record):
    prefix = posixpath.dirname(record.storage_path)
    if not prefix.startswith("sessions/"):
        abort(400, description="Lokasi penyimpanan sesi tidak valid.")
    return prefix


def _read_session_csv(record, filename):
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = get_file(f"{_session_prefix(record)}/{filename}", Path(temp_dir) / filename)
            return pd.read_csv(path, dtype=str).fillna("")
    except FileNotFoundError:
        abort(404, description="Data sesi tidak ditemukan.")


def _write_session_csv(record, filename, dataframe):
    with tempfile.TemporaryDirectory() as temp_dir:
        path = Path(temp_dir) / filename
        dataframe.to_csv(path, index=False, encoding="utf-8-sig")
        put_file(f"{_session_prefix(record)}/{filename}", path)


def _load_reflection_data(record):
    return _read_session_csv(record, "normalized_input.csv")


def _rerun_session_inference(record, raw_df):
    model_dir = Path(current_app.config["MODEL_FOLDER"])
    integrated, unassigned, placeholders, inference_summary = infer_raw_reflections(raw_df, model_dir)
    for filename, dataframe in [("integrated_results.csv", integrated),
                                ("aspek_tidak_terpetakan.csv", unassigned),
                                ("placeholder_dikeluarkan.csv", placeholders)]:
        _write_session_csv(record, filename, dataframe)
    summary = validate_raw(raw_df)
    summary.update(inference_summary)
    summary["input_format"] = "Data refleksi yang dikelola melalui dashboard"
    record.summary_json = json.dumps(summary, ensure_ascii=False)
    record.storage_path = f"{_session_prefix(record)}/integrated_results.csv"
    record.row_count = int(summary.get("mapped_answer_aspect_pairs", len(integrated)))
    record.status = "inferred"
    db.session.commit()


@bp.route("/sessions/<int:session_id>/edit", methods=["GET", "POST"])
@login_required
def edit_session(session_id):
    record = db.session.get(AnalysisSession, session_id) or abort(404)
    if not _can_view(record):
        abort(403)
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        if not title:
            flash("Nama sesi wajib diisi.", "danger")
        else:
            record.title = title[:180]
            db.session.commit()
            flash("Nama sesi berhasil diperbarui.", "success")
            return redirect(url_for("main.session_detail", session_id=record.id))
    return render_template("edit_session.html", session=record)


@bp.route("/sessions/<int:session_id>/data", methods=["GET", "POST"])
@login_required
def reflection_data(session_id):
    record = db.session.get(AnalysisSession, session_id) or abort(404)
    if not _can_view(record):
        abort(403)
    df = _load_reflection_data(record)
    required = ["ID_Jawaban", "ID_Siswa", "Kelas", "Materi Pertemuan", "Jenis_Pertanyaan", "Jawaban"]
    if not set(required).issubset(df.columns):
        abort(400, description="Struktur data refleksi tidak sesuai format sistem.")
    if request.method == "POST":
        action = request.form.get("action", "")
        row_id = request.form.get("row_id", "").strip()
        if action == "add":
            new_id = request.form.get("ID_Jawaban", "").strip()
            if not new_id or new_id in df["ID_Jawaban"].astype(str).values:
                flash("ID jawaban wajib diisi dan tidak boleh duplikat.", "danger")
                return redirect(url_for("main.reflection_data", session_id=record.id))
            new_row = {c: "" for c in df.columns}
            for c in required:
                new_row[c] = request.form.get(c, "").strip()
            if not new_row["Jawaban"]:
                flash("Teks jawaban tidak boleh kosong.", "danger")
                return redirect(url_for("main.reflection_data", session_id=record.id))
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)
        elif action in {"update", "delete"}:
            matches = df.index[df["ID_Jawaban"].astype(str) == row_id].tolist()
            if not matches:
                abort(404)
            idx = matches[0]
            if action == "delete":
                df = df.drop(index=idx).reset_index(drop=True)
            else:
                new_id = request.form.get("ID_Jawaban", "").strip()
                duplicate = (df["ID_Jawaban"].astype(str) == new_id) & (df.index != idx)
                if not new_id or duplicate.any() or not request.form.get("Jawaban", "").strip():
                    flash("ID harus unik dan jawaban tidak boleh kosong.", "danger")
                    return redirect(url_for("main.reflection_data", session_id=record.id))
                for c in required:
                    df.at[idx, c] = request.form.get(c, "").strip()
        else:
            abort(400)
        _write_session_csv(record, "normalized_input.csv", df)
        if not df.empty:
            record.status = "data_changed_pending_analysis"
            db.session.commit()
        if df.empty:
            record.status = "data_empty"
            record.row_count = 0
            record.storage_path = f"{_session_prefix(record)}/normalized_input.csv"
            record.summary_json = json.dumps({"raw_rows": 0, "note": "Data refleksi kosong; inferensi belum tersedia."}, ensure_ascii=False)
            db.session.commit()
            flash("Data berubah menjadi kosong; hasil analisis sebelumnya tidak lagi berlaku.", "warning")
        else:
            try:
                _rerun_session_inference(record, df)
                flash("Data refleksi tersimpan dan hasil analisis berhasil dihitung ulang.", "success")
            except Exception as exc:
                db.session.rollback()
                current_app.logger.exception("Inferensi ulang gagal setelah perubahan data.")
                flash(f"Data tersimpan, tetapi inferensi ulang gagal: {exc}. Hasil lama tidak boleh dianggap mewakili data terbaru.", "warning")
        return redirect(url_for("main.reflection_data", session_id=record.id))
    return render_template("reflection_data.html", session=record, rows=df.to_dict(orient="records"))


@bp.route("/sessions/<int:session_id>/rerun", methods=["POST"])
@login_required
def rerun_analysis(session_id):
    record = db.session.get(AnalysisSession, session_id) or abort(404)
    if not _can_view(record):
        abort(403)
    try:
        _rerun_session_inference(record, _load_reflection_data(record))
        flash("Analisis berhasil dijalankan ulang dari data refleksi tersimpan.", "success")
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Analisis ulang gagal.")
        flash(f"Analisis ulang gagal: {exc}", "danger")
    return redirect(url_for("main.session_detail", session_id=record.id))


@bp.route("/sessions/<int:session_id>/download/<kind>")
@login_required
def download_session_file(session_id, kind):
    record = db.session.get(AnalysisSession, session_id) or abort(404)
    if not _can_view(record):
        abort(403)
    files = {"reflections": "normalized_input.csv", "results": "integrated_results.csv",
             "unassigned": "aspek_tidak_terpetakan.csv", "placeholders": "placeholder_dikeluarkan.csv"}
    filename = files.get(kind)
    if filename is None or (kind in {"results", "unassigned", "placeholders"} and record.status != "inferred"):
        abort(404)
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = get_file(f"{_session_prefix(record)}/{filename}", Path(temp_dir) / filename)
            data = path.read_bytes()
        return send_file(io.BytesIO(data), mimetype="text/csv", as_attachment=True,
                         download_name=f"sesi_{record.id}_{kind}.csv")
    except FileNotFoundError:
        abort(404)


@bp.route("/sessions/<int:session_id>/results/delete", methods=["POST"])
@login_required
def delete_analysis_results(session_id):
    record = db.session.get(AnalysisSession, session_id) or abort(404)
    if not _can_view(record):
        abort(403)
    prefix = _session_prefix(record)
    try:
        _read_session_csv(record, "normalized_input.csv")
    except Exception:
        abort(404, description="Data refleksi sumber tidak ditemukan.")
    for filename in ["integrated_results.csv", "aspek_tidak_terpetakan.csv", "placeholder_dikeluarkan.csv"]:
        delete_file(f"{prefix}/{filename}")
    record.storage_path = f"{prefix}/normalized_input.csv"
    record.status = "results_deleted"
    record.row_count = 0
    record.summary_json = json.dumps({"note": "Hasil analisis dihapus; data refleksi tetap tersimpan."}, ensure_ascii=False)
    db.session.commit()
    flash("Hasil analisis dihapus. Data refleksi tetap tersimpan dan dapat dianalisis ulang.", "success")
    return redirect(url_for("main.session_detail", session_id=record.id))


@bp.route("/sessions/<int:session_id>/delete", methods=["POST"])
@login_required
def delete_session(session_id):
    record = db.session.get(AnalysisSession, session_id) or abort(404)
    if not _can_view(record):
        abort(403)
    prefix = _session_prefix(record)
    db.session.delete(record)
    db.session.commit()
    delete_prefix(prefix)
    flash("Sesi, data refleksi, dan seluruh berkas hasil analisisnya telah dihapus.", "success")
    return redirect(url_for("main.analysis_history"))


# ============================================================
# USER MANAGEMENT
# ============================================================

@bp.route("/admin/users", methods=["GET", "POST"])
@roles_required("admin")
def users():

    if request.method == "POST":

        username = request.form.get(
            "username", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        role = request.form.get(
            "role", "guru"
        )

        password = request.form.get(
            "password", ""
        )

        if role not in {"admin", "guru"}:
            abort(400)

        if not username or not email or len(password) < 8:

            flash(
                "Isi semua kolom; password minimal 8 karakter.",
                "danger",
            )

        elif User.query.filter(
            (User.username == username)
            | (User.email == email)
        ).first():

            flash(
                "Username atau email sudah digunakan.",
                "danger",
            )

        else:

            user = User(
                username=username,
                email=email,
                role=role,
                password_hash=generate_password_hash(password),
            )

            db.session.add(user)
            db.session.commit()

            flash(
                "Pengguna berhasil dibuat.",
                "success",
            )

        return redirect(url_for("main.users"))

    users_list = (
        User.query
        .order_by(User.created_at.desc())
        .all()
    )

    return render_template(
        "users.html",
        users=users_list,
    )


@bp.route("/admin/users/<int:user_id>/edit", methods=["GET", "POST"])
@roles_required("admin")
def edit_user(user_id):
    user = db.session.get(User, user_id) or abort(404)
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        role = request.form.get("role", "guru")
        password = request.form.get("password", "")
        if not username or not email or role not in {"admin", "guru"}:
            flash("Username, email, dan peran wajib diisi dengan benar.", "danger")
        elif User.query.filter(User.id != user.id).filter((User.username == username) | (User.email == email)).first():
            flash("Username atau email sudah digunakan akun lain.", "danger")
        elif password and len(password) < 8:
            flash("Kata sandi baru minimal 8 karakter.", "danger")
        else:
            if user.role == "admin" and role != "admin" and user.is_active:
                active_admins = User.query.filter_by(role="admin", is_active_account=True).count()
                if active_admins <= 1:
                    flash("Admin aktif terakhir tidak dapat diubah menjadi Guru.", "danger")
                    return redirect(url_for("main.edit_user", user_id=user.id))
            user.username, user.email, user.role = username, email, role
            if password:
                user.password_hash = generate_password_hash(password)
            db.session.commit()
            flash("Data akun berhasil diperbarui.", "success")
            return redirect(url_for("main.users"))
    return render_template("edit_user.html", user=user)


@bp.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
@roles_required("admin")
def toggle_user(user_id):
    user = db.session.get(User, user_id)

    if user is None:
        abort(404)

    if user.id == current_user.id:
        flash("Status akun yang sedang digunakan tidak dapat diubah.", "warning")
        return redirect(url_for("main.users"))

    if user.role == "admin" and user.is_active:
        active_admins = User.query.filter_by(
            role="admin",
            is_active_account=True,
        ).count()

        if active_admins <= 1:
            flash("Admin aktif terakhir tidak dapat dinonaktifkan.", "danger")
            return redirect(url_for("main.users"))

    user.is_active_account = not user.is_active_account
    db.session.commit()

    flash(
        "Akun berhasil diaktifkan kembali."
        if user.is_active_account
        else "Akun berhasil dinonaktifkan.",
        "success",
    )
    return redirect(url_for("main.users"))


@bp.route("/admin/users/<int:user_id>/delete", methods=["POST"])
@roles_required("admin")
def delete_user(user_id):
    user = db.session.get(User, user_id)

    if user is None:
        abort(404)

    if user.id == current_user.id:
        flash("Anda tidak dapat menghapus akun yang sedang digunakan.", "danger")
        return redirect(url_for("main.users"))

    if user.role == "admin":
        active_admins = User.query.filter_by(
            role="admin",
            is_active_account=True,
        ).count()

        if user.is_active and active_admins <= 1:
            flash("Admin aktif terakhir tidak dapat dihapus.", "danger")
            return redirect(url_for("main.users"))

    if user.sessions:
        flash(
            "Akun tidak dapat dihapus karena masih memiliki riwayat analisis. "
            "Nonaktifkan akun agar aksesnya dihentikan tanpa menghapus riwayat.",
            "warning",
        )
        return redirect(url_for("main.users"))

    db.session.delete(user)
    db.session.commit()

    flash("Akun berhasil dihapus.", "success")
    return redirect(url_for("main.users"))
