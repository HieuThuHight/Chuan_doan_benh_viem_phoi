import os
import uuid
import hashlib
from datetime import datetime, timedelta

VN_OFFSET = timedelta(hours=7)  # Giờ Việt Nam = UTC+7

import numpy as np
from flask import Flask, render_template, request, redirect, url_for, flash, abort, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, login_required,
    logout_user, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

# ---------------------------------------------------------------------------
# Cấu hình cơ bản
# ---------------------------------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
MODEL_PATH = os.environ.get("MODEL_PATH", os.path.join(BASE_DIR, "model", "pneumonia_model.keras"))
ALLOWED_EXT = {"png", "jpg", "jpeg"}
IMG_SIZE = 224

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "doi-chuoi-nay-truoc-khi-deploy-that")
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", f"sqlite:///{os.path.join(BASE_DIR, 'app.db')}")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024  # 40MB / lượt tải (nhiều ảnh cùng lúc)

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Vui lòng đăng nhập để tiếp tục."

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


@app.template_filter("vntime")
def vntime_filter(dt, fmt="%d/%m/%Y %H:%M"):
    """Chuyển datetime UTC lưu trong DB sang giờ Việt Nam (UTC+7) để hiển thị."""
    if dt is None:
        return ""
    return (dt + VN_OFFSET).strftime(fmt)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(10), nullable=False, default="user")  # "user" | "admin"
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    scans = db.relationship("Scan", backref="owner", lazy=True, cascade="all, delete-orphan")

    def set_password(self, raw):
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw):
        return check_password_hash(self.password_hash, raw)

    @property
    def is_admin(self):
        return self.role == "admin"


class Scan(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    prediction = db.Column(db.String(20), nullable=False)   # "NORMAL" | "PNEUMONIA"
    confidence = db.Column(db.Float, nullable=False)        # 0..1
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    file_hash = db.Column(db.String(64), nullable=True)     # SHA-256 nội dung ảnh
    is_duplicate = db.Column(db.Boolean, nullable=False, default=False)
    duplicate_of_id = db.Column(db.Integer, db.ForeignKey("scan.id"), nullable=True)
    duplicate_of = db.relationship("Scan", remote_side=[id], backref="duplicates")


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# ---------------------------------------------------------------------------
# Model AI — load 1 lần, dùng lại nhiều lần (lazy load để app khởi động nhanh)
# ---------------------------------------------------------------------------
_model = None
_model_error = None


def get_model():
    global _model, _model_error
    if _model is not None or _model_error is not None:
        return _model
    try:
        from tensorflow.keras.models import load_model
        _model = load_model(MODEL_PATH)
    except Exception as exc:  # noqa: BLE001
        _model_error = str(exc)
    return _model


def predict_image(filepath):
    """Trả về (nhãn, độ tin cậy 0..1). Ném lỗi nếu model chưa sẵn sàng."""
    from tensorflow.keras.preprocessing import image as keras_image

    model = get_model()
    if model is None:
        raise RuntimeError(_model_error or "Model chưa được nạp. Hãy đặt file model vào thư mục /model.")

    img = keras_image.load_img(filepath, target_size=(IMG_SIZE, IMG_SIZE))
    arr = keras_image.img_to_array(img) / 255.0
    arr = np.expand_dims(arr, axis=0)

    raw = float(model.predict(arr, verbose=0)[0][0])
    if raw >= 0.5:
        return "PNEUMONIA", raw
    return "NORMAL", 1 - raw


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXT


def compute_file_hash(filepath):
    """Băm SHA-256 nội dung file — chỉ ảnh giống hệt 100% mới ra cùng 1 hash.
    Ảnh chỉ 'gần giống' (khác góc chụp, độ sáng, đã nén lại...) sẽ luôn ra hash
    khác nhau, nên sẽ không bao giờ bị báo trùng lặp nhầm."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Routes — Auth
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("admin_panel" if current_user.is_admin else "dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm", "")

        if len(username) < 3:
            flash("Tên đăng nhập cần ít nhất 3 ký tự.", "error")
        elif len(password) < 6:
            flash("Mật khẩu cần ít nhất 6 ký tự.", "error")
        elif password != confirm:
            flash("Mật khẩu xác nhận không khớp.", "error")
        elif User.query.filter_by(username=username).first():
            flash("Tên đăng nhập đã tồn tại.", "error")
        else:
            # Người dùng đầu tiên đăng ký tự động thành admin
            role = "admin" if User.query.count() == 0 else "user"
            user = User(username=username, role=role)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash("Tạo tài khoản thành công, mời bạn đăng nhập.", "success")
            return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()

        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("admin_panel" if user.is_admin else "dashboard"))
        flash("Tên đăng nhập hoặc mật khẩu không đúng.", "error")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Routes — User dashboard
# ---------------------------------------------------------------------------
@app.route("/dashboard", methods=["GET", "POST"])
@login_required
def dashboard():
    if request.method == "POST":
        uploaded = [f for f in request.files.getlist("xray") if f and f.filename]

        if not uploaded:
            flash("Bạn chưa chọn ảnh nào.", "error")
            return redirect(url_for("dashboard"))

        analyzed, duplicated, skipped = 0, 0, 0

        for file in uploaded:
            if not allowed_file(file.filename):
                skipped += 1
                continue

            ext = file.filename.rsplit(".", 1)[1].lower()
            stored_name = f"{uuid.uuid4().hex}.{ext}"
            path = os.path.join(app.config["UPLOAD_FOLDER"], stored_name)
            file.save(path)

            try:
                file_hash = compute_file_hash(path)
                # Chỉ so trùng trong phạm vi ảnh của chính user này
                original = (
                    Scan.query.filter_by(user_id=current_user.id, file_hash=file_hash)
                    .order_by(Scan.created_at.asc())
                    .first()
                )

                label, confidence = predict_image(path)
                scan = Scan(
                    user_id=current_user.id,
                    filename=stored_name,
                    prediction=label,
                    confidence=confidence,
                    file_hash=file_hash,
                    is_duplicate=original is not None,
                    duplicate_of_id=original.id if original else None,
                )
                db.session.add(scan)
                db.session.commit()

                analyzed += 1
                if original is not None:
                    duplicated += 1
            except Exception:  # noqa: BLE001
                db.session.rollback()
                skipped += 1

        parts = [f"Đã phân tích {analyzed} ảnh."]
        if duplicated:
            parts.append(f"⚠ {duplicated} ảnh trùng lặp 100% với ảnh đã tải trước đó (vẫn lưu & phân tích bình thường, xem đánh dấu bên dưới).")
        if skipped:
            parts.append(f"Bỏ qua {skipped} ảnh do sai định dạng hoặc lỗi.")
        flash(" ".join(parts), "error" if skipped and not analyzed else "success")

        return redirect(url_for("dashboard"))

    show_duplicates_only = request.args.get("filter") == "duplicates"
    query = Scan.query.filter_by(user_id=current_user.id)
    if show_duplicates_only:
        query = query.filter_by(is_duplicate=True)
    scans = query.order_by(Scan.created_at.desc()).all()
    return render_template("dashboard.html", scans=scans, show_duplicates_only=show_duplicates_only)


@app.route("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    # Chỉ chủ ảnh hoặc admin mới được xem
    scan = Scan.query.filter_by(filename=filename).first_or_404()
    if scan.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


# ---------------------------------------------------------------------------
# Routes — Admin
# ---------------------------------------------------------------------------
@app.route("/admin")
@login_required
def admin_panel():
    if not current_user.is_admin:
        abort(403)
    users = User.query.order_by(User.created_at.asc()).all()
    scans = Scan.query.order_by(Scan.created_at.desc()).limit(100).all()
    stats = {
        "total_users": User.query.count(),
        "total_scans": Scan.query.count(),
        "total_pneumonia": Scan.query.filter_by(prediction="PNEUMONIA").count(),
        "total_normal": Scan.query.filter_by(prediction="NORMAL").count(),
        "total_duplicates": Scan.query.filter_by(is_duplicate=True).count(),
    }
    return render_template("admin.html", users=users, scans=scans, stats=stats)


@app.route("/admin/user/<int:user_id>")
@login_required
def user_detail(user_id):
    if not current_user.is_admin:
        abort(403)
    user = User.query.get_or_404(user_id)
    show_duplicates_only = request.args.get("filter") == "duplicates"
    query = Scan.query.filter_by(user_id=user.id)
    if show_duplicates_only:
        query = query.filter_by(is_duplicate=True)
    scans = query.order_by(Scan.created_at.desc()).all()
    return render_template("user_detail.html", user=user, scans=scans, show_duplicates_only=show_duplicates_only)


@app.route("/admin/user/<int:user_id>/delete", methods=["POST"])
@login_required
def delete_user(user_id):
    if not current_user.is_admin:
        abort(403)
    if user_id == current_user.id:
        flash("Không thể tự xoá chính mình.", "error")
        return redirect(url_for("admin_panel"))
    user = User.query.get_or_404(user_id)
    db.session.delete(user)
    db.session.commit()
    flash(f"Đã xoá tài khoản {user.username}.", "success")
    return redirect(url_for("admin_panel"))


# ---------------------------------------------------------------------------
# Khởi tạo DB khi chạy trực tiếp
# ---------------------------------------------------------------------------
with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
