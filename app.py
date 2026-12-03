import os
import hmac
import secrets
from datetime import datetime, timezone
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_from_directory, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "local-development-only-change-me")
uri = os.getenv("DATABASE_URL", "sqlite:///saltarutas.db")
if uri.startswith("postgres://"): uri = uri.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = uri
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)
login = LoginManager(app)
limiter = Limiter(get_remote_address, app=app, default_limits=[], storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"))
login.login_view = "admin_login"

@app.before_request
def protect_post_requests():
    if request.method == "POST":
        supplied = request.form.get("_csrf_token", "")
        expected = request.cookies.get("csrf_token", "")
        if not supplied or not expected or not hmac.compare_digest(supplied, expected):
            return "Solicitud rechazada: token de seguridad inválido. Recargá la página.", 400

@app.context_processor
def inject_csrf_token():
    from flask import g
    token = request.cookies.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        g.new_csrf_token = token
    else:
        g.new_csrf_token = None
    return {"csrf_token": token}

@app.after_request
def set_security_headers(response):
    from flask import g
    token = getattr(g, "new_csrf_token", None)
    if token:
        response.set_cookie("csrf_token", token, secure=request.is_secure, httponly=True, samesite="Lax")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "geolocation=(self)")
    return response

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="moderator", nullable=False)
    def set_password(self, value): self.password_hash = generate_password_hash(value)
    def check_password(self, value): return check_password_hash(self.password_hash, value)

class Report(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    incident_type = db.Column(db.String(80), nullable=False)
    route_name = db.Column(db.String(120), default="")
    location_name = db.Column(db.String(160), default="")
    description = db.Column(db.Text, nullable=False)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    status = db.Column(db.String(30), default="Pendiente", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    source = db.Column(db.String(255), default="Reporte ciudadano")

class Alert(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    description = db.Column(db.Text, nullable=False)
    zone = db.Column(db.String(160), default="")
    severity = db.Column(db.String(30), default="Información")
    source = db.Column(db.String(255), nullable=False)
    active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Audit(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    action = db.Column(db.String(100), nullable=False)
    detail = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

@login.user_loader
def load_user(uid): return db.session.get(User, int(uid))

def staff_only(fn):
    @wraps(fn)
    @login_required
    def wrapped(*args, **kwargs):
        if current_user.role not in ("admin", "operator", "moderator"):
            flash("No tenés permisos.", "error")
            return redirect(url_for("index"))
        return fn(*args, **kwargs)
    return wrapped

@app.route("/")
def index():
    reports = Report.query.filter(Report.status.in_(["En verificación", "Verificado"])).order_by(Report.created_at.desc()).limit(30).all()
    alerts = Alert.query.filter_by(active=True).order_by(Alert.created_at.desc()).limit(10).all()
    return render_template("index.html", reports=reports, alerts=alerts)

@app.route("/api/reports")
def api_reports():
    rows = Report.query.filter(Report.latitude.isnot(None), Report.longitude.isnot(None), Report.status.in_(["En verificación", "Verificado"])).all()
    response = jsonify([dict(id=r.id, type=r.incident_type, status=r.status, lat=r.latitude, lon=r.longitude, description=r.description[:200], route=r.route_name, location=r.location_name, created_at=r.created_at.isoformat() if r.created_at else None, source=r.source or "Reporte ciudadano") for r in rows])
    response.headers["Cache-Control"] = "no-store"
    return response

@app.route("/reportar", methods=["POST"])
@limiter.limit("5 per hour")
def reportar():
    if request.form.get("website", "").strip():
        return "Solicitud rechazada.", 400
    kind, desc = request.form.get("incident_type", "").strip(), request.form.get("description", "").strip()
    if not kind or len(desc) < 12:
        flash("Completá el tipo de incidente y una descripción de al menos 12 caracteres.", "error")
        return redirect(url_for("index") + "#reportar")
    raw_lat = request.form.get("latitude", "").strip()
    raw_lon = request.form.get("longitude", "").strip()
    if bool(raw_lat) != bool(raw_lon):
        flash("Para adjuntar una ubicación necesitamos latitud y longitud.", "error")
        return redirect(url_for("index") + "#reportar")
    try:
        lat = float(raw_lat) if raw_lat else None
        lon = float(raw_lon) if raw_lon else None
    except ValueError:
        flash("Las coordenadas recibidas no son válidas.", "error")
        return redirect(url_for("index") + "#reportar")
    if lat is not None and not (-26.5 <= lat <= -21.5 and -68.8 <= lon <= -62.0):
        flash("La ubicación no parece estar dentro de Salta. Revisala.", "error")
        return redirect(url_for("index") + "#reportar")
    db.session.add(Report(incident_type=kind[:80], route_name=request.form.get("route_name","")[:120],
        location_name=request.form.get("location_name","")[:160], description=desc[:3000],
        latitude=lat, longitude=lon, status="Pendiente"))
    db.session.commit()
    flash("Reporte recibido y pendiente de revisión. No representa un estado vial confirmado.", "success")
    return redirect(url_for("index") + "#reportar")

@app.route("/admin/login", methods=["GET", "POST"])
@limiter.limit("10 per 15 minutes", methods=["POST"])
def admin_login():
    if request.method == "POST":
        u = User.query.filter_by(username=request.form.get("username","").strip()).first()
        if u and u.check_password(request.form.get("password","")):
            login_user(u)
            return redirect(url_for("admin"))
        flash("Usuario o contraseña incorrectos.", "error")
    return render_template("login.html")

@app.route("/admin/logout", methods=["POST"])
@login_required
def admin_logout():
    logout_user()
    return redirect(url_for("index"))

@app.route("/admin")
@staff_only
def admin():
    reports = Report.query.order_by(Report.created_at.desc()).limit(150).all()
    alerts = Alert.query.order_by(Alert.created_at.desc()).limit(50).all()
    stats = [Report.query.count(), Report.query.filter_by(status="Pendiente").count(),
             Report.query.filter_by(status="En verificación").count(), Report.query.filter_by(status="Verificado").count()]
    return render_template("admin.html", reports=reports, alerts=alerts, stats=stats)

@app.route("/admin/report/<int:rid>", methods=["POST"])
@staff_only
def review_report(rid):
    r = db.get_or_404(Report, rid)
    status = request.form.get("status")
    if status not in {"Pendiente","En verificación","Verificado","Rechazado","Resuelto","Expirado"}:
        flash("Estado inválido.", "error")
    else:
        old = r.status
        r.status = status
        db.session.add(Audit(user_id=current_user.id, action="Cambio de estado", detail=f"Reporte {rid}: {old} → {status}"))
        db.session.commit()
        flash(f"Reporte #{rid} actualizado.", "success")
    return redirect(url_for("admin"))

@app.route("/admin/alert", methods=["POST"])
@staff_only
def new_alert():
    title, desc, source = (request.form.get(k,"").strip() for k in ("title","description","source"))
    if not title or not desc or not source:
        flash("Título, descripción y fuente son obligatorios.", "error")
    else:
        a = Alert(title=title[:160], description=desc[:2000], zone=request.form.get("zone","")[:160],
                  severity=request.form.get("severity","Información")[:30], source=source[:255])
        db.session.add(a)
        db.session.add(Audit(user_id=current_user.id, action="Creación de alerta", detail=title))
        db.session.commit()
        flash("Alerta creada. Confirmá su fuente y vigencia.", "success")
    return redirect(url_for("admin"))

@app.route("/admin/alert/<int:aid>/toggle", methods=["POST"])
@staff_only
def toggle_alert(aid):
    a = db.get_or_404(Alert, aid)
    a.active = not a.active
    db.session.add(Audit(user_id=current_user.id, action="Cambio de alerta", detail=f"Alerta {aid}: activa={a.active}"))
    db.session.commit()
    return redirect(url_for("admin"))

@app.route("/fuentes")
def fuentes(): return render_template("sources.html")

@app.route("/proyecto")
def proyecto(): return render_template("project.html")

@app.route("/service-worker.js")
def service_worker():
    response = send_from_directory("static", "sw.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response

@app.route("/health")
def health(): return jsonify(status="ok", service="SaltaRutas LIVE", timestamp_utc=datetime.now(timezone.utc).isoformat())

@app.cli.command("create-admin")
def create_admin():
    db.create_all()
    username, password = os.getenv("ADMIN_USERNAME"), os.getenv("ADMIN_PASSWORD")
    if not username or not password:
        raise SystemExit("Configurá ADMIN_USERNAME y ADMIN_PASSWORD antes de crear el administrador.")
    if User.query.filter_by(username=username).first():
        print("El administrador ya existe."); return
    u = User(username=username, role="admin")
    u.set_password(password)
    db.session.add(u); db.session.commit()
    print("Administrador creado.")

with app.app_context():
    db.create_all()
    # En Render, crear el administrador inicial automáticamente si aún no existe.
    # Nunca se sobrescribe la contraseña de una cuenta ya creada.
    admin_username = os.getenv("ADMIN_USERNAME")
    admin_password = os.getenv("ADMIN_PASSWORD")
    if admin_username and admin_password:
        existing_admin = User.query.filter_by(username=admin_username).first()
        if not existing_admin:
            initial_admin = User(username=admin_username, role="admin")
            initial_admin.set_password(admin_password)
            db.session.add(initial_admin)
            db.session.commit()

if __name__ == "__main__": app.run()
