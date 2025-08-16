# Online News Dashboard - Full Documentation

This project is a **Flask-based Online News Dashboard** that fetches and displays news articles using the [NewsAPI](https://newsapi.org/). It supports user registration/login, browsing categories, searching, saving favorites, and customizing settings.

---

## 🚀 Installation Guide

### 1. Clone/Download the Project
```bash
# Clone repository (if hosted)
git clone https://github.com/yourusername/news-dashboard.git
cd news-dashboard
```

Or save the provided `app.py` file in a folder.

### 2. Create Virtual Environment
```bash
python -m venv .venv
```
Activate it:
- **Windows (PowerShell):** `.venv\Scripts\activate`
- **Linux/macOS:** `source .venv/bin/activate`

### 3. Install Dependencies
```bash
pip install flask flask_sqlalchemy flask_login requests
```

### 4. Run the Application
```bash
flask --app app.py run --debug
```
Visit: [http://127.0.0.1:5000](http://127.0.0.1:5000)

---

## 📂 Project Structure
```
app.py                # Main Flask app (single file)
newsapp.db            # SQLite database (auto-generated)
```

---

## 🔑 API Key Setup
Instead of environment variables, the `NEWSAPI_KEY` is **hardcoded** inside `app.py` to simplify setup. Replace the placeholder with your API key:
```python
NEWSAPI_KEY = "your_api_key_here"
```

---

## 📝 Code Explanation (Line by Line)

Below is a **step-by-step explanation** of `app.py`.

```python
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
import requests
import os
```
- Import Flask and required extensions.
- `flask_sqlalchemy` → Database ORM.
- `flask_login` → User session management.
- `werkzeug.security` → Secure password hashing.
- `requests` → To call NewsAPI.

```python
app = Flask(__name__)
app.config['SECRET_KEY'] = 'supersecretkey'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///newsapp.db'
```
- Initializes Flask app.
- Sets secret key (used for sessions).
- Configures SQLite database.

```python
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
```
- Initialize database and login manager.
- Redirects unauthorized users to `/login`.

### Database Models
```python
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    favorites = db.relationship('Favorite', backref='user', lazy=True)

class Favorite(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(500))
    url = db.Column(db.String(500))
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
```
- `User` → Stores username and password.
- `Favorite` → Stores user’s saved news.
- Relationship: **One user → many favorites**.

```python
with app.app_context():
    db.create_all()
```
- Creates tables if they don’t exist.

```python
NEWSAPI_KEY = "your_api_key_here"
BASE_URL = "https://newsapi.org/v2"
```
- Hardcoded API key and base URL.

### User Loader
```python
@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))
```
- Required by Flask-Login.
- Loads user from DB using session `user_id`.

### Routes

#### Home
```python
@app.route('/')
def home():
    url = f"{BASE_URL}/top-headlines?country=us&apiKey={NEWSAPI_KEY}"
    response = requests.get(url).json()
    articles = response.get("articles", [])
    return render_template("home.html", articles=articles)
```
- Calls NewsAPI for **top headlines**.
- Passes articles to template.

#### Categories
```python
@app.route('/category/<cat>')
def category(cat):
    url = f"{BASE_URL}/top-headlines?country=us&category={cat}&apiKey={NEWSAPI_KEY}"
    response = requests.get(url).json()
    articles = response.get("articles", [])
    return render_template("category.html", articles=articles, category=cat)
```
- Fetches category-specific news (`/category/technology`).

#### Search
```python
@app.route('/search')
def search():
    query = request.args.get('q')
    url = f"{BASE_URL}/everything?q={query}&apiKey={NEWSAPI_KEY}"
    response = requests.get(url).json()
    articles = response.get("articles", [])
    return render_template("search.html", articles=articles, query=query)
```
- Searches articles by keyword (`/search?q=python`).

#### Login & Signup
```python
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password, password):
            login_user(user)
            return redirect(url_for('home'))
        flash("Invalid credentials")
    return render_template("login.html")
```
- Authenticates user.

```python
@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['username']
        password = generate_password_hash(request.form['password'])
        new_user = User(username=username, password=password)
        db.session.add(new_user)
        db.session.commit()
        flash("Account created, please login")
        return redirect(url_for('login'))
    return render_template("signup.html")
```
- Registers a new user.

#### Favorites
```python
@app.route('/save_fav', methods=['POST'])
@login_required
def save_fav():
    title = request.form['title']
    url = request.form['url']
    fav = Favorite(title=title, url=url, user_id=current_user.id)
    db.session.add(fav)
    db.session.commit()
    return jsonify({"status": "saved"})
```
- Saves an article to favorites (AJAX call).

```python
@app.route('/profile')
@login_required
def profile():
    favorites = Favorite.query.filter_by(user_id=current_user.id).all()
    return render_template("profile.html", favorites=favorites)
```
- Displays saved favorites.

#### Logout
```python
@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))
```
- Logs out the user.

---

## 📱 Features Implemented
- ✅ User authentication (signup, login, logout)
- ✅ Fetch news from NewsAPI
- ✅ Categories (Tech, Sports, Business, etc.)
- ✅ Search functionality
- ✅ Save favorites per user
- ✅ AJAX saving
- ✅ Responsive design (Bootstrap)

---

## 🔮 Future Improvements
- Dark mode toggle
- Pagination in search results
- Multi-language support
- Deploy to Render/Heroku with PostgreSQL

---

👉 This documentation covers installation, setup, and line-by-line code explanation.
