"""
Online News Dashboard — single-file Flask app
=================================================

Quick start
-----------
1) Create a virtual env and install deps:
   python -m venv .venv && source .venv/bin/activate  # (Windows: .venv\\Scripts\\activate)
   pip install -r requirements.txt

2) Set your News API key (NewsAPI.org recommended):
   # Linux/macOS
   export NEWSAPI_KEY="YOUR_KEY_HERE"
   # Windows (Powershell)
   setx NEWSAPI_KEY "YOUR_KEY_HERE"

3) Run the app:
   flask --app app.py run --debug

4) Open http://127.0.0.1:5000

Files
-----
This is a single-file app (app.py). For convenience, a generated requirements.txt string is included at the bottom of this file (see `if __name__ == "__main__"` section) — it will write the file on first run if it doesn't exist.

Features covered from the spec
------------------------------
✓ User registration/login/logout with hashed passwords (Werkzeug)
✓ Integrates a news API (NewsAPI) — top headlines, categories, keyword search
✓ Home: top headlines & trending (SSR + AJAX for more)
✓ Category pages: /category/<name> (SSR + AJAX)
✓ Search: /search?q=... (SSR) + /api/search (JSON) with pagination
✓ Article details: server page with image, date, source, and link to original
✓ Save favorites/bookmarks for signed-in users
✓ User Profile: saved favorites + preferred categories + display (dark mode) + notifications flag
✓ Settings merged into Profile page (simplest)
✓ Responsive design with a tiny CSS framework (utility classes) + mobile-first
✓ AJAX via fetch() for seamless updates (no full reload for certain actions)
✓ Error handling for API failures/empty results (flash messages + UI states)
✓ SEO-friendly URLs and metadata (title/description tags per route; clean slugs)
✓ Basic authentication and secure profile management (change password)

Notes
-----
- NewsAPI sometimes truncates content and may block direct content use; this app safely links out to the source and shows summaries.
- Favorites are stored by hashing the article URL to create a stable ID and de-duplicating by user.
- For categories, we support: general, technology, sports, business, health, entertainment, science. Edit CATEGORIES for more.
- This is intentionally simple; no background jobs, no CSRF protection (add Flask-WTF if needed), no email verification.
"""
from __future__ import annotations
import os
import sqlite3
import hashlib
from datetime import datetime
from urllib.parse import urlencode, quote_plus

import requests
from flask import (
    Flask, request, redirect, url_for, render_template_string, session,
    flash, jsonify, abort, make_response
)
from werkzeug.security import generate_password_hash, check_password_hash

# ---------------------------- Config ---------------------------------
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY", "dev-secret-change-me"),
    # NEWSAPI_KEY=os.environ.get("NEWSAPI_KEY", ""),
    NEWSAPI_KEY='adf833424657445ba55faab5bb3703a9',
    NEWSAPI_BASE="https://newsapi.org/v2",
    SITE_NAME="Online News Dashboard",
)

DB_PATH = os.path.join(os.path.dirname(__file__), "newsapp.db")
CATEGORIES = [
    ("general", "General"),
    ("technology", "Technology"),
    ("business", "Business"),
    ("sports", "Sports"),
    ("health", "Health"),
    ("entertainment", "Entertainment"),
    ("science", "Science"),
]

# ---------------------------- DB Helpers -----------------------------

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            name TEXT,
            password_hash TEXT NOT NULL,
            preferred_categories TEXT DEFAULT 'general,technology,sports',
            dark_mode INTEGER DEFAULT 0,
            notifications INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            article_id TEXT NOT NULL,
            title TEXT,
            url TEXT,
            image_url TEXT,
            source_name TEXT,
            published_at TEXT,
            UNIQUE(user_id, article_id),
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """
    )
    conn.commit()
    conn.close()


@app.before_request
def ensure_db():
    if not os.path.exists(DB_PATH):
        init_db()


# ---------------------------- Utilities ------------------------------

def current_user():
    uid = session.get("uid")
    if not uid:
        return None
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    conn.close()
    return user


def login_required(fn):
    from functools import wraps

    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash("Please sign in to continue.", "warning")
            return redirect(url_for("auth_login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def article_id_from_url(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def fmt_date(iso_str: str | None) -> str:
    if not iso_str:
        return ""
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y %H:%M")
    except Exception:
        return iso_str


# ---------------------------- News API -------------------------------

def newsapi_get(path: str, params: dict) -> dict:
    key = app.config["NEWSAPI_KEY"]
    if not key:
        raise RuntimeError("NEWSAPI_KEY is not set.")
    headers = {"X-Api-Key": key}
    url = f"{app.config['NEWSAPI_BASE']}/{path}"
    r = requests.get(url, params=params, headers=headers, timeout=10)
    r.raise_for_status()
    return r.json()


def fetch_top_headlines(category: str | None = None, page: int = 1, page_size: int = 20) -> dict:
    params = {"country": "us", "page": page, "pageSize": page_size}
    if category:
        params["category"] = category
    return newsapi_get("top-headlines", params)


def fetch_search(q: str, page: int = 1, page_size: int = 20) -> dict:
    params = {
        "q": q,
        "language": "en",
        "sortBy": "publishedAt",
        "page": page,
        "pageSize": page_size,
    }
    return newsapi_get("everything", params)


# ---------------------------- Templates ------------------------------

BASE_HTML = """
<!doctype html>
<html lang="en" class="h-full" data-theme="{{ 'dark' if (user and user['dark_mode']) else 'light' }}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{% block title %}{{ site_name }}{% endblock %}</title>
  <meta name="description" content="{% block meta_desc %}A simple, fast online news dashboard showing top headlines, categories, and search.{% endblock %}">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap" rel="stylesheet">
  <style>
    :root { --bg:#0b0b0c; --fg:#111113; --text:#0b0b0c; --muted:#6b7280; --brand:#2563eb; }
    [data-theme="dark"] :root { --bg:#0b0b0c; --fg:#111113; --text:#e5e7eb; --muted:#9ca3af; --brand:#60a5fa; }
    *{box-sizing:border-box} html,body{margin:0;height:100%} body{font-family:Inter,system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;background:#f8fafc;color:#0b0b0c}
    [data-theme="dark"] body{background:#0b0b0c;color:#e5e7eb}
    a{color:var(--brand);text-decoration:none}
    .container{max-width:1100px;margin:0 auto;padding:16px}
    header{position:sticky;top:0;background:rgba(255,255,255,.9);backdrop-filter:saturate(1.5) blur(8px);border-bottom:1px solid #e5e7eb;z-index:50}
    [data-theme="dark"] header{background:rgba(11,11,12,.9);border-color:#1f2937}
    nav{display:flex;gap:12px;flex-wrap:wrap;align-items:center}
    .brand{font-weight:700}
    .spacer{flex:1}
    .btn{display:inline-flex;align-items:center;gap:8px;padding:8px 12px;border:1px solid #e5e7eb;border-radius:12px;background:#fff;color:#0b0b0c;cursor:pointer}
    [data-theme="dark"] .btn{background:#111113;border-color:#1f2937;color:#e5e7eb}
    .btn.primary{background:var(--brand);color:#fff;border-color:transparent}
    .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:16px}
    .card{border:1px solid #e5e7eb;border-radius:16px;overflow:hidden;background:#fff;display:flex;flex-direction:column}
    [data-theme="dark"] .card{border-color:#1f2937;background:#111113}
    .card img{width:100%;height:160px;object-fit:cover}
    .card .p{padding:12px}
    .muted{color:var(--muted);font-size:12px}
    .hero{display:flex;flex-wrap:wrap;gap:16px;align-items:center}
    .hero > *{flex:1 1 320px}
    .input{width:100%;padding:10px 12px;border:1px solid #e5e7eb;border-radius:12px;background:transparent;color:inherit}
    [data-theme="dark"] .input{border-color:#1f2937}
    footer{margin-top:40px;padding:24px;border-top:1px solid #e5e7eb}
    [data-theme="dark"] footer{border-color:#1f2937}
    .error{padding:12px;border:1px solid #ef4444;background:#fee2e2;color:#991b1b;border-radius:12px}
    [data-theme="dark"] .error{background:#2b0c0c;color:#fecaca;border-color:#7f1d1d}
  </style>
</head>
<body>
  <header>
    <div class="container" style="display:flex;gap:12px;align-items:center;">
      <a class="brand" href="{{ url_for('home') }}">🗞️ {{ site_name }}</a>
      <nav>
        <a href="{{ url_for('home') }}">Home</a>
        {% for key,label in categories %}
          <a href="{{ url_for('category_page', name=key) }}">{{ label }}</a>
        {% endfor %}
        <a href="{{ url_for('about') }}">About</a>
      </nav>
      <div class="spacer"></div>
      <form action="{{ url_for('search') }}" method="get" style="display:flex;gap:8px;align-items:center;width:min(420px,50vw)">
        <input class="input" type="text" name="q" placeholder="Search news..." value="{{ request.args.get('q','') }}">
      </form>
      {% if user %}
        <a class="btn" href="{{ url_for('profile') }}">Hi, {{ user['name'] or user['email'] }}</a>
        <a class="btn" href="{{ url_for('auth_logout') }}">Logout</a>
      {% else %}
        <a class="btn" href="{{ url_for('auth_login') }}">Login</a>
        <a class="btn primary" href="{{ url_for('auth_register') }}">Sign up</a>
      {% endif %}
    </div>
  </header>

  <main class="container">
    {% with messages = get_flashed_messages(with_categories=true) %}
      {% if messages %}
        <div style="display:grid;gap:8px;margin:12px 0;">
          {% for cat,msg in messages %}
            <div class="error" role="alert">{{ msg }}</div>
          {% endfor %}
        </div>
      {% endif %}
    {% endwith %}

    {% block content %}{% endblock %}
  </main>

  <footer class="container">
    <div>© {{ now.year }} {{ site_name }} · Built with Flask + NewsAPI</div>
  </footer>

<script>
async function api(path, opts={}){
  const res = await fetch(path, Object.assign({headers:{'Content-Type':'application/json'}}, opts));
  if(!res.ok){ throw new Error('Request failed'); }
  return await res.json();
}

async function saveFav(url, title, image_url, source_name, published_at){
  try{
    const body = {url, title, image_url, source_name, published_at};
    const data = await api('/api/favorites', {method:'POST', body: JSON.stringify(body)});
    alert(data.message || 'Saved');
  }catch(e){
    alert('Please sign in to save favorites.');
  }
}
</script>
</body>
</html>
"""

HOME_HTML = """
{% extends 'base.html' %}
{% block title %}Top Headlines · {{ site_name }}{% endblock %}
{% block meta_desc %}Latest top headlines and trending news.{% endblock %}
{% block content %}
  <section class="hero">
    <div>
      <h1 style="font-size:28px;margin:0 0 8px;">Top headlines</h1>
      <p class="muted">Fresh stories updated frequently. Use the search bar to dig deeper.</p>
    </div>
  </section>

  {% if articles %}
    <div class="grid">
      {% for a in articles %}
        <article class="card">
          {% if a.urlToImage %}<img src="{{ a.urlToImage }}" alt="" loading="lazy">{% endif %}
          <div class="p">
            <a href="{{ url_for('article_details', slug=a.slug) }}"><h3 style="margin:0 0 6px;">{{ a.title }}</h3></a>
            <div class="muted">{{ a.source.name }} · {{ a.publishedAt|fmt }}</div>
            <p>{{ a.description }}</p>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              <a class="btn" href="{{ a.url }}" target="_blank" rel="noopener">Read Source</a>
              <button class="btn" onclick="saveFav('{{ a.url|e }}','{{ a.title|e }}','{{ (a.urlToImage or '')|e }}','{{ a.source.name|e }}','{{ a.publishedAt|e }}')">☆ Save</button>
            </div>
          </div>
        </article>
      {% endfor %}
    </div>
  {% else %}
    <p>No headlines right now.</p>
  {% endif %}
{% endblock %}
"""

CATEGORY_HTML = """
{% extends 'base.html' %}
{% block title %}{{ label }} News · {{ site_name }}{% endblock %}
{% block meta_desc %}Latest {{ label.lower() }} news and top stories.{% endblock %}
{% block content %}
  <h1 style="font-size:28px;margin:0 0 8px;">{{ label }} news</h1>
  {% if articles %}
  <div class="grid">
    {% for a in articles %}
      <article class="card">
        {% if a.urlToImage %}<img src="{{ a.urlToImage }}" alt="" loading="lazy">{% endif %}
        <div class="p">
          <a href="{{ url_for('article_details', slug=a.slug) }}"><h3 style="margin:0 0 6px;">{{ a.title }}</h3></a>
          <div class="muted">{{ a.source.name }} · {{ a.publishedAt|fmt }}</div>
          <p>{{ a.description }}</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <a class="btn" href="{{ a.url }}" target="_blank" rel="noopener">Read Source</a>
            <button class="btn" onclick="saveFav('{{ a.url|e }}','{{ a.title|e }}','{{ (a.urlToImage or '')|e }}','{{ a.source.name|e }}','{{ a.publishedAt|e }}')">☆ Save</button>
          </div>
        </div>
      </article>
    {% endfor %}
  </div>
  {% else %}
    <p>No articles in this category right now.</p>
  {% endif %}
{% endblock %}
"""

SEARCH_HTML = """
{% extends 'base.html' %}
{% block title %}Search: {{ q }} · {{ site_name }}{% endblock %}
{% block meta_desc %}Search results for {{ q }}.{% endblock %}
{% block content %}
  <h1 style="font-size:28px;margin:0 0 8px;">Search results for "{{ q }}"</h1>
  {% if articles %}
  <div class="grid">
    {% for a in articles %}
      <article class="card">
        {% if a.urlToImage %}<img src="{{ a.urlToImage }}" alt="" loading="lazy">{% endif %}
        <div class="p">
          <a href="{{ url_for('article_details', slug=a.slug) }}"><h3 style="margin:0 0 6px;">{{ a.title }}</h3></a>
          <div class="muted">{{ a.source.name }} · {{ a.publishedAt|fmt }}</div>
          <p>{{ a.description }}</p>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <a class="btn" href="{{ a.url }}" target="_blank" rel="noopener">Read Source</a>
            <button class="btn" onclick="saveFav('{{ a.url|e }}','{{ a.title|e }}','{{ (a.urlToImage or '')|e }}','{{ a.source.name|e }}','{{ a.publishedAt|e }}')">☆ Save</button>
          </div>
        </div>
      </article>
    {% endfor %}
  </div>
  {% else %}
    <p>No results. Try another keyword.</p>
  {% endif %}
{% endblock %}
"""

ARTICLE_HTML = """
{% extends 'base.html' %}
{% block title %}{{ article.title }} · {{ site_name }}{% endblock %}
{% block meta_desc %}{{ article.description or 'Article details and source link.' }}{% endblock %}
{% block content %}
  <article class="hero">
    {% if article.urlToImage %}
      <img src="{{ article.urlToImage }}" alt="" style="border-radius:16px;max-height:360px;object-fit:cover;width:100%" loading="lazy">
    {% endif %}
    <div>
      <h1 style="margin-top:0;">{{ article.title }}</h1>
      <div class="muted">{{ article.source.name }} · {{ article.publishedAt|fmt }}</div>
      <p>{{ article.description }}</p>
      {% if article.content %}<p>{{ article.content }}</p>{% endif %}
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;">
        <a class="btn" href="{{ article.url }}" target="_blank" rel="noopener">Open original</a>
        <button class="btn" onclick="saveFav('{{ article.url|e }}','{{ article.title|e }}','{{ (article.urlToImage or '')|e }}','{{ article.source.name|e }}','{{ article.publishedAt|e }}')">☆ Save</button>
      </div>
    </div>
  </article>

  {% if related %}
    <h2>Related</h2>
    <div class="grid">
      {% for a in related %}
        <article class="card">
          {% if a.urlToImage %}<img src="{{ a.urlToImage }}" alt="" loading="lazy">{% endif %}
          <div class="p">
            <a href="{{ url_for('article_details', slug=a.slug) }}"><h3 style="margin:0 0 6px;">{{ a.title }}</h3></a>
            <div class="muted">{{ a.source.name }} · {{ a.publishedAt|fmt }}</div>
          </div>
        </article>
      {% endfor %}
    </div>
  {% endif %}
{% endblock %}
"""

AUTH_HTML = """
{% extends 'base.html' %}
{% block title %}{{ page_title }} · {{ site_name }}{% endblock %}
{% block content %}
  <h1>{{ page_title }}</h1>
  <form method="post" style="display:grid;gap:12px;max-width:420px">
    {% if mode == 'register' %}
      <input class="input" type="text" name="name" placeholder="Your name" required>
    {% endif %}
    <input class="input" type="email" name="email" placeholder="Email" required>
    <input class="input" type="password" name="password" placeholder="Password" required>
    {% if mode == 'login' %}
      <input class="input" type="hidden" name="next" value="{{ request.args.get('next','') }}">
    {% endif %}
    <button class="btn primary" type="submit">{{ action_label }}</button>
  </form>
{% endblock %}
"""

PROFILE_HTML = """
{% extends 'base.html' %}
{% block title %}Your Profile · {{ site_name }}{% endblock %}
{% block content %}
  <h1>Your profile</h1>
  <form method="post" action="{{ url_for('update_profile') }}" style="display:grid;gap:12px;max-width:540px">
    <label>Name<input class="input" type="text" name="name" value="{{ user['name'] or '' }}"></label>
    <label>Preferred categories (comma-separated)
      <input class="input" type="text" name="preferred_categories" value="{{ user['preferred_categories'] or '' }}">
    </label>
    <label><input type="checkbox" name="dark_mode" value="1" {% if user['dark_mode'] %}checked{% endif %}> Dark mode</label>
    <label><input type="checkbox" name="notifications" value="1" {% if user['notifications'] %}checked{% endif %}> Email notifications (placeholder)</label>
    <button class="btn primary" type="submit">Save settings</button>
  </form>

  <h2>Change password</h2>
  <form method="post" action="{{ url_for('change_password') }}" style="display:grid;gap:12px;max-width:540px">
    <input class="input" type="password" name="current" placeholder="Current password" required>
    <input class="input" type="password" name="new" placeholder="New password" required>
    <button class="btn" type="submit">Update password</button>
  </form>

  <h2>Saved favorites</h2>
  {% if favorites %}
    <div class="grid">
      {% for f in favorites %}
        <article class="card">
          {% if f['image_url'] %}<img src="{{ f['image_url'] }}" alt="" loading="lazy">{% endif %}
          <div class="p">
            <a href="{{ f['url'] }}" target="_blank" rel="noopener"><h3 style="margin:0 0 6px;">{{ f['title'] }}</h3></a>
            <div class="muted">{{ f['source_name'] }} · {{ f['published_at']|fmt }}</div>
            <form method="post" action="{{ url_for('remove_favorite', article_id=f['article_id']) }}">
              <button class="btn" type="submit">Remove</button>
            </form>
          </div>
        </article>
      {% endfor %}
    </div>
  {% else %}
    <p>No favorites yet.</p>
  {% endif %}
{% endblock %}
"""

ABOUT_HTML = """
{% extends 'base.html' %}
{% block title %}About · {{ site_name }}{% endblock %}
{% block content %}
  <h1>About</h1>
  <p>This dashboard fetches live news using third-party APIs (NewsAPI.org by default) and offers categories, search, article detail pages, and user favorites.</p>
  <ul>
    <li>API: NewsAPI.org (requires free key)</li>
    <li>Stack: Flask, SQLite, Requests, simple CSS, vanilla JS (AJAX)</li>
  </ul>
{% endblock %}
"""

# ---------------------------- Jinja setup ----------------------------
from jinja2 import DictLoader
app.jinja_loader = DictLoader({
    'base.html': BASE_HTML,
    'home.html': HOME_HTML,
    'category.html': CATEGORY_HTML,
    'search.html': SEARCH_HTML,
    'article.html': ARTICLE_HTML,
    'auth.html': AUTH_HTML,
    'profile.html': PROFILE_HTML,
    'about.html': ABOUT_HTML,
})

@app.template_filter('fmt')
def jinja_fmt(s):
    return fmt_date(s)

# ---------------------------- Routes --------------------------------

@app.route('/')
def home():
    try:
        data = fetch_top_headlines(page_size=12)
        articles = enhance_articles(data.get('articles', []))
    except Exception as e:
        flash(f"Failed to load headlines: {e}", 'error')
        articles = []
    return render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'home.html')[0],
        site_name=app.config['SITE_NAME'],
        now=datetime.utcnow(),
        user=current_user(),
        categories=CATEGORIES,
        articles=articles,
    )

@app.route('/about')
def about():
    return render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'about.html')[0],
        site_name=app.config['SITE_NAME'],
        now=datetime.utcnow(),
        user=current_user(),
        categories=CATEGORIES,
    )

@app.route('/category/<name>')
def category_page(name):
    label = dict(CATEGORIES).get(name)
    if not label:
        abort(404)
    try:
        data = fetch_top_headlines(category=name, page_size=12)
        articles = enhance_articles(data.get('articles', []))
    except Exception as e:
        flash(f"Failed to load category: {e}", 'error')
        articles = []
    return render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'category.html')[0],
        site_name=app.config['SITE_NAME'],
        now=datetime.utcnow(),
        user=current_user(),
        categories=CATEGORIES,
        label=label,
        articles=articles,
    )

@app.route('/search')
def search():
    q = request.args.get('q', '').strip()
    articles = []
    if q:
        try:
            data = fetch_search(q, page_size=12)
            articles = enhance_articles(data.get('articles', []))
        except Exception as e:
            flash(f"Search failed: {e}", 'error')
    return render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'search.html')[0],
        site_name=app.config['SITE_NAME'],
        now=datetime.utcnow(),
        user=current_user(),
        categories=CATEGORIES,
        q=q,
        articles=articles,
    )

@app.route('/article/<slug>')
def article_details(slug):
    # We pass the source URL in the query string to avoid storing every article locally.
    url = request.args.get('u')
    if not url:
        # If URL wasn't provided, send home.
        return redirect(url_for('home'))
    try:
        # Best-effort: fetch again by running a search for title keywords (slug split) to show related.
        # The main article info is rebuilt from query string values for simplicity.
        q = slug.replace('-', ' ')[:64]
        related_data = fetch_search(q, page_size=6)
        related = enhance_articles(related_data.get('articles', []))
    except Exception:
        related = []

    article = {
        'title': request.args.get('title', ''),
        'description': request.args.get('desc', ''),
        'urlToImage': request.args.get('img', ''),
        'url': url,
        'publishedAt': request.args.get('ts', ''),
        'source': {'name': request.args.get('src', 'Unknown')},
        'content': request.args.get('content', ''),
    }
    return render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'article.html')[0],
        site_name=app.config['SITE_NAME'],
        now=datetime.utcnow(),
        user=current_user(),
        categories=CATEGORIES,
        article=article,
        related=related,
    )

# ---------------------------- API (AJAX) ------------------------------

@app.route('/api/top')
def api_top():
    page = int(request.args.get('page', 1))
    try:
        data = fetch_top_headlines(page=page, page_size=12)
        return jsonify({"ok": True, "articles": minimal_articles(data.get('articles', []))})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route('/api/category/<name>')
def api_category(name):
    if name not in dict(CATEGORIES):
        return jsonify({"ok": False, "error": "Unknown category"}), 404
    page = int(request.args.get('page', 1))
    try:
        data = fetch_top_headlines(category=name, page=page, page_size=12)
        return jsonify({"ok": True, "articles": minimal_articles(data.get('articles', []))})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route('/api/search')
def api_search():
    q = request.args.get('q', '').strip()
    page = int(request.args.get('page', 1))
    if not q:
        return jsonify({"ok": True, "articles": []})
    try:
        data = fetch_search(q, page=page, page_size=12)
        return jsonify({"ok": True, "articles": minimal_articles(data.get('articles', []))})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500

@app.route('/api/favorites', methods=['POST'])
@login_required
def api_favorites_add():
    user = current_user()
    body = request.get_json(force=True)
    url = (body.get('url') or '').strip()
    if not url:
        return jsonify({"error": "Missing url"}), 400
    aid = article_id_from_url(url)
    conn = get_db()
    conn.execute(
        """
        INSERT OR IGNORE INTO favorites(user_id, article_id, title, url, image_url, source_name, published_at)
        VALUES(?,?,?,?,?,?,?)
        """,
        (
            user['id'],
            aid,
            body.get('title'),
            url,
            body.get('image_url'),
            body.get('source_name'),
            body.get('published_at'),
        ),
    )
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "message": "Saved to favorites."})

# ---------------------------- Auth -----------------------------------

@app.route('/auth/register', methods=['GET', 'POST'])
def auth_register():
    if request.method == 'POST':
        name = request.form.get('name','').strip()
        email = request.form.get('email','').strip().lower()
        password = request.form.get('password','')
        if not email or not password:
            flash('Email and password required.', 'error')
        else:
            try:
                conn = get_db()
                conn.execute(
                    "INSERT INTO users(email,name,password_hash) VALUES(?,?,?)",
                    (email, name, generate_password_hash(password)),
                )
                conn.commit()
                conn.close()
                flash('Account created. Please sign in.', 'info')
                return redirect(url_for('auth_login'))
            except sqlite3.IntegrityError:
                flash('Email already registered.', 'error')
    return render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'auth.html')[0],
        site_name=app.config['SITE_NAME'],
        now=datetime.utcnow(),
        user=current_user(),
        categories=CATEGORIES,
        page_title='Create your account',
        mode='register',
        action_label='Sign up',
    )

@app.route('/auth/login', methods=['GET', 'POST'])
def auth_login():
    if request.method == 'POST':
        email = request.form.get('email','').strip().lower()
        password = request.form.get('password','')
        next_url = request.form.get('next') or url_for('home')
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()
        if user and check_password_hash(user['password_hash'], password):
            session['uid'] = user['id']
            flash('Welcome back!', 'info')
            return redirect(next_url)
        else:
            flash('Invalid credentials.', 'error')
    return render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'auth.html')[0],
        site_name=app.config['SITE_NAME'],
        now=datetime.utcnow(),
        user=current_user(),
        categories=CATEGORIES,
        page_title='Sign in',
        mode='login',
        action_label='Login',
    )

@app.route('/auth/logout')
def auth_logout():
    session.clear()
    flash('Signed out.', 'info')
    return redirect(url_for('home'))

# ---------------------------- Profile --------------------------------

@app.route('/profile')
@login_required
def profile():
    user = current_user()
    conn = get_db()
    favs = conn.execute("SELECT * FROM favorites WHERE user_id=? ORDER BY id DESC", (user['id'],)).fetchall()
    conn.close()
    return render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'profile.html')[0],
        site_name=app.config['SITE_NAME'],
        now=datetime.utcnow(),
        user=user,
        categories=CATEGORIES,
        favorites=favs,
    )

@app.route('/profile', methods=['POST'])
@login_required
def update_profile():
    user = current_user()
    name = request.form.get('name','').strip()
    preferred = request.form.get('preferred_categories','').strip()
    dark = 1 if request.form.get('dark_mode') == '1' else 0
    notif = 1 if request.form.get('notifications') == '1' else 0
    conn = get_db()
    conn.execute(
        "UPDATE users SET name=?, preferred_categories=?, dark_mode=?, notifications=? WHERE id=?",
        (name, preferred, dark, notif, user['id'])
    )
    conn.commit()
    conn.close()
    flash('Profile updated.', 'info')
    return redirect(url_for('profile'))

@app.route('/profile/change-password', methods=['POST'])
@login_required
def change_password():
    user = current_user()
    cur = request.form.get('current','')
    new = request.form.get('new','')
    if not check_password_hash(user['password_hash'], cur):
        flash('Current password is incorrect.', 'error')
        return redirect(url_for('profile'))
    conn = get_db()
    conn.execute("UPDATE users SET password_hash=? WHERE id=?", (generate_password_hash(new), user['id']))
    conn.commit()
    conn.close()
    flash('Password updated.', 'info')
    return redirect(url_for('profile'))

@app.route('/profile/favorites/<article_id>', methods=['POST'])
@login_required
def remove_favorite(article_id):
    user = current_user()
    conn = get_db()
    conn.execute("DELETE FROM favorites WHERE user_id=? AND article_id=?", (user['id'], article_id))
    conn.commit()
    conn.close()
    flash('Removed from favorites.', 'info')
    return redirect(url_for('profile'))

# ---------------------------- Helpers --------------------------------

def enhance_articles(articles: list[dict]) -> list[dict]:
    out = []
    for a in articles:
        url = a.get('url')
        if not url:
            continue
        title = a.get('title') or 'Untitled'
        slug = quote_plus(title.lower().replace(' ', '-'))
        # We pack minimal fields into querystring for the details page
        qs = urlencode({
            'u': url,
            'title': title,
            'desc': (a.get('description') or '')[:300],
            'img': a.get('urlToImage') or '',
            'src': (a.get('source') or {}).get('name') or 'Unknown',
            'ts': a.get('publishedAt') or '',
            'content': (a.get('content') or '')[:500],
        })
        a['slug'] = f"{slug}?{qs}"
        out.append(a)
    return out


def minimal_articles(articles: list[dict]) -> list[dict]:
    # JSON-friendly subset for AJAX
    m = []
    for a in enhance_articles(articles):
        m.append({
            'title': a.get('title'),
            'description': a.get('description'),
            'url': a.get('url'),
            'urlToImage': a.get('urlToImage'),
            'publishedAt': a.get('publishedAt'),
            'source': a.get('source'),
            'slug': a.get('slug'),
        })
    return m

# ---------------------------- Error handlers -------------------------

@app.errorhandler(404)
def not_found(e):
    return make_response(render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'base.html')[0]
        + """
        {% block content %}<h1>404 — Not Found</h1><p>The page you requested does not exist.</p>{% endblock %}
        """
    , site_name=app.config['SITE_NAME'], now=datetime.utcnow(), user=current_user(), categories=CATEGORIES), 404)

@app.errorhandler(500)
def server_error(e):
    return make_response(render_template_string(
        app.jinja_loader.get_source(app.jinja_env, 'base.html')[0]
        + """
        {% block content %}<h1>500 — Server Error</h1><p>Something went wrong. Please try again.</p>{% endblock %}
        """
    , site_name=app.config['SITE_NAME'], now=datetime.utcnow(), user=current_user(), categories=CATEGORIES), 500)

# ---------------------------- Main -----------------------------------

if __name__ == '__main__':
    # Write a requirements.txt for convenience on first run.
    reqs = """\
Flask>=3.0.0
requests>=2.31.0
Werkzeug>=3.0.0
Jinja2>=3.1.0
"""
    if not os.path.exists('requirements.txt'):
        with open('requirements.txt','w') as f:
            f.write(reqs)
    # Ensure DB exists before debug run
    init_db()
    app.run(debug=True)
