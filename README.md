# 🏀 HoopsHub

Sociální platforma pro NBA komunitu. Uživatelé s rolí **Creator** nahrávají fotky a videa basketbalových momentů, ostatní je lajkují, komentují a nahlásují. Aplikace je plně responsivní a obsahuje kompletní admin panel pro moderaci obsahu.

**Live demo:** [hoopshub-5zkt.onrender.com](https://hoopshub-5zkt.onrender.com)

---

## ✨ Funkce

### Uživatelé a účty
- Registrace s ověřením e-mailu (6místný kód, platnost 10 minut)
- Přihlášení, odhlášení, obnova zapomenutého hesla
- Role **user → creator → admin**
- Profil s fotkou, bio a přehledem vlastních příspěvků

### Obsah
- Nahrávání fotek a videí (až 100 MB, formáty PNG/JPG/GIF/MP4/WebM/MOV)
- Média hostovaná na **Cloudinary** (s automatickými miniaturami videí)
- Feed **Trending** (podle počtu lajků) a **Nejnovější**
- Vyhledávání příspěvků podle popisku

### Interakce
- Lajkování a komentování příspěvků
- Nahlašování nevhodných příspěvků a komentářů
- Notifikace (lajky, komentáře, systémové zprávy, zprávy od admina)

### Admin panel
- Správa uživatelů (ban / odbanování)
- Moderace nahlášeného obsahu (smazání / zamítnutí)
- Hromadné notifikace uživatelům
- Přehled příspěvků a uživatelů

## 🛠️ Technologie

| Vrstva | Technologie |
|---|---|
| Backend | Python 3, Flask 3, Gunicorn |
| Databáze | MySQL (SQLAlchemy + PyMySQL) |
| Média | Cloudinary (cloud, CDN, miniatury videí) |
| E-maily | SendGrid (HTTP API) s lokálním SMTP fallbackem |
| Frontend | HTML, CSS, vanilla JavaScript (bez frameworku) |
| Hosting | Render (web) + Aiven (MySQL) |

## 🔒 Bezpečnost

- CSRF ochrana všech formulářů (Flask-WTF)
- Rate limiting na přihlášení, ověření a reset hesla (5 pokusů / 15 min)
- Hesla hashovaná přes bcrypt
- Bezpečnostní hlavičky (CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy)
- Hardening session (HttpOnly, SameSite=Lax, volitelně Secure)
- Ověřování povolených domén (TRUSTED_HOSTS), prevence open redirect
- Tajemství a klíče pouze v proměnných prostředí (`.env`), nikdy v gitu

## 🚀 Lokální spuštění

```bash
# 1. Klonování
git clone https://github.com/kapro225/NBA_Social.git
cd NBA_Social

# 2. Virtuální prostředí a závislosti
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Databáze (MySQL)
mysql -u root -p -e "CREATE DATABASE NBA_Social CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"

# 4. Konfigurace
cp .env.example .env   # vyplň tajemství

# 5. Spuštění
python app.py          # http://127.0.0.1:5001
```

> Tip: bez `CLOUDINARY_CLOUD_NAME` aplikace ukládá média lokálně do `static/uploads/` (fallback). Bez `SENDGRID_API_KEY` posílá e-maily přes Gmail SMTP.

## ☁️ Nasazení na produkci

1. **Render** — Web Service z repa, build `pip install -r requirements.txt`, start `gunicorn app:app --bind 0.0.0.0:${PORT:-5001} --workers 2 --timeout 120`
2. **Aiven** — free MySQL (povinné SSL připojení → `DB_SSL=true`)
3. **Cloudinary** — media, složky `hoopshub/posts` a `hoopshub/avatars`
4. **SendGrid** — ověřený Single Sender + API klíč

### Proměnné prostředí

| Proměnná | Povinná | Popis |
|---|---|---|
| `SECRET_KEY` | ✅ | Flask session klíč |
| `DATABASE_URL` | ✅ | SQLAlchemy URI databáze |
| `MAIL_FROM` | ✅ | Ověřený odesílatel (SendGrid) |
| `SENDGRID_API_KEY` | — | Klíč pro odesílání e-mailů (doporučeno pro produkci) |
| `MAIL_USERNAME` / `MAIL_PASSWORD` | — | Gmail SMTP fallback pro lokální vývoj |
| `CLOUDINARY_CLOUD_NAME` / `_API_KEY` / `_API_SECRET` | — | Hosting médií |
| `DB_SSL` | — | `true` pro šifrované připojení k Aivenu |
| `SESSION_COOKIE_SECURE` | — | `true` v produkci (HTTPS) |
| `PREFERRED_URL_SCHEME` | — | `https` v produkci |
| `TRUSTED_HOSTS` | — | Povolené domény (čárkou) |

## 📁 Struktura projektu

```
NBA_Social/
├── app.py              # celá aplikace (routes, modely, bezpečnost, Cloudinary/SendGrid)
├── requirements.txt    # závislosti
├── Procfile            # start příkaz pro Render
├── .env.example        # šablona konfigurace
├── static/
│   ├── style.css       # styly (dark theme, responsivní)
│   ├── toast.js        # automaticky mizející notifikace
│   └── uploads/        # lokální úložiště médií (fallback)
└── templates/          # Jinja2 šablony (index, profil, admin, auth, ...)
```

## 👤 Demo účty

| Role | Username | Poznámka |
|---|---|---|
| Admin | `test` | plná správa |
| Creator | `karel`, `test1`, `test4` | nahrávání obsahu |
| User | `test2` | lajkování a komentáře |

---

Vytvořeno jako portfolio projekt — full-stack web (Python/Flask + MySQL + Cloudinary + nasazení na Renderu).
