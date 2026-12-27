import os
from pathlib import Path
from flask import Flask
from flask_login import LoginManager
from flask_migrate import Migrate
from flask_wtf.csrf import CSRFProtect
from config import Config
from .extensions import db
from .models import User
from .routes import bp

login_manager = LoginManager()
login_manager.login_view = "main.login"
login_manager.login_message = "Silakan login untuk mengakses halaman ini."
csrf = CSRFProtect()
migrate = Migrate()


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:"):
        Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    Path(app.config["MODEL_FOLDER"]).mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    migrate.init_app(app, db)
    app.register_blueprint(bp)

    @login_manager.user_loader
    def load_user(user_id):
        try:
            return db.session.get(User, int(user_id))
        except (TypeError, ValueError):
            return None

    @app.errorhandler(413)
    def too_large(_error):
        return "Ukuran berkas melebihi batas unggahan Vercel (maksimum sekitar 4 MB pada konfigurasi ini).", 413

    with app.app_context():
        if os.getenv("AUTO_CREATE_DB", "true").lower() == "true":
            db.create_all()
        username = os.getenv("BOOTSTRAP_ADMIN_USERNAME", "").strip()
        email = os.getenv("BOOTSTRAP_ADMIN_EMAIL", "").strip().lower()
        password = os.getenv("BOOTSTRAP_ADMIN_PASSWORD", "")
        if username and email and password and not User.query.filter_by(username=username).first():
            from werkzeug.security import generate_password_hash
            db.session.add(User(username=username, email=email, role="admin",
                                password_hash=generate_password_hash(password)))
            db.session.commit()
    return app
