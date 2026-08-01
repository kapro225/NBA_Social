import os
import re
import time
import random
import functools
import threading
import socket
from collections import defaultdict
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify, abort
from flask_sqlalchemy import SQLAlchemy
from flask_bcrypt import Bcrypt
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_mail import Mail, Message
from flask_wtf import CSRFProtect
from dotenv import load_dotenv
from werkzeug.utils import secure_filename
from werkzeug.middleware.proxy_fix import ProxyFix
from sqlalchemy import inspect, text, func
import cloudinary
import cloudinary.uploader
import cloudinary.api


# Načtení proměnných prostředí ze souboru .env (do gitu se neverzuje)
load_dotenv()


# 1. Inicializace Flask aplikace
app = Flask(__name__)
# Důvěřuje proxy (Render/Heroku/Nginx) pro správnou IP klienta a HTTPS schéma
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

# --- KONFIGURACE ---
# Citlivé údaje se čtou POUZE z proměnných prostředí (viz soubor .env), nikdy ne z kódu.
def _env_required(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(
            f"Chybí proměnná prostředí {name}. Vytvoř soubor .env podle .env.example."
        )
    return value


app.config['SECRET_KEY'] = _env_required('SECRET_KEY')
app.config['SQLALCHEMY_DATABASE_URI'] = _env_required('DATABASE_URL')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# SSL připojení k databázi (vyžaduje Aiven). Zapne se proměnnou DB_SSL=true.
# Režim 'none' odpovídá Aivenovu "ssl-mode=REQUIRED" (šifrovaný tunel bez ověření CA).
engine_options = {'pool_pre_ping': True}  # automatické obnovení po nečinnosti / výpadku
if os.environ.get('DB_SSL', '').lower() in ('1', 'true', 'required', 'yes'):
    engine_options['connect_args'] = {'ssl': {'verify_mode': 'none'}}
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = engine_options

# E-mail: primárně SendGrid API (funguje i z Renderu, port 443).
# SMTP (Gmail) zůstává jako fallback pro lokální vývoj.
SENDGRID_API_KEY = os.environ.get('SENDGRID_API_KEY')
MAIL_FROM_EMAIL = os.environ.get('MAIL_FROM', 'kajaprochazka2@gmail.com')
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME', '')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD', '')
app.config['MAIL_SUPPRESS_SEND'] = False
app.config['TESTING'] = False

# Bezpečnost session a uploadů
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # max 100 MB upload
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('SESSION_COOKIE_SECURE', 'false').lower() == 'true'
app.config['WTF_CSRF_TIME_LIMIT'] = None

# Produkční nastavení (volitelné, přes proměnné prostředí)
# TRUSTED_HOSTS: čárkou oddělený seznam povolených domén, např. "hoopshub.cz,www.hoopshub.cz"
trusted_hosts = os.environ.get('TRUSTED_HOSTS', '').strip()
if trusted_hosts:
    app.config['TRUSTED_HOSTS'] = [h.strip() for h in trusted_hosts.split(',') if h.strip()]
# PREFERRED_URL_SCHEME: 'https', pokud HTTPS terminuje mimo aplikaci (defaultní je 'http' pro lokál)
app.config['PREFERRED_URL_SCHEME'] = os.environ.get('PREFERRED_URL_SCHEME', 'http')

# Konfigurace Cloudinary (úložiště videí a fotek)
CLOUDINARY_CLOUD_NAME = os.environ.get('CLOUDINARY_CLOUD_NAME')
CLOUDINARY_API_KEY = os.environ.get('CLOUDINARY_API_KEY')
CLOUDINARY_API_SECRET = os.environ.get('CLOUDINARY_API_SECRET')
if CLOUDINARY_CLOUD_NAME:
    cloudinary.config(
        cloud_name=CLOUDINARY_CLOUD_NAME,
        api_key=CLOUDINARY_API_KEY,
        api_secret=CLOUDINARY_API_SECRET,
        secure=True,
    )

# Fallback avatar (když uživatel nemá nahranou profilovku)
DEFAULT_AVATAR_URL = 'https://cdn.pixabay.com/photo/2015/10/05/22/37/blank-profile-picture-973460_1280.png'

# 2. Inicializace doplňků
db = SQLAlchemy(app)
bcrypt = Bcrypt(app)
mail = Mail(app)
csrf = CSRFProtect(app)

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Pro přístup k této stránce se musíte přihlásit.'
login_manager.login_message_category = 'danger'

# Konfigurace pro nahrávání profilovek a obsahu
UPLOAD_FOLDER = 'static/uploads'
CONTENT_UPLOAD_SUBFOLDER = 'posts'
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'mp4', 'webm', 'mov'}
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['CONTENT_UPLOAD_FOLDER'] = os.path.join(UPLOAD_FOLDER, CONTENT_UPLOAD_SUBFOLDER)


# --- DATABÁZOVÉ MODELY (SQLAlchemy) ---

class User(UserMixin, db.Model):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.Enum('user', 'creator', 'admin'), default='user', nullable=False)
    status = db.Column(db.Enum('active', 'banned'), default='active', nullable=False)
    verification_code = db.Column(db.String(6), nullable=True)
    is_verified = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Vztahy (Relationships)
    posts = db.relationship('Post', backref='author', lazy=True, cascade="all, delete-orphan")
    likes = db.relationship('Like', backref='user', lazy=True, cascade="all, delete-orphan")
    comments = db.relationship('Comment', backref='user', lazy=True, cascade="all, delete-orphan")
    reports_filed = db.relationship('Report', backref='reporter', lazy=True, cascade="all, delete-orphan")
    notifications = db.relationship('Notification', backref='recipient', lazy=True, cascade="all, delete-orphan")

    bio = db.Column(db.String(160), default='')
    profile_pic = db.Column(db.String(200), default='default.png')


class Post(db.Model):
    __tablename__ = 'posts'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    type = db.Column(db.Enum('video', 'image'), nullable=False)
    file_url = db.Column(db.String(255), nullable=False)  
    caption = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Vztahy
    likes = db.relationship('Like', backref='post', lazy=True, cascade="all, delete-orphan")
    comments = db.relationship('Comment', backref='post', lazy=True, cascade="all, delete-orphan")
    reports = db.relationship('Report', backref='post', lazy=True, cascade="all, delete-orphan")


class Like(db.Model):
    __tablename__ = 'likes'
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)

    __table_args__ = (db.UniqueConstraint('post_id', user_id, name='unique_post_user_like'),)


class Comment(db.Model):
    __tablename__ = 'comments'
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    comment_text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    reports = db.relationship('Report', backref='comment', lazy=True, cascade="all, delete-orphan", foreign_keys='Report.comment_id')


class Report(db.Model):
    __tablename__ = 'reports'
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey('posts.id', ondelete='CASCADE'), nullable=False)
    comment_id = db.Column(db.Integer, db.ForeignKey('comments.id', ondelete='CASCADE'), nullable=True)
    reporter_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    status = db.Column(db.Enum('pending', 'resolved_deleted', 'resolved_dismissed'), default='pending', nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Notification(db.Model):
    __tablename__ = 'notifications'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    category = db.Column(db.String(30), default='system', nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


# --- FLASK LOGIN USER LOADER ---
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


@app.before_request
def enforce_banned_status():
    if current_user.is_authenticated and current_user.status == 'banned':
        allowed_endpoints = {'logout', 'login', 'banned', 'static'}
        if request.endpoint not in allowed_endpoints:
            flash('BYL JSTE ZABANNOVAN', 'danger')
            return redirect(url_for('banned'))


@app.after_request
def set_security_headers(response):
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    response.headers['X-XSS-Protection'] = '1; mode=block'
    cloudinary_src = 'https://res.cloudinary.com ' if CLOUDINARY_CLOUD_NAME else ''
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
        "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com; "
        "img-src 'self' data: " + cloudinary_src + "; "
        "media-src 'self' " + cloudinary_src + "; "
        "connect-src 'self'; "
        "frame-ancestors 'self'"
    )
    return response


@app.errorhandler(413)
def file_too_large(e):
    flash('Soubor je příliš velký. Maximální velikost je 100 MB.', 'danger')
    return redirect(request.referrer or url_for('index'))


# Jednoduchý rate limiting (in-memory, podle IP) proti brute-force útokům
_attempts = defaultdict(list)

def rate_limit(max_attempts=5, window_seconds=900):
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = (request.endpoint, request.remote_addr or 'unknown')
            now = time.time()
            _attempts[key] = [t for t in _attempts[key] if now - t < window_seconds]
            if request.method == 'POST' and len(_attempts[key]) >= max_attempts:
                flash(f'Příliš mnoho pokusů. Zkus to znovu za {window_seconds // 60} min.', 'danger')
                return redirect(request.referrer or url_for('index'))
            result = fn(*args, **kwargs)
            if request.method == 'POST':
                _attempts[key].append(now)
            return result
        return wrapper
    return decorator


EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
CODE_EXPIRY_SECONDS = 600  # ověřovací / resetovací kód platí 10 minut


def _code_is_expired(created_at):
    if created_at is None:
        return True
    return (int(time.time()) - created_at) > CODE_EXPIRY_SECONDS


def ensure_report_comment_column():
    inspector = inspect(db.engine)
    if not inspector.has_table('reports'):
        return

    columns = [col['name'] for col in inspector.get_columns('reports')]
    if 'comment_id' not in columns:
        with db.engine.connect() as conn:
            conn.execute(text('ALTER TABLE reports ADD COLUMN comment_id INT NULL'))
            try:
                conn.execute(text(
                    'ALTER TABLE reports ADD CONSTRAINT fk_reports_comment_id '
                    'FOREIGN KEY (comment_id) REFERENCES comments(id) ON DELETE CASCADE'
                ))
            except Exception:
                pass


# --- POMOCNÉ FUNKCE (VALIDACE A E-MAIL) ---
def is_password_valid(password):
    if len(password) < 8:
        return False, "Heslo musí mít alespoň 8 znaků."
    if not re.search(r"[!@#$%^&*(),.?\":{}|<>]", password):
        return False, "Heslo musí obsahovat alespoň jeden speciální znak."
    return True, ""

def _send_email_async(email, subject, body_text, body_html):
    """Odešle e-mail na pozadí, aby request nikdy nezablokoval."""
    def _send():
        try:
            if SENDGRID_API_KEY:
                _send_via_sendgrid(email, subject, body_text, body_html)
            else:
                _send_via_smtp(email, subject, body_text, body_html)
        except Exception:
            app.logger.exception('Chyba při odesílání e-mailu (na pozadí)')
    threading.Thread(target=_send, daemon=True).start()


def _send_via_sendgrid(email, subject, body_text, body_html):
    """Odešle e-mail přes SendGrid HTTP API (port 443 -> funguje i na Renderu)."""
    import json
    import urllib.request

    payload = {
        "personalizations": [{"to": [{"email": email}]}],
        "from": {"email": MAIL_FROM_EMAIL, "name": "HoopsHub"},
        "subject": subject,
        "content": [
            {"type": "text/plain", "value": body_text},
            {"type": "text/html", "value": body_html},
        ],
    }
    req = urllib.request.Request(
        "https://api.sendgrid.com/v3/mail/send",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + SENDGRID_API_KEY,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status >= 300:
            raise RuntimeError("SendGrid odpověděl statusem %d" % resp.status)


def _send_via_smtp(email, subject, body_text, body_html):
    """Fallback přes SMTP (Gmail) — primárně pro lokální vývoj."""
    previous_timeout = socket.getdefaulttimeout()
    previous_getaddrinfo = socket.getaddrinfo
    socket.setdefaulttimeout(30)
    socket.getaddrinfo = lambda *a, **kw: [
        r for r in previous_getaddrinfo(*a, **kw) if r[0] == socket.AF_INET
    ]
    try:
        with app.app_context():
            msg = Message(subject, sender=app.config['MAIL_USERNAME'], recipients=[email])
            msg.body = body_text
            msg.html = body_html
            mail.send(msg)
    finally:
        socket.getaddrinfo = previous_getaddrinfo
        socket.setdefaulttimeout(previous_timeout)


def send_verification_email(email, code):
    subject = "Ověření účtu – NBA Social"
    body = f"Tvůj ověřovací kód pro NBA Social je: {code}\n\nKód vyprší za 10 minut. E-mail nepřišel? Zkontroluj složku spam."
    html = f"""
    <html>
    <body style="font-family: Arial, sans-serif; background-color: #f3f4f6; padding: 20px;">
        <div style="max-width: 500px; margin: 0 auto; background: white; padding: 30px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.05);">
            <h2 style="color: #1d4ed8; text-align: center;">NBA Social 🏀</h2>
            <p style="font-size: 16px; color: #374151;">Vítej v komunitě! Pro dokončení registrace zadej tento kód:</p>
            <div style="background-color: #eff6ff; padding: 15px; border-radius: 8px; text-align: center; font-size: 32px; font-weight: bold; color: #2563eb; letter-spacing: 5px;">
                {code}
            </div>
            <p style="font-size: 12px; color: #9ca3af; margin-top: 25px; text-align: center;">Kód vyprší za 10 minut.</p>
            <p style="font-size: 12px; color: #9ca3af; text-align: center; margin-top: 10px;">E-mail nepřišel? Zkontroluj složku spam.</p>
        </div>
    </body>
    </html>
    """
    _send_email_async(email, subject, body, html)


def send_password_reset_email(email, code):
    subject = "Obnova hesla – NBA Social"
    body = f"Tvůj kód pro obnovu hesla je: {code}\n\nE-mail nepřišel? Zkontroluj složku spam."
    html = f"""
    <html>
    <body style="font-family: Arial, sans-serif; background-color: #f3f4f6; padding: 20px;">
        <div style="max-width: 500px; margin: 0 auto; background: white; padding: 30px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.05);">
            <h2 style="color: #ea580c; text-align: center;">Obnova hesla 🏀</h2>
            <p>Zaznamenali jsme žádost o resetování hesla. Zadej tento kód v aplikaci:</p>
            <div style="background-color: #fff7ed; padding: 15px; border-radius: 8px; text-align: center; font-size: 32px; font-weight: bold; color: #ea580c; letter-spacing: 5px;">
                {code}
            </div>
        </div>
    </body>
    </html>
    """
    _send_email_async(email, subject, body, html)


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# --- CLOUDINARY POMOCNÉ FUNKCE (úložiště médií) ---

def cloudinary_enabled():
    return bool(CLOUDINARY_CLOUD_NAME)


def cloudinary_upload(file_stream, folder, resource_type='auto'):
    """Nahraje soubor na Cloudinary a vrátí (secure_url, public_id)."""
    response = cloudinary.uploader.upload(
        file_stream,
        folder=folder,
        resource_type=resource_type,
        overwrite=True,
    )
    return response.get('secure_url'), response.get('public_id')


def cloudinary_public_id_from_url(url):
    """Vytáhne public_id z Cloudinary URL (https://res.cloudinary.com/x/{type}/upload/v1234/folder/id.ext)."""
    marker = '/upload/'
    idx = url.find(marker)
    if idx == -1:
        return None
    rest = url[idx + len(marker):]
    rest = re.sub(r'^v\d+/', '', rest)
    rest = rest.split('?')[0]
    return rest.rsplit('.', 1)[0]


def cloudinary_delete(url, resource_type='image'):
    """Smaže soubor z Cloudinary podle jeho URL."""
    if not url or not url.startswith('http'):
        return
    public_id = cloudinary_public_id_from_url(url)
    if not public_id:
        return
    try:
        cloudinary.uploader.destroy(public_id, resource_type=resource_type)
    except Exception:
        app.logger.exception('Chyba při mazání souboru z Cloudinary')


def delete_media_file(url, resource_type='image'):
    """Smaže médium bez ohledu na to, kde je uložené (Cloudinary nebo lokální disk)."""
    if not url:
        return
    if url.startswith('http'):
        if cloudinary_enabled():
            cloudinary_delete(url, resource_type=resource_type)
        return
    try:
        file_path = url.lstrip('/')
        if os.path.exists(file_path):
            os.remove(file_path)
    except Exception:
        pass


@app.template_filter('avatar')
def avatar_filter(profile_pic):
    """Vrátí URL profilovky (Cloudinary URL, lokální cesta nebo fallback)."""
    if profile_pic and profile_pic != 'default.png':
        if profile_pic.startswith('http'):
            return profile_pic
        return url_for('static', filename='uploads/' + profile_pic)
    return DEFAULT_AVATAR_URL


@app.template_filter('poster')
def poster_filter(file_url):
    """Vrátí miniaturu (poster) videa z Cloudinary, jinak prázdný řetězec."""
    if not file_url or 'res.cloudinary.com' not in file_url or '/video/upload/' not in file_url:
        return ''
    marker = '/upload/'
    idx = file_url.find(marker)
    if idx == -1:
        return ''
    version = re.match(r'v\d+/', file_url[idx + len(marker):])
    version_part = version.group(0) if version else ''
    public_id = cloudinary_public_id_from_url(file_url)
    if not public_id:
        return ''
    return f"{file_url[:idx]}/upload/so_auto,w_600,f_jpg/{version_part}{public_id}.jpg"

# --- AUTHENTICATION ROUTES ---
@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        
        if not username or not email or not password:
            flash('Vyplň všechna pole.', 'danger')
            return redirect(url_for('register'))
        
        if not EMAIL_RE.match(email):
            flash('Zadej platnou e-mailovou adresu.', 'danger')
            return redirect(url_for('register'))
        
        is_valid, error_msg = is_password_valid(password)
        if not is_valid:
            flash(error_msg, 'danger')
            return redirect(url_for('register'))
        
        if User.query.filter_by(username=username).first():
            flash(f'Uživatelské jméno „{username}" je už zabrané. Zkus jiné.', 'danger')
            return redirect(url_for('register'))

        if User.query.filter_by(email=email).first():
            flash(f'Na e-mail „{email}" už existuje účet. Zkus se přihlásit.', 'danger')
            return redirect(url_for('register'))
        
        code = str(random.randint(100000, 999999))
        hashed_pw = bcrypt.generate_password_hash(password).decode('utf-8')
        
        new_user = User(username=username, email=email, password_hash=hashed_pw, verification_code=code)
        db.session.add(new_user)
        db.session.commit()
        
        session['verify_user_id'] = new_user.id
        session['verify_code_created'] = int(time.time())
        send_verification_email(email, code)
        flash('Registrace úspěšná. Zadej ověřovací kód z e-mailu.', 'success')
        return redirect(url_for('verify_code'))
            
    return render_template('register.html')


@app.route('/verify', methods=['GET', 'POST'])
@rate_limit(max_attempts=5, window_seconds=900)
def verify_code():
    user_id = session.get('verify_user_id')
    if not user_id:
        return redirect(url_for('register'))
        
    user = User.query.get(user_id)
    if not user:
        return redirect(url_for('register'))

    if request.method == 'POST':
        if _code_is_expired(session.get('verify_code_created')):
            session.pop('verify_user_id', None)
            session.pop('verify_code_created', None)
            flash('Platnost ověřovacího kódu vypršela. Registruj se znovu.', 'danger')
            return redirect(url_for('register'))

        code = request.form.get('code', '').strip()
        if user.verification_code == code:
            user.is_verified = True
            user.verification_code = None  
            db.session.commit()
            session.pop('verify_user_id', None)
            flash('Účet byl úspěšně ověřen! Nyní se můžeš přihlásit.', 'success')
            return redirect(url_for('login'))
        else:
            flash('Zadal jsi nesprávný kód.', 'danger')
            
    return render_template('verify.html')


@app.route('/login', methods=['GET', 'POST'])
@rate_limit(max_attempts=5, window_seconds=900)
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        user = User.query.filter_by(username=username).first()
        
        if user and bcrypt.check_password_hash(user.password_hash, password):
            if user.status == 'banned':
                flash('Tvůj účet byl zablokován administrátorem za porušení podmínek.', 'danger')
                return redirect(url_for('login'))
                
            if not user.is_verified:
                session['verify_user_id'] = user.id
                flash('Tvůj účet ještě není ověřený. Nejprve zadej kód.', 'warning')
                return redirect(url_for('verify_code'))
                
            login_user(user)
            flash(f'Vítej zpět, {username}! 🏀', 'success')
            return redirect(url_for('index'))
        else:
            flash('Nesprávné uživatelské jméno nebo heslo.', 'danger')
            
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Byl jsi úspěšně odhlášen.', 'success')
    return redirect(url_for('login'))

# --- ROUTY PRO OBNOVU HESLA ---

@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        if not EMAIL_RE.match(email):
            flash('Pokud e-mail existuje, poslali jsme ti ověřovací kód.', 'danger')
            return redirect(url_for('forgot_password'))

        user = User.query.filter_by(email=email).first()
        
        if user:
            code = str(random.randint(100000, 999999))
            user.verification_code = code
            db.session.commit()
            send_password_reset_email(email, code)
            
            session['reset_user_id'] = user.id
            session['reset_code_created'] = int(time.time())
            flash('Kód pro obnovu hesla byl odeslán na tvůj e-mail.', 'success')
            return redirect(url_for('reset_verify'))
        else:
            flash('Pokud e-mail existuje, poslali jsme ti ověřovací kód.', 'danger')
            
    return render_template('forgot_password.html')


@app.route('/reset-verify', methods=['GET', 'POST'])
@rate_limit(max_attempts=5, window_seconds=900)
def reset_verify():
    user_id = session.get('reset_user_id')
    if not user_id:
        return redirect(url_for('forgot_password'))
        
    user = User.query.get(user_id)
    
    if request.method == 'POST':
        if user is None or _code_is_expired(session.get('reset_code_created')):
            session.pop('reset_user_id', None)
            session.pop('reset_code_created', None)
            flash('Platnost resetovacího kódu vypršela. Vyžádej si nový kód.', 'danger')
            return redirect(url_for('forgot_password'))

        code = request.form.get('code', '').strip()
        if user.verification_code == code:
            flash('Kód byl úspěšně ověřen. Nyní zadej nové heslo.', 'success')
            return redirect(url_for('new_password'))
        else:
            flash('Zadal jsi nesprávný kód.', 'danger')
            
    return render_template('reset_verify.html')


@app.route('/new-password', methods=['GET', 'POST'])
@rate_limit(max_attempts=5, window_seconds=900)
def new_password():
    user_id = session.get('reset_user_id')
    if not user_id:
        return redirect(url_for('forgot_password'))
        
    user = User.query.get(user_id)
    
    if request.method == 'POST':
        password = request.form.get('password', '')
        
        is_valid, error_msg = is_password_valid(password)
        if not is_valid:
            flash(error_msg, 'danger')
            return redirect(url_for('new_password'))
            
        if user:
            # FIX: Změněno z generate_password_hash na jednotné bcrypt řešení
            user.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')
            user.verification_code = None  
            db.session.commit()
            session.pop('reset_user_id', None)
            flash('Tvé heslo bylo úspěšně změněno. Můžeš se přihlásit.', 'success')
            return redirect(url_for('login'))
            
    return render_template('new_password.html')


@app.route('/resend-code', methods=['POST'])
def resend_code():
    user_id = session.get('verify_user_id')
    if not user_id:
        flash('Relace vypršela, registruj se znovu.', 'danger')
        return redirect(url_for('register'))
        
    user = User.query.get(user_id)
    if user:
        code = str(random.randint(100000, 999999))
        user.verification_code = code
        session['verify_code_created'] = int(time.time())
        db.session.commit()
        send_verification_email(user.email, code)
        flash('Nový ověřovací kód byl odeslán na tvůj e-mail.', 'success')
            
    return redirect(url_for('verify_code'))


# --- HLAVNÍ STRÁNKA (FEED) ---
@app.route('/')
@login_required
def index():
    q = request.args.get('q', '').strip()
    tab = request.args.get('tab', 'trending')

    if q:
        posts = search_posts(q)
        active_tab = None
    elif tab == 'trending':
        posts = Post.query.outerjoin(Like).group_by(Post.id).order_by(
            func.count(Like.id).desc(), Post.created_at.desc()
        ).all()
        active_tab = 'trending'
    else:
        posts = Post.query.order_by(Post.created_at.desc()).all()
        active_tab = 'newest'

    liked_post_ids = [like.post_id for like in current_user.likes]
    unread_notifications_count = get_unread_notifications_count()
    
    return render_template('index.html', posts=posts, liked_post_ids=liked_post_ids, unread_notifications_count=unread_notifications_count, active_tab=active_tab, search_query=q)


# --- ROUTA PRO LAJKOVÁNÍ ---
@app.route('/like/<int:post_id>', methods=['POST'])
@login_required
def like_post(post_id):
    existing_like = Like.query.filter_by(post_id=post_id, user_id=current_user.id).first()
    if existing_like:
        db.session.delete(existing_like)
        db.session.commit()
    else:
        new_like = Like(post_id=post_id, user_id=current_user.id)
        db.session.add(new_like)
        db.session.commit()

    next_url = request.form.get('next_url') or request.referrer
    if next_url and next_url.startswith('/') and not next_url.startswith('//'):
        return redirect(next_url)
    return redirect(url_for('index'))


# --- ROUTA PRO PŘIDÁNÍ KOMENTÁŘE ---
@app.route('/comment/<int:post_id>', methods=['POST'])
@login_required
def add_comment(post_id):
    text = request.form.get('comment_text', '').strip()
    if text:
        new_comment = Comment(post_id=post_id, user_id=current_user.id, comment_text=text)
        db.session.add(new_comment)
        db.session.commit()
    return redirect(url_for('index'))


@app.route('/comment/<int:comment_id>/delete', methods=['POST'])
@login_required
def delete_comment(comment_id):
    if not is_admin_user():
        flash('Přístup omezen na administrátory.', 'danger')
        return redirect(url_for('index'))

    comment = Comment.query.get_or_404(comment_id)
    post_id = comment.post_id
    user_id = comment.user_id
    db.session.delete(comment)
    db.session.commit()

    create_notification(user_id, 'Tvůj komentář byl smazán administrátorem. Dodržuj prosím pravidla komunity.', category='content')
    flash('Komentář byl smazán.', 'success')
    return redirect(url_for('view_post', post_id=post_id))


def get_unread_notifications_count():
    if current_user.is_authenticated:
        return Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return 0


def create_notification(user_id, message, category='system'):
    if not message or not user_id:
        return
    notification = Notification(user_id=user_id, message=message, category=category)
    db.session.add(notification)
    db.session.commit()


def create_admin_notifications(message, category='warning'):
    admin_users = User.query.filter_by(role='admin').all()
    for admin in admin_users:
        create_notification(admin.id, message, category=category)


def is_admin_user():
    return current_user.is_authenticated and current_user.role == 'admin'


@app.route('/notifications')
@login_required
def notifications():
    notifications = Notification.query.filter_by(user_id=current_user.id).order_by(Notification.created_at.desc()).all()
    for note in notifications:
        if not note.is_read:
            note.is_read = True
    db.session.commit()
    return render_template('notifications.html', notifications=notifications, unread_notifications_count=0)


@app.route('/api/notifications/unread-count')
@login_required
def api_unread_notifications():
    return jsonify({'count': get_unread_notifications_count()})


@app.route('/notification/<int:notification_id>/delete', methods=['POST'])
@login_required
def delete_notification(notification_id):
    note = Notification.query.filter_by(id=notification_id, user_id=current_user.id).first_or_404()
    db.session.delete(note)
    db.session.commit()
    flash('Notifikace byla smazána.', 'success')
    return redirect(url_for('notifications'))


@app.route('/notifications/clear', methods=['POST'])
@login_required
def clear_notifications():
    Notification.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    flash('Všechny notifikace byly smazány.', 'success')
    return redirect(url_for('notifications'))


@app.route('/admin/notify', methods=['POST'])
@login_required
def admin_send_notification():
    if not is_admin_user():
        flash('Přístup omezen na administrátory.', 'danger')
        return redirect(url_for('admin_dashboard'))

    user_id = request.form.get('user_id', type=int)
    message = request.form.get('message', '').strip()

    if not user_id or not message:
        flash('Vyber uživatele a napiš text notifikace.', 'danger')
        return redirect(url_for('admin_dashboard', tab='users'))

    create_notification(user_id, message, category='warning')
    flash('Notifikace byla odeslána.', 'success')
    return redirect(url_for('admin_dashboard', tab='users'))


@app.route('/report/post/<int:post_id>', methods=['GET', 'POST'])
@login_required
def report_post(post_id):
    post = Post.query.get_or_404(post_id)
    if post.user_id == current_user.id:
        flash('Nemůžete nahlásit vlastní příspěvek.', 'danger')
        return redirect(url_for('view_post', post_id=post_id))

    if request.method == 'POST':
        reason = request.form.get('reason')
        custom_reason = request.form.get('custom_reason', '').strip()

        if not reason:
            flash('Vyber prosím důvod nahlášení.', 'danger')
            return redirect(url_for('report_post', post_id=post_id))

        if reason == 'Jiné':
            if not custom_reason:
                flash('Popiš prosím důvod nahlášení.', 'danger')
                return redirect(url_for('report_post', post_id=post_id))
            reason = custom_reason

        new_report = Report(post_id=post.id, reporter_id=current_user.id, reason=reason)
        db.session.add(new_report)
        db.session.commit()
        create_admin_notifications(f"Nové nahlášení příspěvku od {current_user.username}: {reason}", category='report')
        flash('Nahlášení bylo odesláno. Děkujeme za upozornění.', 'success')
        return redirect(url_for('view_post', post_id=post_id))

    return render_template('report.html', target='post', post=post)


@app.route('/report/comment/<int:comment_id>', methods=['GET', 'POST'])
@login_required
def report_comment(comment_id):
    comment = Comment.query.get_or_404(comment_id)
    if comment.user_id == current_user.id:
        flash('Nemůžete nahlásit vlastní komentář.', 'danger')
        return redirect(url_for('index'))

    if request.method == 'POST':
        reason = request.form.get('reason')
        custom_reason = request.form.get('custom_reason', '').strip()

        if not reason:
            flash('Vyber prosím důvod nahlášení.', 'danger')
            return redirect(url_for('report_comment', comment_id=comment_id))

        if reason == 'Jiné':
            if not custom_reason:
                flash('Popiš prosím důvod nahlášení.', 'danger')
                return redirect(url_for('report_comment', comment_id=comment_id))
            reason = custom_reason

        new_report = Report(post_id=comment.post_id, comment_id=comment.id, reporter_id=current_user.id, reason=reason)
        db.session.add(new_report)
        db.session.commit()
        create_admin_notifications(f"Nové nahlášení komentáře od {current_user.username}: {reason}", category='report')
        flash('Nahlášení bylo odesláno. Děkujeme za upozornění.', 'success')
        return redirect(url_for('index'))

    return render_template('report.html', target='comment', comment=comment)


@app.route('/admin')
@login_required
def admin_dashboard():
    if not is_admin_user():
        flash('Přístup omezen na administrátory.', 'danger')
        return redirect(url_for('index'))

    active_tab = request.args.get('tab', 'users')
    users = User.query.order_by(User.created_at.desc()).all()
    posts = Post.query.order_by(Post.created_at.desc()).all()
    reports = Report.query.order_by(Report.created_at.desc()).all()
    return render_template('admin.html', users=users, posts=posts, reports=reports, active_tab=active_tab)

@app.route('/admin/report/<int:report_id>/action', methods=['POST'])
@login_required
def admin_report_action(report_id):
    if not is_admin_user():
        flash('Přístup omezen na administrátory.', 'danger')
        return redirect(url_for('index'))

    report = Report.query.get_or_404(report_id)
    action = request.form.get('action')

    if action == 'dismiss':
        report.status = 'resolved_dismissed'
        db.session.commit()
        flash('Nahlášení bylo označeno jako vyřešené.', 'success')
    elif action == 'delete_content':
        notify_reason = request.form.get('notify_reason', '').strip()
        target_user_id = None
        default_message = 'Tvůj obsah byl smazán administrátorem. Dodržuj prosím pravidla komunity.'

        if report.comment_id:
            comment = Comment.query.get(report.comment_id)
            if comment:
                target_user_id = comment.user_id
                db.session.delete(comment)
                default_message = 'Tvůj komentář byl smazán administrátorem. Dodržuj prosím pravidla komunity.'
        else:
            post = Post.query.get(report.post_id)
            if post:
                target_user_id = post.user_id
                file_resource_type = 'video' if post.type == 'video' else 'image'
                delete_media_file(post.file_url, resource_type=file_resource_type)
                db.session.delete(post)
                default_message = 'Tvůj příspěvek byl smazán administrátorem. Dodržuj prosím pravidla komunity.'

        report.status = 'resolved_deleted'
        db.session.commit()
        if target_user_id:
            create_notification(target_user_id, notify_reason or default_message, category='content')
        flash('Obsah byl smazán a nahlášení vyřešeno.', 'success')
    else:
        flash('Neplatná akce.', 'danger')

    return redirect(url_for('admin_dashboard', tab='reports'))


@app.route('/admin/banned/<int:user_id>', methods=['POST'])
@login_required
def admin_toggle_user_status(user_id):
    if not is_admin_user():
        flash('Přístup omezen na administrátory.', 'danger')
        return redirect(url_for('index'))

    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash('Nemůžeš změnit status svého vlastního účtu.', 'warning')
        return redirect(url_for('admin_dashboard', tab='users'))

    action = request.form.get('action')
    if action == 'ban':
        user.status = 'banned'
        flash(f'Uživatel {user.username} byl zabanován.', 'success')
    elif action == 'unban':
        user.status = 'active'
        flash(f'Uživatel {user.username} byl odbanován.', 'success')
    else:
        flash('Neplatná akce.', 'danger')
        return redirect(url_for('admin_dashboard', tab='users'))

    db.session.commit()
    return redirect(url_for('admin_dashboard', tab='users'))


@app.route('/banned')
@login_required
def banned():
    if current_user.status != 'banned':
        return redirect(url_for('index'))
    return render_template('banned.html')


@app.route('/become-creator', methods=['GET', 'POST'])
@login_required
def become_creator():
    if current_user.role in ['creator', 'admin']:
        flash('Již máš roli Creator nebo Admin.', 'warning')
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        current_user.role = 'creator'
        db.session.commit()
        flash('Gratulujeme! Stal jsi se Creatorem. Nyní můžeš nahrávat své NBA edity! 🏀', 'success')
        return redirect(url_for('index'))
        
    return render_template('creator_terms.html')


# --- ÚPRAVA: NAHRÁVÁNÍ PŘÍSPĚVKŮ S TAGOVÁNÍM HRÁČŮ ---
@app.route('/upload', methods=['GET', 'POST'])
@login_required
def upload():
    # Kontrola role, zda uživatel vůbec může nahrávat
    if current_user.role not in ['creator', 'admin']:
        flash('Pro nahrávání příspěvků musíš mít roli Creator.', 'danger')
        return redirect(url_for('index'))

    if request.method == 'POST':
        caption = request.form.get('caption', '')
        file = request.files.get('content_file')

        if not file or file.filename == '':
            flash('Musíš vybrat soubor (obrázek nebo video).', 'danger')
            return redirect(request.url)

        if not allowed_file(file.filename):
            flash('Nepovolený formát souboru. Povolené: PNG, JPG, JPEG, GIF, MP4, WEBM, MOV.', 'danger')
            return redirect(request.url)

        filename = secure_filename(file.filename)
        file_extension = filename.rsplit('.', 1)[-1].lower()
        post_type = 'video' if file_extension in {'mp4', 'webm', 'mov'} else 'image'

        try:
            if cloudinary_enabled():
                # Nahrání přímo na Cloudinary (video nebo obrázek)
                stem = os.path.splitext(filename)[0]
                unique_name = f"{int(datetime.utcnow().timestamp())}_{stem}"
                file_url, _public_id = cloudinary_upload(
                    file.stream,
                    folder='hoopshub/posts',
                    resource_type='video' if post_type == 'video' else 'image',
                )
            else:
                # Lokální uložení (vývojový režim)
                upload_folder = os.path.join('static', 'uploads')
                os.makedirs(upload_folder, exist_ok=True)
                unique_filename = f"{int(datetime.utcnow().timestamp())}_{filename}"
                file_path_on_disk = os.path.join(upload_folder, unique_filename)
                file.save(file_path_on_disk)
                file_url = f"/static/uploads/{unique_filename}"

            new_post = Post(
                user_id=current_user.id,
                type=post_type,
                file_url=file_url,
                caption=caption,
                created_at=datetime.utcnow()
            )
            db.session.add(new_post)
            db.session.commit()

            flash('Příspěvek byl úspěšně nahrán!', 'success')
            return redirect(url_for('index'))

        except Exception:
            db.session.rollback()
            # Pokud se něco nepovedlo, smažeme nahraný soubor, ať tu nestraší
            if not cloudinary_enabled():
                try:
                    if os.path.exists(file_path_on_disk):
                        os.remove(file_path_on_disk)
                except Exception:
                    pass

            app.logger.exception('Chyba při ukládání příspěvku do databáze')
            flash('Chyba při ukládání příspěvku. Zkus to prosím později.', 'danger')
            return redirect(request.url)

    return render_template('upload.html', unread_notifications_count=get_unread_notifications_count())


@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    active_tab = request.args.get('tab', 'info')
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'update_info':
            new_username = request.form.get('username').strip()
            new_bio = request.form.get('bio').strip()
            
            if not new_username:
                flash('Uživatelské jméno nemůže být prázdné.', 'danger')
            else:
                existing_user = User.query.filter_by(username=new_username).first()
                if existing_user and existing_user.id != current_user.id:
                    flash('Toto uživatelské jméno je již obsazené.', 'danger')
                else:
                    current_user.username = new_username
                    current_user.bio = new_bio
                    db.session.commit()
                    flash('Profil byl úspěšně aktualizován.', 'success')
                    
        elif action == 'change_password':
            password = request.form.get('password')
            password_confirm = request.form.get('password_confirm')
            
            is_valid, error_msg = is_password_valid(password or '')
            if not is_valid:
                flash(error_msg, 'danger')
            elif password != password_confirm:
                flash('Hesla se neshodují.', 'danger')
            else:
                # FIX: Sjednoceno na bcrypt pro konzistenci přihlašování
                current_user.password_hash = bcrypt.generate_password_hash(password).decode('utf-8')
                db.session.commit()
                flash('Heslo bylo úspěšně změněno.', 'success')
                
        elif action == 'upload_avatar':
            if 'avatar' not in request.files:
                flash('Nebyl vybrán žádný soubor.', 'danger')
            else:
                file = request.files['avatar']
                if file.filename == '':
                    flash('Nebyl vybrán žádný soubor.', 'danger')
                elif file and allowed_file(file.filename):
                    try:
                        if cloudinary_enabled():
                            stem = os.path.splitext(secure_filename(file.filename))[0]
                            avatar_url, _pid = cloudinary_upload(
                                file.stream,
                                folder='hoopshub/avatars',
                                resource_type='image',
                            )
                            # Smažeme starou profilovku (Cloudinary i lokální)
                            delete_media_file(current_user.profile_pic, resource_type='image')
                            current_user.profile_pic = avatar_url
                        else:
                            os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
                            filename = f"user_{current_user.id}_{secure_filename(file.filename)}"
                            file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                            current_user.profile_pic = filename
                        db.session.commit()
                        flash('Profilová fotka byla změněna.', 'success')
                    except Exception:
                        app.logger.exception('Chyba při nahrávání profilové fotky')
                        flash('Profilovou fotku se nepodařilo nahrát. Zkus to prosím později.', 'danger')
                else:
                    flash('Nepovolený formát obrázku (povoleno: JPG, PNG, GIF).', 'danger')

        return redirect(url_for('profile'))
        
    user_posts = Post.query.filter_by(user_id=current_user.id).order_by(Post.created_at.desc()).all()
    return render_template('profile.html', user_posts=user_posts, active_tab=active_tab)


@app.route('/delete_post/<int:post_id>', methods=['POST'])
@login_required
def delete_post(post_id):
    post = Post.query.get(post_id)
    if not post or post.user_id != current_user.id:
        flash('Příspěvek nebyl nalezen nebo k němu nemáte oprávnění.', 'danger')
        return redirect(url_for('profile', tab='prispevky'))

    file_resource_type = 'video' if post.type == 'video' else 'image'
    delete_media_file(post.file_url, resource_type=file_resource_type)

    db.session.delete(post)
    db.session.commit()
    flash('Příspěvek byl úspěšně smazán.', 'success')
    return redirect(url_for('profile', tab='prispevky'))


@app.route('/profile/delete', methods=['POST'])
@login_required
def delete_account():
    if current_user.role == 'admin':
        flash('Administrátorský účet nelze smazat.', 'danger')
        return redirect(url_for('profile', tab='nastaveni'))

    user_id = current_user.id

    # Smažeme soubory příspěvků a profilovou fotku (Cloudinary i lokální disk)
    for post in Post.query.filter_by(user_id=user_id).all():
        file_resource_type = 'video' if post.type == 'video' else 'image'
        delete_media_file(post.file_url, resource_type=file_resource_type)

    if current_user.profile_pic and current_user.profile_pic != 'default.png':
        delete_media_file(current_user.profile_pic, resource_type='image')

    # Kaskádové smazání: příspěvky, lajky, komentáře, nahlášení i notifikace
    db.session.delete(current_user)
    db.session.commit()

    logout_user()
    flash('Tvůj účet byl úspěšně smazán. Těšíme se na tvůj návrat! 🏀', 'success')
    return redirect(url_for('register'))


@app.route('/post/<int:post_id>')
@login_required
def view_post(post_id):
    post = Post.query.get_or_404(post_id)
    comment_id = request.args.get('comment_id', type=int)
    highlight_comment = None
    if comment_id:
        highlight_comment = Comment.query.filter_by(id=comment_id, post_id=post_id).first()

    liked = False
    if current_user.is_authenticated:
        liked = Like.query.filter_by(post_id=post.id, user_id=current_user.id).first() is not None
    unread_notifications_count = get_unread_notifications_count()

    return render_template('post.html', post=post, highlight_comment=highlight_comment, liked=liked, unread_notifications_count=unread_notifications_count)


# ─────────────────────────────────────────────────────────────────
# VYHLEDÁVÁNÍ VIDEÍ PODLE NÁZVU (fuzzy / podobnost)
# ─────────────────────────────────────────────────────────────────

def _normalize_text(text):
    """Převede text na malá písmena a odstraní diakritiku."""
    import unicodedata
    text = unicodedata.normalize('NFKD', text or '')
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return text.lower()


def _levenshtein(a, b):
    """Levenshteinova vzdálenost mezi dvěma řetězci (počet úprav)."""
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + (ca != cb)
            ))
        previous = current
    return previous[-1]


def _word_similar(word_a, word_b):
    """Zjistí, jestli jsou si dvě slova podobná (překlep, zdrobnělina, ...)."""
    if not word_a or not word_b:
        return False
    if word_a == word_b:
        return True
    if word_a in word_b or word_b in word_a:
        return True
    max_len = max(len(word_a), len(word_b))
    if max_len < 3:
        return False
    distance = _levenshtein(word_a, word_b)
    similarity = 1 - (distance / max_len)
    return similarity >= 0.6


def _caption_matches_query(caption, query_words):
    """Vrátí True, pokud název videa obsahuje alespoň jedno slovo z dotazu (podobně)."""
    caption_words = _normalize_text(caption).split()
    for qw in query_words:
        for cw in caption_words:
            if _word_similar(qw, cw):
                return True
    return False


def search_posts(query):
    """Vrátí příspěvky, jejichž název podobně odpovídá dotazu (OR napříč slovy)."""
    if not query or not query.strip():
        return Post.query.order_by(Post.created_at.desc()).all()
    query_words = [w for w in _normalize_text(query).split() if len(w) >= 2]
    if not query_words:
        return []
    posts = Post.query.order_by(Post.created_at.desc()).all()
    return [post for post in posts if _caption_matches_query(post.caption or '', query_words)]


# 3. Spuštění aplikace
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=os.environ.get('FLASK_DEBUG', 'false').lower() == 'true', port=5001)