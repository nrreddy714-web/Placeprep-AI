import os
import io
import html
import hmac
import secrets
import json
import re
import requests
from datetime import date, timedelta
from pypdf import PdfReader
from docx import Document
from flask import (
    Flask, request, redirect, url_for,
    session, render_template_string
)
from dotenv import load_dotenv

from modules.db import get_db_connection
from modules.auth import (
    register_user,
    authenticate_user,
    get_account_lock_remaining
)

load_dotenv()

app = Flask(__name__)


@app.after_request
def add_developer_footer(response):
    """Add the developer credit to every HTML page served by the app."""
    content_type = response.headers.get("Content-Type", "")
    if response.status_code == 200 and "text/html" in content_type.lower():
        footer = '''
        <footer class="developer-footer" aria-label="About the developer">
            <div class="developer-footer-inner">
                <div class="developer-eyebrow">THE MIND BEHIND PLACEPREP AI</div>
                <div class="developer-name">Narendra Reddy</div>
                <div class="developer-role">Developer &amp; Creator of PlacePrep AI</div>
                <p class="developer-message">Creating intelligent technology that makes learning smarter, empowers students, and helps build successful careers.</p>
                <div class="developer-tagline">Designed with passion. Developed with purpose. Powered by AI.</div>
            </div>
        </footer>
        <style>
            .developer-footer { margin: 34px 0 0; padding: 25px 20px; background: linear-gradient(135deg,#111827,#080d18); border: 1px solid rgba(212,175,55,.48); border-radius: 16px; text-align: center; box-shadow: 0 12px 32px rgba(0,0,0,.12); }
            .developer-footer-inner { max-width: 760px; margin: 0 auto; }
            .developer-eyebrow { color: #d4af37; font-size: 10px; font-weight: 800; letter-spacing: 2.2px; }
            .developer-name { margin-top: 7px; color: #f5d76e; font-size: clamp(23px,3vw,31px); font-weight: 850; letter-spacing: -.7px; text-shadow: 0 0 18px rgba(212,175,55,.16); }
            .developer-role { margin-top: 2px; color: #fff; font-size: 14px; font-weight: 700; }
            .developer-message { max-width: 620px; margin: 10px auto; color: #cbd5e1; font-size: 13px; }
            .developer-tagline { margin-top: 13px; padding-top: 12px; border-top: 1px solid rgba(212,175,55,.25); color: #d4af37; font-size: 12px; font-weight: 700; letter-spacing: .2px; }
            @media (max-width: 600px) { .developer-footer { margin-top: 24px; padding: 21px 14px; } .developer-message { font-size: 12px; } .developer-tagline { font-size: 11px; } }
        </style>
        '''
        body = response.get_data(as_text=True)
        if "</body>" in body.lower() and "developer-footer" not in body:
            index = body.lower().rfind("</body>")
            body = body[:index] + footer + body[index:]
            response.set_data(body)
    return response
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.secret_key = os.getenv("FLASK_SECRET_KEY")

if not app.secret_key:
    raise RuntimeError("FLASK_SECRET_KEY is missing from .env")

# ==================================================
# SESSION COOKIE SECURITY
# ==================================================

app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Keep this False for local HTTP development.
# Set SESSION_COOKIE_SECURE=True in .env when the site uses HTTPS.
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("SESSION_COOKIE_SECURE", "false").strip().lower()
    in ("1", "true", "yes", "on")
)

# Expire logged-in sessions after 30 minutes of inactivity.
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(minutes=30)
app.config["SESSION_REFRESH_EACH_REQUEST"] = True

# Cloud AI configuration. Set GEMINI_API_KEY in Render Environment Variables.
GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-hydrogen").strip()


# ==================================================
# COMMON DESIGN
# ==================================================

STYLE = """
<style>
:root {
    --ink: #172033;
    --muted: #64748b;
    --primary: #4f46e5;
    --primary-dark: #3730a3;
    --surface: #ffffff;
    --canvas: #f5f7fb;
    --line: #e5eaf2;
    --shadow: 0 12px 32px rgba(15, 23, 42, .06);
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
    margin: 0; background: var(--canvas); color: var(--ink);
    font-family: Inter, ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    line-height: 1.6;
}
a { color: var(--primary); }
.topbar {
    min-height: 70px; padding: 0 30px; display: flex; align-items: center;
    justify-content: space-between; gap: 18px; background: #fff;
    border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 20;
}
.brand { display:flex; align-items:center; gap:11px; color:var(--ink); font-size:19px; font-weight:800; text-decoration:none; letter-spacing:-.5px; }
.brand-mark { width:36px; height:36px; display:grid; place-items:center; border-radius:12px; color:#fff; background:linear-gradient(135deg,#6366f1,#4338ca); font-weight:800; }
.top-links { display:flex; align-items:center; gap:20px; }
.top-links a { color:#475569; text-decoration:none; font-size:14px; font-weight:600; }
.top-links a:hover { color:var(--primary); }
.app-shell { display:flex; min-height:calc(100vh - 70px); }
.sidebar { width:248px; flex:0 0 248px; padding:25px 16px; background:#fff; border-right:1px solid var(--line); }
.side-label { padding:8px 12px; color:#94a3b8; font-size:10px; font-weight:800; letter-spacing:1.3px; text-transform:uppercase; }
.side-link { display:flex; align-items:center; gap:12px; padding:11px 13px; margin:3px 0; border-radius:10px; color:#526078; text-decoration:none; font-size:13px; font-weight:650; transition:.18s ease; }
.side-link:hover { color:var(--primary); background:#f3f4ff; }
.side-link.active { color:var(--primary-dark); background:#eef2ff; box-shadow:inset 3px 0 #6366f1; }
.side-icon { width:22px; text-align:center; font-size:16px; }
.main-area { min-width:0; flex:1; }
.container { width:min(1200px,100%); margin:0 auto; padding:34px 38px 55px; }
.card { background:var(--surface); padding:24px; border:1px solid var(--line); border-radius:16px; margin-bottom:20px; box-shadow:var(--shadow); }
.card h2,.card h3 { margin-top:0; letter-spacing:-.35px; }
h1 { font-size:clamp(25px,3vw,34px); line-height:1.2; letter-spacing:-1px; margin:12px 0 18px; }
h2 { font-size:21px; }
h3 { font-size:17px; }
p { color:#526078; }
.grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(235px,1fr)); gap:18px; }
.grid > .card { margin:0; min-height:190px; display:flex; flex-direction:column; align-items:flex-start; transition:transform .18s ease, box-shadow .18s ease, border-color .18s ease; }
.grid > .card:hover { transform:translateY(-3px); border-color:#c7d2fe; box-shadow:0 16px 36px rgba(79,70,229,.10); }
.grid > .card h3 { margin:7px 0 4px; color:#202b42; }
.grid > .card p { font-size:13px; line-height:1.55; margin:5px 0 18px; }
.grid > .card .btn,.grid > .card button { margin-top:auto; }
input,textarea,select { width:100%; padding:12px 14px; margin:8px 0 16px; border:1px solid #d7deea; border-radius:9px; background:#fff; color:var(--ink); font:inherit; }
input:focus,textarea:focus,select:focus { outline:3px solid #e0e7ff; border-color:#818cf8; }
input[type=checkbox] { width:auto; margin-right:8px; }
label { color:#344158; font-size:13px; font-weight:700; }
button,.btn { display:inline-flex; align-items:center; justify-content:center; gap:8px; background:var(--primary); color:#fff; padding:11px 17px; border:0; border-radius:9px; cursor:pointer; text-decoration:none; font:inherit; font-size:13px; font-weight:700; transition:.18s ease; }
button:hover,.btn:hover { background:var(--primary-dark); transform:translateY(-1px); }
button:disabled { opacity:.55; cursor:not-allowed; transform:none; }
.btn-secondary { background:#e9edf5; color:#334155; }
.btn-secondary:hover { background:#dce3ef; color:#1e293b; }
.error { color:#b91c1c; }.success { color:#15803d; }
pre { background:#111827; color:#e2e8f0; padding:17px; border-radius:11px; white-space:pre-wrap; overflow-wrap:anywhere; line-height:1.65; overflow-x:auto; }
.roadmap-content { background:#fff; border:1px solid #e5eaf2; border-radius:14px; padding:25px 28px; color:#334155; line-height:1.75; overflow-wrap:anywhere; }
.roadmap-content h3 { color:#312e81; font-size:18px; margin:25px 0 10px; padding:0 0 9px; border-bottom:1px solid #e8eaf4; }
.roadmap-content h4 { color:#3730a3; font-size:15px; margin:18px 0 8px; }
.roadmap-content p { margin:9px 0 13px; color:#475569; }
.roadmap-content ul,.roadmap-content ol { padding-left:24px; margin:10px 0 17px; }
.roadmap-content li { padding:4px 0 4px 3px; color:#475569; }
.roadmap-content li::marker { color:#6366f1; }
.roadmap-content strong { color:#1e293b; font-weight:750; }
@media(max-width:650px) { .roadmap-content { padding:18px; } .roadmap-content h3 { font-size:16px; } }
table { width:100%; border-collapse:collapse; }
th,td { padding:12px; border-bottom:1px solid var(--line); text-align:left; }
th { color:#475569; background:#f8fafc; font-size:12px; }
.hero { padding:27px 30px; margin-bottom:26px; border-radius:18px; color:#fff; background:linear-gradient(120deg,#312e81,#4f46e5 58%,#818cf8); box-shadow:0 16px 35px rgba(79,70,229,.18); }
.hero h1 { margin:0 0 8px; color:#fff; }.hero p { color:#e0e7ff; margin:0; }
.section-heading { display:flex; align-items:end; justify-content:space-between; gap:12px; margin:28px 0 16px; }
.section-heading h2 { margin:0; }.muted { color:var(--muted); font-size:13px; }
@media(max-width:850px) { .sidebar { width:210px; flex-basis:210px; } .container { padding:26px 22px 45px; } }
@media(max-width:650px) {
 .topbar { min-height:62px; padding:0 16px; }.top-links { gap:12px; }.top-links a { font-size:12px; }
 .app-shell { display:block; }.sidebar { width:100%; padding:9px 12px; border-right:0; border-bottom:1px solid var(--line); display:flex; gap:5px; overflow-x:auto; white-space:nowrap; }
 .side-label { display:none; }.side-link { flex:0 0 auto; padding:9px 11px; font-size:12px; }.side-icon { display:none; }
 .container { padding:20px 14px 38px; }.card { padding:19px; border-radius:13px; }.grid { grid-template-columns:1fr; gap:13px; }.grid > .card { min-height:160px; }
 .hero { padding:22px; }
}


body[data-theme="light"] {
    color-scheme: light;
    --ink:#172033; --muted:#64748b; --primary:#4f46e5; --primary-dark:#3730a3;
    --surface:#ffffff; --canvas:#f5f7fb; --line:#e5eaf2;
    --shadow:0 12px 32px rgba(15,23,42,.06);
    color:var(--ink); background:var(--canvas);
}
body[data-theme="light"] .topbar,
body[data-theme="light"] .sidebar,
body[data-theme="light"] .card,
body[data-theme="light"] .roadmap-content,
body[data-theme="light"] section,
body[data-theme="light"] article,
body[data-theme="light"] fieldset {
    background-color:var(--surface); color:var(--ink); border-color:var(--line);
}
body[data-theme="light"] input,
body[data-theme="light"] textarea,
body[data-theme="light"] select {
    background:#fff !important; color:#172033 !important; border-color:#d7deea !important; color-scheme:light;
}
body[data-theme="light"] p,
body[data-theme="light"] li,
body[data-theme="light"] label,
body[data-theme="light"] small,
body[data-theme="light"] td,
body[data-theme="light"] th,
body[data-theme="light"] .top-links a,
body[data-theme="light"] .muted { color:#526078; }
body[data-theme="light"] h1,
body[data-theme="light"] h2,
body[data-theme="light"] h3,
body[data-theme="light"] h4 { color:#172033; }

/* Consistent dark theme across every page and feature */
body[data-theme="dark"] {
    color-scheme: dark;
    --ink:#e8edf7; --muted:#a7b3c7; --primary:#9295ff; --primary-dark:#b6b8ff;
    --surface:#172033; --canvas:#0b1120; --line:#303c52;
    --shadow:0 12px 32px rgba(0,0,0,.25);
    color:var(--ink); background:var(--canvas);
}
body[data-theme="dark"] .topbar,
body[data-theme="dark"] .sidebar,
body[data-theme="dark"] .card,
body[data-theme="dark"] .roadmap-content,
body[data-theme="dark"] .container,
body[data-theme="dark"] section,
body[data-theme="dark"] article,
body[data-theme="dark"] fieldset {
    background-color:var(--surface); color:var(--ink); border-color:var(--line);
}
body[data-theme="dark"] .topbar { background:#111a2b; }
body[data-theme="dark"] p,
body[data-theme="dark"] li,
body[data-theme="dark"] label,
body[data-theme="dark"] small,
body[data-theme="dark"] td,
body[data-theme="dark"] th,
body[data-theme="dark"] .top-links a,
body[data-theme="dark"] .side-link,
body[data-theme="dark"] .muted,
body[data-theme="dark"] .roadmap-content p,
body[data-theme="dark"] .roadmap-content li { color:#c5cede; }
body[data-theme="dark"] h1,
body[data-theme="dark"] h2,
body[data-theme="dark"] h3,
body[data-theme="dark"] h4,
body[data-theme="dark"] .brand,
body[data-theme="dark"] .roadmap-content strong { color:#f3f6ff; }
body[data-theme="dark"] .side-link:hover,
body[data-theme="dark"] .side-link.active { color:#d9dcff; background:#293653; }
body[data-theme="dark"] input,
body[data-theme="dark"] textarea,
body[data-theme="dark"] select {
    background:#0e1728 !important; color:#f1f5f9 !important;
    border-color:#43516a !important; color-scheme:dark;
}
body[data-theme="dark"] input::placeholder,
body[data-theme="dark"] textarea::placeholder { color:#9aa8bd; }
body[data-theme="dark"] th { background:#202d43; }
body[data-theme="dark"] tr,
body[data-theme="dark"] td { border-color:var(--line); }
body[data-theme="dark"] .btn-secondary { background:#334155; color:#f1f5f9; }
body[data-theme="dark"] .btn-secondary:hover { background:#475569; }
body[data-theme="dark"] .roadmap-content h3,
body[data-theme="dark"] .roadmap-content h4 { color:#c9ccff; border-color:#35425a; }
body[data-theme="dark"] pre,
body[data-theme="dark"] code { background:#080e1a; color:#e5eaf5; border-color:#344158; }
body[data-theme="dark"] a:not(.btn):not(.brand):not(.side-link) { color:#aeb4ff; }
body[data-theme="dark"] .hero { color:#fff; background:linear-gradient(120deg,#25245f,#3730a3 58%,#5558c9); }
body[data-theme="dark"] .container,
body[data-theme="dark"] .container > div,
body[data-theme="dark"] .card > div,
body[data-theme="dark"] .result-card,
body[data-theme="dark"] .question-card,
body[data-theme="dark"] .profile-section { background-color:var(--surface); color:var(--ink); }
body[data-theme="dark"] .card p,
body[data-theme="dark"] .card li,
body[data-theme="dark"] .card span,
body[data-theme="dark"] .card label { color:#c5cede; }
body[data-theme="dark"] .card h1,
body[data-theme="dark"] .card h2,
body[data-theme="dark"] .card h3,
body[data-theme="dark"] .card h4 { color:#f3f6ff; }
body[data-theme="dark"] hr { border-color:var(--line); }
body[data-theme="dark"] pre,
body[data-theme="dark"] code { background:#080e1a !important; color:#e5eaf5 !important; border-color:#344158; }
body[data-theme="dark"] .roadmap-content { background:#172033 !important; }
body[data-theme="dark"] .roadmap-content h3,
body[data-theme="dark"] .roadmap-content h4 { color:#c9ccff !important; border-color:#35425a; }
.theme-toggle { display:inline-flex; align-items:center; justify-content:center; gap:7px; padding:8px 12px; border:1px solid var(--line); border-radius:9px; background:var(--surface); color:var(--ink); font-size:12px; font-weight:700; cursor:pointer; white-space:nowrap; }
.theme-toggle:hover { background:var(--canvas); transform:none; }
.profile-icon-link { width:38px; height:38px; display:inline-flex; align-items:center; justify-content:center; border:1px solid var(--line); border-radius:50%; background:var(--surface); color:var(--ink); text-decoration:none; font-size:18px; }
.profile-icon-link:hover { border-color:var(--primary); background:var(--canvas); }
.standalone-controls { position:fixed; z-index:1000; top:12px; right:14px; display:flex; align-items:center; gap:8px; }

/* Phone and small-tablet layout */
@media(max-width:650px) {
    html, body { width:100%; max-width:100%; overflow-x:hidden; }
    .topbar { min-height:60px; height:auto; padding:10px 12px; flex-wrap:wrap; gap:9px; }
    .brand { font-size:16px; gap:8px; }
    .brand-mark { width:31px; height:31px; border-radius:9px; }
    .top-links { width:100%; display:flex; justify-content:flex-end; align-items:center; gap:10px; flex-wrap:wrap; }
    .top-links a { font-size:12px; }
    .theme-toggle { min-height:36px; padding:7px 10px; font-size:12px; }
    .app-shell { display:flex; flex-direction:column; width:100%; min-height:calc(100vh - 60px); }
    .sidebar { width:100%; max-width:100%; flex:0 0 auto; display:flex; flex-direction:row; align-items:center; gap:6px; padding:9px 10px; overflow-x:auto; overflow-y:hidden; white-space:nowrap; border-right:0; border-bottom:1px solid var(--line); -webkit-overflow-scrolling:touch; }
    .sidebar::-webkit-scrollbar { height:3px; }
    .side-label { display:none; }
    .side-link { flex:0 0 auto; margin:0; padding:9px 11px; font-size:12px; }
    .side-icon { display:inline; width:auto; font-size:13px; }
    .main-area { width:100%; min-width:0; }
    .container { width:100%; max-width:100%; margin:0; padding:16px 12px 32px; }
    .card { width:100%; max-width:100%; padding:17px 15px; margin-bottom:14px; border-radius:12px; }
    h1 { font-size:25px; overflow-wrap:anywhere; }
    h2 { font-size:19px; }
    h3 { font-size:16px; }
    p { overflow-wrap:anywhere; }
    .grid { grid-template-columns:minmax(0,1fr); gap:12px; }
    .grid > .card { min-height:0; }
    input, textarea, select { width:100%; min-width:0; font-size:16px; padding:12px; }
    button, .btn { min-height:40px; max-width:100%; }
    .hero { padding:19px 16px; margin-bottom:17px; }
    .roadmap-content { padding:16px 14px; font-size:14px; }
    .roadmap-content h3 { font-size:16px; }
    table { display:block; width:100%; overflow-x:auto; white-space:nowrap; }
    pre { max-width:100%; font-size:12px; padding:13px; }
    .section-heading { align-items:flex-start; flex-direction:column; }
}
@media(min-width:651px) and (max-width:850px) {
    .sidebar { width:205px; flex-basis:205px; }
    .container { padding:24px 18px 40px; }
    .grid { grid-template-columns:repeat(auto-fit,minmax(205px,1fr)); }
}
/* Full-page loading indicator for AI actions and form submissions */
.loading-overlay { position:fixed; inset:0; z-index:9999; display:none; align-items:center; justify-content:center; flex-direction:column; gap:16px; padding:20px; background:rgba(245,247,251,.92); backdrop-filter:blur(7px); color:#1e293b; text-align:center; }
.loading-overlay.show { display:flex; }
.loading-orbit { width:66px; height:66px; position:relative; border:5px solid #c7d2fe; border-top-color:#4f46e5; border-radius:50%; animation:placeprep-spin .8s linear infinite; }
.loading-orbit:after { content:'✦'; position:absolute; inset:0; display:grid; place-items:center; color:#4f46e5; font-size:22px; animation:placeprep-spin 1.5s linear infinite reverse; }
.loading-message { font-weight:750; font-size:15px; }
.loading-subtext { color:#64748b; font-size:12px; }
@keyframes placeprep-spin { to { transform:rotate(360deg); } }
body[data-theme="dark"] .loading-overlay { background:rgba(8,14,27,.94); color:#f1f5f9; }
body[data-theme="dark"] .loading-subtext { color:#a7b3c7; }
/* Celebration for a perfect quiz result */
.celebration { position:relative; overflow:hidden; text-align:center; border:1px solid #fbcfe8; background:linear-gradient(135deg,#fff7ed,#fdf2f8,#eef2ff); padding:26px 18px; border-radius:16px; margin-bottom:20px; }
.celebration h1 { color:#9d174d; margin:8px 0; }
.celebration p { color:#831843; }
.flower-rain { position:absolute; inset:0; pointer-events:none; overflow:hidden; }
.flower-rain span { position:absolute; top:-35px; font-size:24px; animation:flower-fall 4.8s linear infinite; opacity:.9; }
.flower-rain span:nth-child(1){left:5%;animation-delay:0s}.flower-rain span:nth-child(2){left:18%;animation-delay:1.1s}.flower-rain span:nth-child(3){left:31%;animation-delay:.4s}.flower-rain span:nth-child(4){left:47%;animation-delay:1.8s}.flower-rain span:nth-child(5){left:63%;animation-delay:.7s}.flower-rain span:nth-child(6){left:78%;animation-delay:1.4s}.flower-rain span:nth-child(7){left:92%;animation-delay:2.1s}
@keyframes flower-fall { 0%{transform:translateY(-25px) rotate(0deg);opacity:0} 12%{opacity:1} 100%{transform:translateY(300px) rotate(320deg);opacity:0} }
body[data-theme="dark"] .celebration { background:linear-gradient(135deg,#3a2035,#30213c,#202b4a); border-color:#74405f; }
body[data-theme="dark"] .celebration h1,body[data-theme="dark"] .celebration p { color:#ffe4f1; }
</style>
<script>
(function () {
    function initPlacePrepTheme() {
        var body = document.body;
        if (!body) return;
        var theme = 'light';
        try { theme = localStorage.getItem('placeprep-theme') || 'light'; } catch (e) {}
        function apply(themeValue) {
            body.setAttribute('data-theme', themeValue);
            var button = document.getElementById('themeToggle');
            if (button) {
                button.textContent = themeValue === 'dark' ? '☀️ Light' : '🌙 Dark';
                button.setAttribute('aria-label', themeValue === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
            }
        }
        apply(theme === 'dark' ? 'dark' : 'light');
        var toggle = document.getElementById('themeToggle');
        if (!toggle && !document.querySelector('.topbar')) {
            var controls = document.createElement('div');
            controls.className = 'standalone-controls';
            toggle = document.createElement('button');
            toggle.type = 'button';
            toggle.id = 'themeToggle';
            toggle.className = 'theme-toggle';
            controls.appendChild(toggle);
            var profile = document.createElement('a');
            profile.className = 'profile-icon-link';
            profile.href = '/student-profile';
            profile.title = 'My Profile';
            profile.setAttribute('aria-label', 'My Profile');
            profile.textContent = '👤';
            controls.appendChild(profile);
            document.body.appendChild(controls);
            apply(theme === 'dark' ? 'dark' : 'light');
        }
        if (toggle && !toggle.dataset.themeBound) {
            toggle.dataset.themeBound = 'true';
            toggle.addEventListener('click', function () {
                var next = body.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
                try { localStorage.setItem('placeprep-theme', next); } catch (e) {}
                apply(next);
            });
        }
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initPlacePrepTheme);
    else initPlacePrepTheme();
})();
(function () {
    function initPlacePrepLoading() {
        if (!document.body || document.getElementById('placeprepLoadingOverlay')) return;
        var overlay = document.createElement('div');
        overlay.id = 'placeprepLoadingOverlay';
        overlay.className = 'loading-overlay';
        overlay.setAttribute('role', 'status');
        overlay.setAttribute('aria-live', 'polite');
        overlay.innerHTML = '<div class="loading-orbit"></div><div class="loading-message">Please wait…</div><div class="loading-subtext">PlacePrep AI is preparing your request.</div>';
        document.body.appendChild(overlay);
        document.querySelectorAll('form[method="post" i], form:not([method])').forEach(function (form) {
            form.addEventListener('submit', function (event) {
                if (event.defaultPrevented || form.dataset.noLoading === 'true') return;
                var message = 'Please wait…';
                var action = form.querySelector('input[name="action"]');
                if (action && action.value === 'generate') message = 'Creating your fresh questions…';
                else if (action && action.value === 'submit') message = 'Checking your answers…';
                overlay.querySelector('.loading-message').textContent = message;
                overlay.classList.add('show');
                form.querySelectorAll('button[type="submit"], button:not([type])').forEach(function (button) { button.disabled = true; });
            });
        });
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initPlacePrepLoading);
    else initPlacePrepLoading();
})();
</script>
"""


def page(content, title="PlacePrep AI", **context):
    return render_template_string("""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <title>{{ title }} | PlacePrep AI</title>
        <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
        <meta name="theme-color" content="#0b1120">
        <script>try{document.documentElement.dataset.savedTheme=localStorage.getItem("placeprep-theme")||"light";}catch(e){document.documentElement.dataset.savedTheme="light";}</script>
    """ + STYLE + """
    </head>
    <body data-student="{{ 'true' if session.get('role') == 'STUDENT' else 'false' }}">
        <header class="topbar">
            <a class="brand" href="/"><span class="brand-mark">P</span>PlacePrep AI</a>
            <div class="top-links">
                <button type="button" class="theme-toggle" id="themeToggle" aria-label="Switch theme">🌙 Dark</button>
                {% if session.get('role') == 'STUDENT' %}
                    <a class="profile-icon-link" href="/student-profile" title="My Profile" aria-label="My Profile">👤</a>
                {% endif %}
                {% if session.get('user_id') %}
                    <a href="/dashboard">Dashboard</a>
                    <a href="/logout">Logout</a>
                {% else %}
                    <a href="/login">Login</a>
                    <a href="/register">Register</a>
                {% endif %}
            </div>
        </header>
        <div class="app-shell">
        <main class="main-area"><div class="container">
            """ + content + """
        </div></main>
        </div>
        <script>
        (function () {
            const body = document.body;
            const toggle = document.getElementById('themeToggle');
            let savedTheme = document.documentElement.dataset.savedTheme || 'light';
            try { savedTheme = localStorage.getItem('placeprep-theme') || savedTheme; } catch (e) {}
            function applyTheme(theme) {
                body.setAttribute('data-theme', theme);
                if (toggle) {
                    toggle.textContent = theme === 'dark' ? '☀️ Light' : '🌙 Dark';
                    toggle.setAttribute('aria-label', theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme');
                }
            }
            applyTheme(savedTheme);
            if (toggle && !toggle.dataset.themeBound) {
                toggle.dataset.themeBound = 'true';
                toggle.addEventListener('click', function () {
                    const next = body.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
                    try { localStorage.setItem('placeprep-theme', next); } catch (e) {}
                    applyTheme(next);
                });
            }
        })();
        </script>
    </body>
    </html>
    """, title=title, **context)



def logged_in():
    return "user_id" in session


# ==================================================
# CSRF PROTECTION
# ==================================================

@app.before_request
def protect_post_requests():
    # Create the token before the page is rendered so the same token is
    # stored in the session and included in every form.
    if "_csrf_token" not in session:
        session["_csrf_token"] = secrets.token_urlsafe(32)

    if request.method == "POST":
        expected_token = session.get("_csrf_token", "")
        submitted_token = request.form.get("_csrf_token", "")

        if (
            not expected_token
            or not submitted_token
            or not hmac.compare_digest(expected_token, submitted_token)
        ):
            return (
                "Invalid or missing security token. "
                "Please refresh the page and try again.",
                400
            )


@app.context_processor
def inject_csrf_token():
    return {"csrf_token": lambda: session.get("_csrf_token", "")}


def format_ai_markdown(value):
    """Render common AI Markdown as safe, readable HTML without extra packages."""
    lines = (value or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    output = []
    paragraph = []
    list_type = None

    def inline(text):
        safe = html.escape(text.strip())
        safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)
        safe = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", safe)
        return safe

    def flush_paragraph():
        if paragraph:
            output.append('<p>' + ' '.join(inline(x) for x in paragraph) + '</p>')
            paragraph.clear()

    def close_list():
        nonlocal list_type
        if list_type:
            output.append('</ul>' if list_type == 'ul' else '</ol>')
            list_type = None

    for raw in lines:
        line = raw.strip()
        if not line:
            flush_paragraph()
            close_list()
            continue

        heading = re.match(r"^(?:#{1,3}\s+|\*\*(.+?)\*\*\s*$)", line)
        if heading:
            flush_paragraph()
            close_list()
            if line.startswith('#'):
                level = min(len(line) - len(line.lstrip('#')), 3)
                text_value = line[level:].strip()
            else:
                level = 2
                text_value = heading.group(1)
            output.append(f'<h{level + 1}>' + inline(text_value) + f'</h{level + 1}>')
            continue

        bullet = re.match(r"^\s*[-*]\s+(.+)$", raw)
        numbered = re.match(r"^\s*\d+[.)]\s+(.+)$", raw)
        if bullet or numbered:
            flush_paragraph()
            wanted = 'ul' if bullet else 'ol'
            if list_type != wanted:
                close_list()
                output.append('<ul>' if wanted == 'ul' else '<ol>')
                list_type = wanted
            output.append('<li>' + inline((bullet or numbered).group(1)) + '</li>')
            continue

        close_list()
        paragraph.append(line)

    flush_paragraph()
    close_list()
    return ''.join(output)


def ask_ai(prompt, json_mode=False):
    """Generate text using Google's hosted Gemini API (works while the laptop is off)."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "Gemini AI is not configured. Add GEMINI_API_KEY in the Render Environment settings."
        )

    generation_config = {
        "temperature": 0.4 if json_mode else 0.7,
        "maxOutputTokens": 4096 if json_mode else 4096
    }
    if json_mode:
        generation_config["responseMimeType"] = "application/json"

    payload = {
        "contents": [{"parts": [{"text": str(prompt)}]}],
        "generationConfig": generation_config
    }
    url = GEMINI_API_URL.format(model=GEMINI_MODEL)

    try:
        response = requests.post(
            url,
            headers={
                "x-goog-api-key": api_key,
                "Content-Type": "application/json"
            },
            json=payload,
            timeout=120
        )
        response.raise_for_status()
        result = response.json()
    except requests.exceptions.Timeout as error:
        raise RuntimeError("Gemini AI took too long to respond. Please try again.") from error
    except requests.exceptions.HTTPError as error:
        # Do not include request headers or the API key in user-visible errors.
        try:
            details = response.json().get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            details = ""
        status = response.status_code
        if status == 400:
            message = "Gemini rejected the request. Please try a shorter prompt."
        elif status == 401 or status == 403:
            message = "Gemini API authentication failed. Check the GEMINI_API_KEY in Render Environment settings."
        elif status == 404:
            message = "The configured Gemini model was not found or is unavailable for this API key. Check GEMINI_MODEL."
        elif status == 429:
            message = "Gemini API quota or rate limit reached. Please wait and try again."
        elif status >= 500:
            message = "Gemini AI is temporarily unavailable. Please try again later."
        else:
            message = "Gemini API request failed (HTTP " + str(status) + ")."
        app.logger.warning("Gemini API error %s: %s", status, details[:500])
        raise RuntimeError(message) from error
    except requests.exceptions.RequestException as error:
        app.logger.exception("Gemini network request failed")
        raise RuntimeError("Could not connect to Gemini AI. Please try again.") from error
    except ValueError as error:
        raise RuntimeError("Gemini returned an unreadable response. Please try again.") from error

    candidates = result.get("candidates", [])
    if not candidates:
        feedback = result.get("promptFeedback", {})
        block_reason = feedback.get("blockReason", "")
        if block_reason:
            raise RuntimeError("Gemini could not answer this prompt because it was blocked by safety settings.")
        raise RuntimeError("Gemini returned no answer. Please try again.")

    parts = candidates[0].get("content", {}).get("parts", [])
    answer = "\n".join(
        part.get("text", "") for part in parts if isinstance(part, dict)
    ).strip()
    if not answer:
        raise RuntimeError("Gemini returned an empty answer. Please try again.")
    return answer


# ==================================================
# STUDENT PERFORMANCE STORAGE
# ==================================================

def ensure_performance_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS student_performance (
            performance_id BIGINT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            activity_type VARCHAR(50) NOT NULL,
            score DECIMAL(6,2) NOT NULL,
            max_score DECIMAL(6,2) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_student_performance_user (user_id),
            INDEX idx_student_performance_activity (activity_type)
        )
    """)


def save_performance(activity_type, score, max_score):
    connection = get_db_connection()

    if not connection:
        app.logger.error("Could not save performance: database unavailable.")
        return False

    cursor = connection.cursor()

    try:
        ensure_performance_table(cursor)

        cursor.execute("""
            INSERT INTO student_performance
                (user_id, activity_type, score, max_score)
            VALUES (%s, %s, %s, %s)
        """, (session["user_id"], activity_type, score, max_score))

        connection.commit()
        return True

    except Exception:
        connection.rollback()
        app.logger.exception("Unable to save student performance.")
        return False

    finally:
        cursor.close()
        connection.close()


# ==================================================
# HOME
# ==================================================

@app.route("/")
def home():
    return page("""
    <div class="card">
        <h1>Welcome to PlacePrep AI</h1>
        <p>Your AI-powered placement preparation platform.</p>
        <a class="btn" href="/register">Get Started</a>
        <a class="btn btn-secondary" href="/login">Login</a>
    </div>
    """, "Home")


# ==================================================
# REGISTRATION
# ==================================================

@app.route("/register", methods=["GET", "POST"])
def register():
    message = ""

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")

        # Public registration is always restricted to STUDENT.
        # Never trust a role value submitted by the browser.
        success, result = register_user(
            username, email, password, "STUDENT"
        )

        if success:
            return redirect(url_for("login"))

        message = str(result)

    return page("""
    <div class="card">
        <h1>Create Student Account</h1>
        <p class="error">{{ message }}</p>

        <form method="POST">\n            <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">
            <label>Username</label>
            <input name="username" required>

            <label>Email</label>
            <input type="email" name="email" required>

            <label>Password</label>
            <input type="password" name="password" minlength="8" required>

            <label>Account Type</label>
            <input value="Student" disabled>

            <button type="submit">Register</button>
        </form>

        <p>Already registered? <a href="/login">Login</a></p>
    </div>
    """, "Register", message=message)


# ==================================================
# LOGIN
# ==================================================

@app.route("/login", methods=["GET", "POST"])
def login():
    message = ""

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        # Check the account lock before attempting authentication.
        remaining_seconds = get_account_lock_remaining(email)

        if remaining_seconds > 0:
            remaining_minutes = max(
                1,
                (remaining_seconds + 59) // 60
            )
            message = (
                "Account temporarily locked due to too many failed "
                "login attempts. Please try again in "
                f"{remaining_minutes} minute(s)."
            )
        else:
            user = authenticate_user(email, password)

            if user:
                # Start a clean authenticated session and issue a fresh CSRF token.
                session.clear()
                session["_csrf_token"] = secrets.token_urlsafe(32)
                session.permanent = True
                session["user_id"] = user["user_id"]
                session["username"] = user["username"]
                session["role"] = user["role"]

                return redirect(url_for("dashboard"))

            # Check again after authentication because this attempt may
            # have been the fifth failed attempt and triggered lockout.
            remaining_seconds = get_account_lock_remaining(email)

            if remaining_seconds > 0:
                remaining_minutes = max(
                    1,
                    (remaining_seconds + 59) // 60
                )
                message = (
                    "Account temporarily locked due to too many failed "
                    "login attempts. Please try again in "
                    f"{remaining_minutes} minute(s)."
                )
            else:
                message = "Invalid email or password."

    safe_message = html.escape(message)

    return page("""
    <div class="card">
        <h1>Login</h1>
        <p class="error">""" + safe_message + """</p>

        <form method="POST">
            <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">
            <label>Email</label>
            <input type="email" name="email" required>

            <label>Password</label>
            <input type="password" name="password" required>

            <button type="submit">Login</button>
        </form>

        <p>New user? <a href="/register">Create Account</a></p>
    </div>
    """, "Login")

# ==================================================
# DASHBOARD
# ==================================================

@app.route("/dashboard")
def dashboard():
    if not logged_in():
        return redirect(url_for("login"))

    role = session.get("role")
    username = html.escape(str(session.get("username", "User")))

    if role == "STUDENT":
        return page("""
        <section class="hero">
            <h1>Welcome back, """ + username + """ 👋</h1>
            <p>Your placement preparation workspace. Learn, practise and build confidence every day.</p>
        </section>
        <div class="section-heading">
            <h2>Your learning workspace</h2>
            <span class="muted">Keep moving towards your career goal</span>
        </div>

        <div class="grid">

            <div class="card">
                <h3>AI Learning Assistant</h3>
                <a class="btn" href="/ai-learning">Open</a>
            </div>

            <div class="card">
                <h3>Aptitude Practice</h3>
                <a class="btn" href="/aptitude">Open</a>
            </div>

            <div class="card">
                <h3>Logical Reasoning</h3>
                <a class="btn" href="/reasoning">Open</a>
            </div>

            <div class="card">
                <h3>Computer Fundamentals</h3>
                <p>Practice questions on programming, DBMS, SQL, operating systems, networking and cybersecurity.</p>
                <a class="btn" href="/computer-fundamentals">Start Practice</a>
            </div>

            <div class="card">
                <h3>Programming Practice</h3>
                <a class="btn" href="/programming">Open</a>
            </div>

            <div class="card">
                <h3>AI Mock Interview</h3>
                <a class="btn" href="/mock-interview">Start Interview</a>
            </div>

            <div class="card">
                <h3>AI Resume Analyzer</h3>
                <a class="btn" href="/resume-analyzer">Analyze Resume</a>
            </div>

            <div class="card">
                <h3>Placement Drives</h3>
                <p>Campus placement opportunities and applications.</p>
                <button class="btn-secondary" disabled>
                    Coming Soon
                </button>
            </div>

            <div class="card">
                <h3>My Performance</h3>
                <a class="btn" href="/my-performance">View Performance</a>
            </div>

            <div class="card">
                <h3>Student Profile</h3>
                <a class="btn" href="/student-profile">Open Profile</a>
            </div>

            <div class="card">
                <h3>AI Career Roadmap</h3>
                <p>Get a personalized career path and learning plan.</p>
                <a class="btn" href="/career-roadmap">Create Roadmap</a>
            </div>

        </div>
        """, "Student Dashboard")

    if role == "PLACEMENT_OFFICER":
        return page("""
        <div class="card">
            <h1>Placement Officer Dashboard</h1>
            <p>Placement management features are planned for a future update.</p>
        </div>
        """, "Placement Officer Dashboard")

    if role == "ADMIN":
        return page("""
        <div class="card">
            <h1>Admin Dashboard</h1>
            <p>Administration features are planned for a future update.</p>
        </div>
        """, "Admin Dashboard")

    return redirect(url_for("login"))


# ==================================================
# AI LEARNING ASSISTANT
# ==================================================

def ensure_learning_history_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS learning_history (
            learning_id BIGINT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            help_type VARCHAR(80) NOT NULL,
            topic VARCHAR(2000) NOT NULL,
            programming_language VARCHAR(40) NOT NULL DEFAULT 'Not specified',
            learning_level VARCHAR(30) NOT NULL DEFAULT 'Beginner',
            ai_response MEDIUMTEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_learning_history_user (user_id),
            INDEX idx_learning_history_created (created_at)
        )
    """)


@app.route("/ai-learning", methods=["GET", "POST"])
def ai_learning():
    if not logged_in():
        return redirect(url_for("login"))

    answer = ""
    error = ""
    question = ""
    help_type = "Explain a topic"
    language = "Python"
    learning_level = "Beginner"
    history = []

    allowed_help_types = [
        "Explain a topic",
        "Show code with explanation",
        "Debug my code",
        "Give practice questions",
        "Prepare me for an interview"
    ]
    allowed_languages = [
        "Python", "C", "C++", "Java", "JavaScript", "PHP", "SQL", "HTML/CSS"
    ]
    allowed_levels = ["Beginner", "Intermediate", "Advanced"]

    if request.method == "POST":
        question = request.form.get("question", "").strip()
        help_type = request.form.get("help_type", "Explain a topic").strip()
        language = request.form.get("language", "Python").strip()
        learning_level = request.form.get("learning_level", "Beginner").strip()

        if help_type not in allowed_help_types:
            help_type = "Explain a topic"
        if language not in allowed_languages:
            language = "Python"
        if learning_level not in allowed_levels:
            learning_level = "Beginner"

        if not question:
            error = "Please enter a topic, question or code first."
        elif len(question) > 12000:
            error = "Please keep your input under 12,000 characters."
        else:
            learning_instructions = {
                "Explain a topic": "Explain from fundamentals, define technical words, use a real-world example, give a simple example, recap, and ask three short check-understanding questions.",
                "Show code with explanation": f"Teach the concept and provide a complete, runnable {language} example. Explain important lines, show expected output, common mistakes, and one practice task.",
                "Debug my code": f"Act as a careful {language} debugging tutor. Identify the likely error, explain why it happens, provide the corrected complete code when enough code is supplied, explain the changes, and show how to test it. Never claim code was executed.",
                "Give practice questions": "Create five progressively harder practice questions. Put the answer key after all questions so the learner can attempt them first. Explain each answer briefly.",
                "Prepare me for an interview": "Prepare the learner for a placement interview. Give five relevant interview questions with clear sample answers, one practical example, and three possible follow-up questions."
            }

            try:
                prompt = f"""You are PlacePrep AI, a patient programming and computer-science tutor helping a BCA student prepare for placements.

Student level: {learning_level}
Preferred programming language: {language}
Learning mode: {help_type}

Teaching instructions:
{learning_instructions[help_type]}

Student's question, topic or code:
{question}

Rules:
- Use simple, accurate English appropriate to the selected level.
- Teach understanding, not memorization; explain unfamiliar terms.
- Use headings and numbered steps where useful.
- For code, use complete code blocks and do not omit required imports or setup.
- For debugging, distinguish confirmed errors from possible causes and do not invent execution results.
- Keep the answer focused and practical for college learning and placement preparation.
"""
                answer = ask_ai(prompt)
                if not answer:
                    error = "The AI returned an empty response. Please try again."
                else:
                    connection = get_db_connection()
                    if connection:
                        cursor = connection.cursor()
                        try:
                            ensure_learning_history_table(cursor)
                            cursor.execute("""
                                INSERT INTO learning_history
                                    (user_id, help_type, topic, programming_language,
                                     learning_level, ai_response)
                                VALUES (%s, %s, %s, %s, %s, %s)
                            """, (
                                session["user_id"], help_type, question,
                                language, learning_level, answer
                            ))
                            connection.commit()
                        except Exception:
                            connection.rollback()
                            app.logger.exception("Could not save AI learning history.")
                            error = "Your answer was generated, but its history could not be saved."
                        finally:
                            cursor.close()
                            connection.close()
                    else:
                        error = "Your answer was generated, but the database is unavailable, so history was not saved."
            except Exception:
                app.logger.exception("AI Learning Assistant error")
                error = "Unable to generate an answer. Check that Gemini is running and try again."

    connection = get_db_connection()
    if connection:
        cursor = connection.cursor(dictionary=True)
        try:
            ensure_learning_history_table(cursor)
            connection.commit()
            cursor.execute("""
                SELECT learning_id, help_type, topic, programming_language,
                       learning_level, ai_response, created_at
                FROM learning_history
                WHERE user_id = %s
                ORDER BY learning_id DESC
                LIMIT 10
            """, (session["user_id"],))
            history = cursor.fetchall()
        except Exception:
            app.logger.exception("Could not load AI learning history.")
        finally:
            cursor.close()
            connection.close()

    safe_question = html.escape(question)
    safe_answer = html.escape(answer)
    safe_error = html.escape(error)

    history_html = ""
    for item in history:
        history_html += (
            '<div class="card"><h3>' + html.escape(item["help_type"]) + '</h3>'
            '<p><strong>Question:</strong> ' + html.escape(item["topic"][:500]) + '</p>'
            '<p><strong>Level:</strong> ' + html.escape(item["learning_level"]) +
            ' | <strong>Language:</strong> ' + html.escape(item["programming_language"]) + '</p>'
            '<details><summary>View previous AI answer</summary><pre>' +
            html.escape(item["ai_response"]) + '</pre></details></div>'
        )

    return page("""
    <div class="card">
        <h1>AI Learning Assistant</h1>
        <p>Learn concepts, write and debug code, practise questions and prepare for interviews with your local AI tutor.</p>

        <form method="POST">
            <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">

            <label for="help_type">Learning mode</label>
            <select id="help_type" name="help_type">
                <option value="Explain a topic" """ + ("selected" if help_type == "Explain a topic" else "") + """>Explain a topic</option>
                <option value="Show code with explanation" """ + ("selected" if help_type == "Show code with explanation" else "") + """>Show code with explanation</option>
                <option value="Debug my code" """ + ("selected" if help_type == "Debug my code" else "") + """>Debug my code</option>
                <option value="Give practice questions" """ + ("selected" if help_type == "Give practice questions" else "") + """>Give practice questions</option>
                <option value="Prepare me for an interview" """ + ("selected" if help_type == "Prepare me for an interview" else "") + """>Prepare me for an interview</option>
            </select>

            <label for="language">Programming language</label>
            <select id="language" name="language">
                """ + "".join(
                    '<option value="' + html.escape(item) + '"' +
                    (' selected' if language == item else '') + '>' +
                    html.escape(item) + '</option>' for item in allowed_languages
                ) + """
            </select>

            <label for="learning_level">Your learning level</label>
            <select id="learning_level" name="learning_level">
                """ + "".join(
                    '<option value="' + item + '"' +
                    (' selected' if learning_level == item else '') + '>' +
                    item + '</option>' for item in allowed_levels
                ) + """
            </select>

            <label for="question">Enter your topic, question or code</label>
            <textarea id="question" name="question" rows="7" maxlength="12000"
                placeholder="Example: Explain Python functions, or paste your code and error message here." required>""" + safe_question + """</textarea>
            <button type="submit">Ask AI Tutor</button>
        </form>

        <p class="error">""" + safe_error + """</p>
        """ + (
            '<div class="card"><h2>AI Tutor\'s Answer</h2><pre>' + safe_answer + '</pre></div>'
            if answer else ""
        ) + """
        <a class="btn btn-secondary" href="/dashboard">Back to Dashboard</a>
    </div>

    <div class="card">
        <h2>Recent Learning History</h2>
        <p>Your latest 10 AI learning sessions are saved in your account.</p>
        """ + (history_html if history_html else '<p>No learning history yet. Ask your first question above.</p>') + """
    </div>
    """, "AI Learning Assistant")


# ==================================================
# APTITUDE AND LOGICAL REASONING
# ==================================================

REASONING_TOPICS = [
    "Logical Reasoning",
    "Blood Relations",
    "Direction Sense",
    "Coding Decoding",
    "Series",
    "Puzzles"
]

DEFAULT_APTITUDE_TOPICS = [
    "Quantitative Aptitude",
    "Percentages",
    "Profit and Loss",
    "Simple and Compound Interest",
    "Time and Work",
    "Time Speed and Distance",
    "Probability",
    "Averages",
    "Ratio and Proportion",
    "Number System"
]

COMPUTER_FUNDAMENTALS_TOPICS = [
    "C Programming",
    "C++ Programming",
    "Java Programming",
    "Python Programming",
    "JavaScript",
    "HTML and CSS",
    "SQL and DBMS",
    "Operating Systems",
    "Computer Networks",
    "Data Structures and Algorithms"
]

QUIZ_COUNTS = [5, 10, 15, 20]
QUIZ_DIFFICULTIES = ["Easy", "Medium", "Hard"]


def get_quiz_topics(cursor, topic_type):
    """Return the available topic names for the selected practice area."""
    # Always show all supported Computer Fundamentals topics. Questions for
    # a newly selected topic can be generated by the existing Gemini flow.
    if topic_type == "computer":
        return COMPUTER_FUNDAMENTALS_TOPICS.copy()

    cursor.execute("""
        SELECT DISTINCT topic
        FROM aptitude_questions
        WHERE topic IS NOT NULL AND TRIM(topic) <> ''
        ORDER BY topic
    """)
    database_topics = [row["topic"] for row in cursor.fetchall()]

    if topic_type == "reasoning":
        topics = [topic for topic in database_topics if topic in REASONING_TOPICS]
        return topics or REASONING_TOPICS.copy()

    topics = [
        topic for topic in database_topics
        if topic not in REASONING_TOPICS and topic not in COMPUTER_FUNDAMENTALS_TOPICS
    ]
    return topics or DEFAULT_APTITUDE_TOPICS.copy()


def parse_ai_question_response(raw_response):
    """Parse and validate the JSON question list returned by Gemini."""
    cleaned = (raw_response or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").strip()
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        first_brace = cleaned.find("{")
        last_brace = cleaned.rfind("}")
        if first_brace < 0 or last_brace <= first_brace:
            raise ValueError("The AI did not return valid JSON questions.")
        data = json.loads(cleaned[first_brace:last_brace + 1])

    if isinstance(data, dict):
        items = data.get("questions", [])
    elif isinstance(data, list):
        items = data
    else:
        items = []

    valid_questions = []
    for item in items:
        if not isinstance(item, dict):
            continue

        question_text = str(item.get("question", "")).strip()
        options = item.get("options", {})
        if isinstance(options, list) and len(options) >= 4:
            options = {
                "A": options[0],
                "B": options[1],
                "C": options[2],
                "D": options[3]
            }

        if not isinstance(options, dict):
            continue

        option_values = {
            key: str(options.get(key, options.get(key.lower(), ""))).strip()
            for key in ("A", "B", "C", "D")
        }
        correct_option = str(
            item.get("correct_option", item.get("answer", ""))
        ).strip().upper()
        explanation = str(item.get("explanation", "")).strip()

        if (
            question_text
            and all(option_values.values())
            and correct_option in ("A", "B", "C", "D")
        ):
            valid_questions.append({
                "question_text": question_text[:2000],
                "option_a": option_values["A"][:1000],
                "option_b": option_values["B"][:1000],
                "option_c": option_values["C"][:1000],
                "option_d": option_values["D"][:1000],
                "correct_option": correct_option,
                "explanation": explanation[:3000]
            })

    if not valid_questions:
        raise ValueError("The AI did not generate usable multiple-choice questions.")

    return valid_questions


def generate_quiz_questions(topic, difficulty, question_count):
    """Generate concise, fresh MCQs with the hosted Gemini model."""
    prompt = f"""Create exactly {question_count} original placement-test MCQs.
Topic: {topic}
Difficulty: {difficulty}
Audience: Indian college students.

Return only valid JSON in this format:
{{
  "questions": [
    {{
      "question": "Question text",
      "options": {{"A": "Option 1", "B": "Option 2", "C": "Option 3", "D": "Option 4"}},
      "correct_option": "A",
      "explanation": "Brief explanation in one or two sentences."
    }}
  ]
}}

Rules: exactly four distinct options per question; exactly one correct answer;
correct_option must be A, B, C, or D; questions must be distinct and factually
correct; do not repeat questions or merely change numbers; keep explanations brief.
"""
    return parse_ai_question_response(ask_ai(prompt, json_mode=True))


def store_generated_questions(cursor, topic, difficulty, questions):
    """Save non-duplicate AI questions in the existing question bank."""
    saved_ids = []

    for question in questions:
        cursor.execute("""
            SELECT aptitude_question_id
            FROM aptitude_questions
            WHERE LOWER(TRIM(question_text)) = LOWER(TRIM(%s))
            LIMIT 1
        """, (question["question_text"],))
        duplicate = cursor.fetchone()
        if duplicate:
            continue

        cursor.execute("""
            INSERT INTO aptitude_questions
            (
                topic, difficulty, question_text,
                option_a, option_b, option_c, option_d,
                correct_option, explanation
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            topic,
            difficulty,
            question["question_text"],
            question["option_a"],
            question["option_b"],
            question["option_c"],
            question["option_d"],
            question["correct_option"],
            question["explanation"]
        ))
        saved_ids.append(cursor.lastrowid)

    return saved_ids


def run_quiz(topic_type):
    if not logged_in():
        return redirect(url_for("login"))

    if session.get("role") != "STUDENT":
        return redirect(url_for("dashboard"))

    connection = get_db_connection()
    if not connection:
        return page("""
            <div class="card error">
                Database connection failed. Please try again.
            </div>
            <a class="btn" href="/dashboard">Back to Dashboard</a>
        """)

    cursor = connection.cursor(dictionary=True)
    is_reasoning = topic_type == "reasoning"
    is_computer = topic_type == "computer"
    if is_reasoning:
        activity_name = "Logical Reasoning"
        page_title = "Logical Reasoning Practice"
    elif is_computer:
        activity_name = "Computer Fundamentals"
        page_title = "Computer Fundamentals Practice"
    else:
        activity_name = "Aptitude Practice"
        page_title = "Aptitude Practice"
    error = ""
    questions = []
    selected_topic = ""
    selected_difficulty = "Medium"
    selected_count = 10

    try:
        topics = get_quiz_topics(cursor, topic_type)
        print("DEBUG TOPIC TYPE:", topic_type)
        print("DEBUG TOPICS:", topics)

        if request.method == "POST":
            action = request.form.get("action", "")

            if action == "generate":
                selected_topic = request.form.get("topic", "").strip()
                selected_difficulty = request.form.get("difficulty", "Medium").strip()
                try:
                    selected_count = int(request.form.get("question_count", "10"))
                except (TypeError, ValueError):
                    selected_count = 10

                if selected_topic not in topics:
                    error = "Please select a valid topic."
                elif selected_difficulty not in QUIZ_DIFFICULTIES:
                    error = "Please select a valid difficulty."
                elif selected_count not in QUIZ_COUNTS:
                    error = "Please select a valid question count."
                else:
                    try:
                        # Gemini may occasionally return fewer new questions or
                        # repeat questions already stored. Retry generation and
                        # then fill from unused questions in the existing bank.
                        saved_ids = []
                        generation_errors = []
                        for generation_attempt in range(2):
                            remaining = selected_count - len(saved_ids)
                            if remaining <= 0:
                                break

                            try:
                                generated = generate_quiz_questions(
                                    selected_topic,
                                    selected_difficulty,
                                    remaining
                                )
                                new_ids = store_generated_questions(
                                    cursor,
                                    selected_topic,
                                    selected_difficulty,
                                    generated
                                )
                                for question_id in new_ids:
                                    if question_id not in saved_ids:
                                        saved_ids.append(question_id)
                                connection.commit()
                            except Exception as generation_error:
                                connection.rollback()
                                generation_errors.append(str(generation_error))
                                app.logger.warning(
                                    "Question generation attempt %s failed: %s",
                                    generation_attempt + 1,
                                    generation_error
                                )

                        # Fill any remaining slots with matching questions that
                        # have not already been selected for this round.
                        remaining = selected_count - len(saved_ids)
                        if remaining > 0:
                            query = """
                                SELECT aptitude_question_id
                                FROM aptitude_questions
                                WHERE topic = %s
                                  AND (difficulty = %s OR difficulty IS NULL)
                            """
                            params = [selected_topic, selected_difficulty]
                            if saved_ids:
                                placeholders = ",".join(["%s"] * len(saved_ids))
                                query += f" AND aptitude_question_id NOT IN ({placeholders})"
                                params.extend(saved_ids)
                            query += " ORDER BY RAND() LIMIT %s"
                            params.append(remaining)
                            cursor.execute(query, tuple(params))
                            for row in cursor.fetchall():
                                saved_ids.append(row["aptitude_question_id"])

                        if len(saved_ids) < selected_count:
                            if generation_errors and not saved_ids:
                                error = (
                                    "Gemini could not create questions: "
                                    + generation_errors[-1]
                                )
                            else:
                                error = (
                                    f"Only {len(saved_ids)} unused questions are available "
                                    f"for this topic and difficulty. Gemini may have repeated "
                                    f"questions. Try another difficulty or topic, or generate "
                                    f"a smaller round."
                                )
                        else:
                            session["active_quiz_ids"] = saved_ids[:selected_count]
                            session["active_quiz_topic_type"] = topic_type
                            session["active_quiz_topic"] = selected_topic
                            session["active_quiz_difficulty"] = selected_difficulty
                            route_name = (
                                "reasoning" if is_reasoning
                                else "computer_fundamentals" if is_computer
                                else "aptitude"
                            )
                            return redirect(url_for(route_name))
                    except Exception:
                        connection.rollback()
                        app.logger.exception("AI practice question generation error")
                        error = (
                            "Unable to generate questions. Make sure Gemini is running "
                            "and the llama3.2:3b model is available. Please try again."
                        )

            elif action == "submit":
                quiz_ids = session.get("active_quiz_ids", [])
                quiz_topic_type = session.get("active_quiz_topic_type")
                if not quiz_ids or quiz_topic_type != topic_type:
                    error = "Your quiz session expired. Please generate a new round."
                else:
                    placeholders = ",".join(["%s"] * len(quiz_ids))
                    cursor.execute(
                        f"""
                        SELECT * FROM aptitude_questions
                        WHERE aptitude_question_id IN ({placeholders})
                        """,
                        tuple(quiz_ids)
                    )
                    question_rows = cursor.fetchall()
                    question_lookup = {
                        row["aptitude_question_id"]: row
                        for row in question_rows
                    }
                    questions = [
                        question_lookup[qid]
                        for qid in quiz_ids
                        if qid in question_lookup
                    ]

                    if not questions:
                        error = "The quiz questions could not be loaded. Please try again."
                    else:
                        score = 0
                        results = []
                        for q in questions:
                            selected = request.form.get(
                                str(q["aptitude_question_id"]), ""
                            ).strip().upper()
                            correct = str(q["correct_option"]).strip().upper()
                            is_correct = selected == correct
                            if is_correct:
                                score += 1
                            results.append({
                                "question": q["question_text"],
                                "selected": selected or "Not answered",
                                "correct": correct,
                                "explanation": q.get("explanation") or "",
                                "is_correct": is_correct
                            })

                        save_performance(activity_name, score, len(questions))
                        completed_topic = session.get("active_quiz_topic", "")
                        completed_difficulty = session.get(
                            "active_quiz_difficulty", "Medium"
                        )
                        session.pop("active_quiz_ids", None)
                        session.pop("active_quiz_topic_type", None)
                        session.pop("active_quiz_topic", None)
                        session.pop("active_quiz_difficulty", None)

                        return render_template_string("""
                        """ + STYLE + """
                        <div class="container">
                            <div class="card">
                                {% if score == total and total > 0 %}
                                <div class="celebration">
                                    <div class="flower-rain" aria-hidden="true"><span>🌸</span><span>🌼</span><span>🌺</span><span>🌷</span><span>🌻</span><span>🌸</span><span>🌼</span></div>
                                    <div style="position:relative;z-index:1;">
                                        <div style="font-size:38px;" aria-hidden="true">🏆 🎉</div>
                                        <h1>Congratulations! You won!</h1>
                                        <p>Perfect score! You answered every question correctly. Keep shining!</p>
                                    </div>
                                </div>
                                {% endif %}
                                <h1>Quiz Results</h1>
                                <h2>Score: {{ score }} / {{ total }}</h2>
                                <p><strong>Topic:</strong> {{ topic }}</p>
                                <p><strong>Difficulty:</strong> {{ difficulty }}</p>
                                {% for r in results %}
                                <div class="card">
                                    <h3>{{ loop.index }}. {{ r.question }}</h3>
                                    <p>Your answer: {{ r.selected }}</p>
                                    <p>Correct answer: {{ r.correct }}</p>
                                    <p>{{ r.explanation }}</p>
                                    <strong class="{{ 'success' if r.is_correct else 'error' }}">
                                        {{ "Correct" if r.is_correct else "Incorrect" }}
                                    </strong>
                                </div>
                                {% endfor %}
                                <a class="btn" href="{{ url_for('reasoning' if topic_type == 'reasoning' else 'computer_fundamentals' if topic_type == 'computer' else 'aptitude') }}">Practise Again</a>
                                <a class="btn btn-secondary" href="/my-performance">My Performance</a>
                                <a class="btn btn-secondary" href="/dashboard">Dashboard</a>
                            </div>
                        </div>
                        """, score=score, total=len(questions), results=results,
                        topic=completed_topic,
                        difficulty=completed_difficulty,
                        topic_type=topic_type)

        # Load an active quiz after redirecting from the generation form.
        if not error and session.get("active_quiz_topic_type") == topic_type:
            quiz_ids = session.get("active_quiz_ids", [])
            if quiz_ids:
                placeholders = ",".join(["%s"] * len(quiz_ids))
                cursor.execute(
                    f"""
                    SELECT * FROM aptitude_questions
                    WHERE aptitude_question_id IN ({placeholders})
                    """,
                    tuple(quiz_ids)
                )
                question_lookup = {
                    row["aptitude_question_id"]: row
                    for row in cursor.fetchall()
                }
                questions = [
                    question_lookup[qid]
                    for qid in quiz_ids
                    if qid in question_lookup
                ]
                selected_topic = session.get("active_quiz_topic", "")
                selected_difficulty = session.get("active_quiz_difficulty", "Medium")
                selected_count = len(questions)

        if questions:
            return render_template_string("""
            """ + STYLE + """
            <div class="container">
                <div class="card">
                    <h1>{{ title }}</h1>
                    <p><strong>Topic:</strong> {{ selected_topic }} | <strong>Difficulty:</strong> {{ selected_difficulty }} | <strong>Questions:</strong> {{ questions|length }}</p>
                    <form method="POST">
                        <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">
                        <input type="hidden" name="action" value="submit">
                        {% for q in questions %}
                        <div class="card">
                            <h3>{{ loop.index }}. {{ q.question_text }}</h3>
                            {% for option in ['A', 'B', 'C', 'D'] %}
                            <label style="display:block; margin:10px 0;">
                                <input type="radio" name="{{ q.aptitude_question_id }}" value="{{ option }}" required style="width:auto;">
                                {{ option }}. {{ q['option_' + option.lower()] }}
                            </label>
                            {% endfor %}
                        </div>
                        {% endfor %}
                        <button type="submit">Submit Quiz</button>
                    </form>
                    <a class="btn btn-secondary" href="/dashboard">Back to Dashboard</a>
                </div>
            </div>
            """, questions=questions, title=page_title,
            selected_topic=selected_topic,
            selected_difficulty=selected_difficulty)

        return render_template_string("""
        """ + STYLE + """
        <div class="container">
            <div class="card">
                <h1>{{ title }}</h1>
                <p>Choose a topic and difficulty. PlacePrep AI will create a fresh practice round using your local Gemini AI.</p>
                {% if error %}<p class="error">{{ error }}</p>{% endif %}
                <form method="POST">
                    <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">
                    <input type="hidden" name="action" value="generate">
                    <label for="topic">Select Topic</label>
                    <select id="topic" name="topic" required>
                        <option value="">Choose a topic</option>
                        {% for item in topics %}
                        <option value="{{ item }}" {% if item == selected_topic %}selected{% endif %}>{{ item }}</option>
                        {% endfor %}
                    </select>
                    <label for="difficulty">Difficulty</label>
                    <select id="difficulty" name="difficulty" required>
                        {% for item in difficulties %}
                        <option value="{{ item }}" {% if item == selected_difficulty %}selected{% endif %}>{{ item }}</option>
                        {% endfor %}
                    </select>
                    <label for="question_count">Number of Questions</label>
                    <select id="question_count" name="question_count" required>
                        {% for item in counts %}
                        <option value="{{ item }}" {% if item == selected_count %}selected{% endif %}>{{ item }} Questions</option>
                        {% endfor %}
                    </select>
                    <button type="submit">Generate New Questions</button>
                </form>
                <p>New unique questions are saved in your existing question bank for future practice.</p>
                <a class="btn btn-secondary" href="/dashboard">Back to Dashboard</a>
            </div>
        </div>
        """, title=page_title, topics=topics,
        difficulties=QUIZ_DIFFICULTIES, counts=QUIZ_COUNTS,
        selected_topic=selected_topic,
        selected_difficulty=selected_difficulty,
        selected_count=selected_count, error=error)

    finally:
        cursor.close()
        connection.close()


@app.route("/aptitude", methods=["GET", "POST"])
def aptitude():
    return run_quiz("aptitude")


@app.route("/reasoning", methods=["GET", "POST"])
def reasoning():
    return run_quiz("reasoning")


@app.route("/computer-fundamentals", methods=["GET", "POST"])
def computer_fundamentals():
    return run_quiz("computer")


# ==================================================
# PROGRAMMING PRACTICE
# ==================================================

@app.route("/programming")
def programming():
    if not logged_in():
        return redirect(url_for("login"))

    return page("""
    <div class="card">
        <h1>Programming Practice</h1>
        <p>Write and execute Python programs in your browser.</p>

        <textarea id="code" rows="12">print("Hello, PlacePrep AI!")</textarea>

        <button onclick="runCode()">Run Code</button>

        <h3>Output</h3>
        <pre id="output">Your output will appear here.</pre>
    </div>

    <script src="https://cdn.jsdelivr.net/pyodide/v0.27.2/full/pyodide.js"></script>

    <script>
    let pyodideInstance = null;

    async function runCode() {
        const output = document.getElementById("output");
        const code = document.getElementById("code").value;

        output.textContent = "Running...";

        try {
            if (!pyodideInstance) {
                pyodideInstance = await loadPyodide();
            }

            pyodideInstance.runPython(`
import sys
from io import StringIO
captured_output = StringIO()
sys.stdout = captured_output
sys.stderr = captured_output
            `);

            await pyodideInstance.runPythonAsync(code);

            const result = pyodideInstance.runPython(
                "captured_output.getvalue()"
            );

            output.textContent = result || "Program executed successfully.";

        } catch (error) {
            output.textContent = error.toString();
        }
    }
    </script>

    <a class="btn" href="/dashboard">Back to Dashboard</a>
    """, "Programming Practice")


# ==================================================
# AI MOCK INTERVIEW - DETAILED EVALUATION AND HISTORY
# ==================================================

@app.route("/mock-interview", methods=["GET", "POST"])
def mock_interview():
    if not logged_in():
        return redirect(url_for("login"))
    if session.get("role") != "STUDENT":
        return redirect(url_for("dashboard"))

    question = session.get("interview_question", "")
    feedback = session.get("interview_feedback", "")
    score = session.get("interview_score")
    options = session.get("interview_options", {})
    error = ""

    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "generate":
            interview_type = request.form.get("interview_type", "Technical")
            level = request.form.get("level", "Beginner")
            question_mode = request.form.get("question_mode", "Descriptive")
            if interview_type not in ("Technical", "HR", "Communication"):
                interview_type = "Technical"
            if level not in ("Beginner", "Intermediate", "Advanced"):
                level = "Beginner"
            if question_mode not in ("MCQ", "Descriptive"):
                question_mode = "Descriptive"

            try:
                if question_mode == "MCQ":
                    prompt = (
                        f"Create one original {level} {interview_type} placement interview MCQ. "
                        'Return only JSON with keys question, options (A,B,C,D), '
                        'correct_option and explanation. Exactly four plausible options and one correct answer.'
                    )
                    raw = ask_ai(prompt, json_mode=True)
                    parsed_raw = json.loads(raw)
                    if isinstance(parsed_raw, dict) and "question" in parsed_raw:
                        parsed_raw = {"questions": [parsed_raw]}
                    item = parse_ai_question_response(json.dumps(parsed_raw))[0]
                    question = item["question_text"]
                    options = {"A": item["option_a"], "B": item["option_b"],
                               "C": item["option_c"], "D": item["option_d"]}
                    session["interview_correct_option"] = item["correct_option"]
                    session["interview_explanation"] = item["explanation"]
                else:
                    prompt = (
                        f"Generate one realistic {level} level {interview_type} placement interview question "
                        "for a BCA student. Return only the question, without an answer or introduction."
                    )
                    question = ask_ai(prompt).strip()
                    options = {}
                    session.pop("interview_correct_option", None)
                    session.pop("interview_explanation", None)

                if not question:
                    raise ValueError("The AI returned an empty question.")
                session["interview_question"] = question
                session["interview_options"] = options
                session["interview_mode"] = question_mode
                session["interview_type"] = interview_type
                session["interview_level"] = level
                session.pop("interview_feedback", None)
                session.pop("interview_score", None)
                feedback, score = "", None
            except Exception:
                app.logger.exception("Interview question generation error")
                error = "Unable to generate the interview question. Please check Gemini and try again."

        elif action == "evaluate":
            question = request.form.get("question", "").strip()
            answer = request.form.get("answer", "").strip()
            mode = session.get("interview_mode", "Descriptive")
            interview_type = session.get("interview_type", "Technical")
            level = session.get("interview_level", "Beginner")
            if not question or not answer:
                error = "Please provide an answer before submitting."
            else:
                try:
                    if mode == "MCQ":
                        correct = session.get("interview_correct_option", "")
                        selected = answer.upper()
                        is_correct = selected == correct
                        score = 10 if is_correct else 0
                        explanation = session.get("interview_explanation", "")
                        feedback = (
                            f"SCORE: {score}/10\n"
                            f"RESULT: {'Correct' if is_correct else 'Incorrect'}\n"
                            f"YOUR ANSWER: {selected}\n"
                            f"CORRECT ANSWER: {correct}\n\n"
                            f"EXPLANATION: {explanation}\n\n"
                            f"STRENGTH: {'You selected the correct answer.' if is_correct else 'You attempted the question.'}\n"
                            f"IMPROVEMENT: {'Keep practising to retain this concept.' if is_correct else 'Review the explanation and practise this topic again.'}"
                        )
                    else:
                        prompt = f"""You are an experienced campus placement interviewer and supportive evaluator.
Evaluate the candidate answer using the question and difficulty. Be fair, specific and concise.
Question: {question}
Candidate answer: {answer}
Interview category: {interview_type}
Difficulty: {level}
Return these exact headings, each on its own line:
SCORE: [integer from 0 to 10]/10
TECHNICAL KNOWLEDGE: [score]/10 - [brief reason]
ANSWER QUALITY: [score]/10 - [brief reason]
COMMUNICATION: [score]/10 - [brief reason]
STRENGTHS: [two specific strengths or state what was done well]
WEAKNESSES: [two specific gaps or state none]
IMPROVEMENTS: [actionable suggestions]
IMPROVED SAMPLE ANSWER: [a clear model answer]
Do not give an inflated score. Evaluate relevance, correctness, clarity and completeness."""
                        feedback = ask_ai(prompt)
                        score = None
                        for line in feedback.splitlines():
                            if line.strip().upper().startswith("SCORE:"):
                                score = line.split(":", 1)[1].strip()
                                break
                        try:
                            numeric_score = float(str(score).split("/", 1)[0].strip())
                            numeric_score = max(0, min(10, numeric_score))
                            score = f"{numeric_score:g}/10"
                            save_performance("AI Mock Interview", numeric_score, 10)
                        except (TypeError, ValueError):
                            app.logger.warning("Interview score could not be saved: %s", score)

                    if mode == "MCQ":
                        save_performance("AI Mock Interview", score, 10)
                    session["interview_feedback"] = feedback
                    session["interview_score"] = score
                except Exception:
                    app.logger.exception("Mock interview evaluation error")
                    error = "Unable to evaluate your answer. Please try again."

    question = question or session.get("interview_question", "")
    feedback = feedback or session.get("interview_feedback", "")
    score = score if score is not None else session.get("interview_score")
    options = options or session.get("interview_options", {})
    mode = session.get("interview_mode", "Descriptive")
    safe_error = html.escape(str(error))

    return page("""
    <div class="card">
        <h1>AI Mock Interview</h1>
        <p class="error">""" + safe_error + """</p>
        <p>Practise placement interviews and receive structured feedback on your answers.</p>
        <h2>Generate Interview Question</h2>
        <form method="POST">
            <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">
            <input type="hidden" name="action" value="generate">
            <label>Interview Type</label>
            <select name="interview_type"><option>Technical</option><option>HR</option><option>Communication</option></select>
            <label>Difficulty</label>
            <select name="level"><option>Beginner</option><option>Intermediate</option><option>Advanced</option></select>
            <label>Question Format</label>
            <select name="question_mode"><option value="Descriptive">Descriptive Answer</option><option value="MCQ">Multiple Choice (MCQ)</option></select>
            <button type="submit">Generate Question</button>
        </form>
        {% if question %}
        <hr>
        <h2>Interview Question ({{ mode }})</h2>
        <p>{{ question }}</p>
        <form method="POST">
            <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">
            <input type="hidden" name="action" value="evaluate">
            <input type="hidden" name="question" value="{{ question }}">
            {% if mode == 'MCQ' %}
                {% for key, value in options.items() %}
                <label><input type="radio" name="answer" value="{{ key }}" required> {{ key }}. {{ value }}</label><br>
                {% endfor %}
            {% else %}
                <label>Your Answer</label>
                <textarea name="answer" rows="7" required placeholder="Write your answer clearly..."></textarea>
            {% endif %}
            <button type="submit">{{ 'Check Answer' if mode == 'MCQ' else 'Evaluate My Answer' }}</button>
        </form>
        {% endif %}
        {% if feedback %}
        <hr>
        <h2>Interview Evaluation</h2>
        {% if score is not none %}<p><strong>Overall score:</strong> {{ score }}</p>{% endif %}
        <pre style="white-space:pre-wrap;line-height:1.6">{{ feedback }}</pre>
        {% endif %}
        <a class="btn" href="/dashboard">Back to Dashboard</a>
        <a class="btn" href="/my-performance">My Performance</a>
    </div>
    """, "AI Mock Interview", question=question, feedback=feedback,
        score=score, options=options, mode=mode, error=error)


# ==================================================
# AI RESUME ANALYZER
# ==================================================

@app.route("/resume-analyzer", methods=["GET", "POST"])
def resume_analyzer():
    if not logged_in():
        return redirect(url_for("login"))

    result = ""
    error = ""
    target_role = ""
    job_description = ""

    if request.method == "POST":
        uploaded_file = request.files.get("resume")
        target_role = request.form.get("target_role", "").strip()[:120]
        job_description = request.form.get("job_description", "").strip()[:5000]

        if not uploaded_file or not uploaded_file.filename:
            error = "Please select a resume file."
        elif not target_role:
            error = "Please enter the job role you are targeting."
        else:
            try:
                file_bytes = uploaded_file.read()
                if not file_bytes:
                    raise ValueError("The uploaded file is empty.")

                filename = uploaded_file.filename.lower()
                if filename.endswith(".pdf"):
                    pdf = PdfReader(io.BytesIO(file_bytes))
                    if pdf.is_encrypted:
                        raise ValueError("This PDF is password-protected. Please upload an unlocked PDF.")
                    resume_text = "\n".join(
                        page.extract_text() or "" for page in pdf.pages
                    )
                elif filename.endswith(".docx"):
                    document = Document(io.BytesIO(file_bytes))
                    resume_text = "\n".join(
                        paragraph.text for paragraph in document.paragraphs
                    )
                    # Include table content, which often contains skills or education.
                    for table in document.tables:
                        for row in table.rows:
                            resume_text += "\n" + " | ".join(cell.text for cell in row.cells)
                else:
                    raise ValueError("Only PDF and DOCX files are supported.")

                if not resume_text.strip():
                    raise ValueError("Could not extract text from the uploaded resume. If it is a scanned PDF, use a text-based PDF or DOCX file.")

                prompt = f"""You are an experienced campus placement resume reviewer and ATS (Applicant Tracking System) evaluator.
Review the resume for the target role below. Be specific, fair, practical, and do not invent qualifications or experience.

TARGET JOB ROLE: {target_role}

OPTIONAL JOB DESCRIPTION:
{job_description if job_description else 'Not provided. Use common entry-level expectations for the target role.'}

RESUME TEXT:
{resume_text[:14000]}

Return a clearly structured report with these exact sections:
1. OVERALL ATS READINESS SCORE (0-100)
   Give one score and briefly justify it. State that this is an estimate, not a score from a real employer ATS.
2. ROLE MATCH SCORE (0-100)
   Explain how closely the resume matches the target role.
3. SKILLS FOUND
   List technical and soft skills actually present in the resume.
4. MISSING OR WEAK ROLE-RELEVANT SKILLS
   List skills or evidence that appear absent or insufficient. Do not claim the student has a skill unless the resume supports it.
5. IMPORTANT KEYWORDS TO CONSIDER
   Suggest relevant keywords that are genuinely appropriate for the target role and missing from the resume. Tell the student to add them only when truthful.
6. RESUME STRENGTHS
   Give specific strengths based on the resume.
7. RESUME WEAKNESSES
   Identify unclear, weak, incomplete, or unsupported sections.
8. PROJECT AND EXPERIENCE IMPROVEMENTS
   Suggest concrete ways to describe existing projects and experience more effectively. Never fabricate projects, metrics, internships, or achievements.
9. SECTION-BY-SECTION IMPROVEMENTS
   Give practical suggestions for summary, skills, education, projects, experience, and formatting where applicable.
10. SAMPLE IMPROVED PROFESSIONAL SUMMARY
    Draft a short summary using only facts supported by the resume. Use placeholders for missing facts rather than inventing them.
11. ACTION PLAN
    Give the five most important next steps in priority order.

Use concise headings and bullet points. Be encouraging but honest.
"""
                result = ask_ai(prompt)

            except Exception as exc:
                app.logger.exception("Resume analysis error")
                error = str(exc)

    safe_error = html.escape(str(error))
    safe_result = html.escape(str(result))
    safe_target_role = html.escape(target_role)
    safe_job_description = html.escape(job_description)

    return page("""
    <div class="card">
        <h1>AI Resume Analyzer</h1>
        <p>Get an AI-powered resume review tailored to your target placement role.</p>

        <form method="POST" enctype="multipart/form-data">
            <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">

            <label>Target Job Role</label>
            <input type="text" name="target_role" required maxlength="120"
                   placeholder="Example: Python Developer, Web Developer, SOC Analyst"
                   value="{{ target_role }}">

            <label>Optional Job Description</label>
            <textarea name="job_description" rows="5" maxlength="5000"
                      placeholder="Paste the job description here for a more accurate role match...">{{ job_description }}</textarea>

            <label>Select Resume (PDF or DOCX, maximum 5 MB)</label>
            <input type="file" name="resume" accept=".pdf,.docx" required>

            <button type="submit">Analyze My Resume</button>
        </form>

        <p class="error">{{ error_message }}</p>

        {% if analysis_result %}
        <hr>
        <h2>Resume Analysis Report</h2>
        <pre style="white-space:pre-wrap;line-height:1.6;overflow-wrap:anywhere">{{ analysis_result }}</pre>
        {% endif %}

        <a class="btn" href="/dashboard">Back to Dashboard</a>
        <a class="btn" href="/my-performance">My Performance</a>
    </div>
    """, "AI Resume Analyzer",
        analysis_result=safe_result,
        target_role=safe_target_role,
        job_description=safe_job_description,
        error_message=safe_error)


# ==================================================
# PLACEMENT DRIVES - FUTURE FEATURE
# ==================================================

@app.route("/placement-drives")
def placement_drives():
    if not logged_in():
        return redirect(url_for("login"))

    return page("""
    <div class="card">
        <h2 style="color:#d97706;">Coming Soon!</h2>

        <p>
            We are working on this feature. Placement opportunities
            and online applications will be available in a future update.
        </p>

        <a class="btn" href="/dashboard">Back to Dashboard</a>
    </div>
    """, "Placement Drives")


# ==================================================
# STUDENT PROFILE
# ==================================================

def get_student_profile(cursor):
    cursor.execute("""
        SELECT *
        FROM student_profiles
        WHERE user_id = %s
    """, (session["user_id"],))

    return cursor.fetchone()


@app.route("/student-profile", methods=["GET", "POST"])
def student_profile():
    if not logged_in():
        return redirect(url_for("login"))

    if session.get("role") != "STUDENT":
        return redirect(url_for("dashboard"))

    connection = get_db_connection()

    if not connection:
        return page("""
        <div class="card error">
            <h2>Database connection failed.</h2>
            <a class="btn" href="/dashboard">Back to Dashboard</a>
        </div>
        """)

    cursor = connection.cursor(dictionary=True)

    try:
        profile = get_student_profile(cursor)
        message = ""

        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            phone = request.form.get("phone", "").strip()
            department_id = request.form.get("department_id")
            course_id = request.form.get("course_id")

            register_number = request.form.get(
                "register_number", ""
            ).strip()

            current_semester = request.form.get("current_semester")
            cgpa = request.form.get("cgpa") or None
            backlogs = request.form.get("backlogs") or 0

            if profile:
                cursor.execute("""
                    UPDATE student_profiles
                    SET full_name = %s,
                        phone = %s,
                        department_id = %s,
                        course_id = %s,
                        register_number = %s,
                        current_semester = %s,
                        cgpa = %s,
                        backlogs = %s
                    WHERE user_id = %s
                """, (
                    full_name, phone, department_id, course_id,
                    register_number, current_semester, cgpa,
                    backlogs, session["user_id"]
                ))

            else:
                cursor.execute("""
                    INSERT INTO student_profiles
                    (
                        user_id, full_name, phone,
                        department_id, course_id,
                        register_number, current_semester,
                        cgpa, backlogs
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    session["user_id"], full_name, phone,
                    department_id, course_id, register_number,
                    current_semester, cgpa, backlogs
                ))

            connection.commit()
            profile = get_student_profile(cursor)
            message = "Your profile has been saved successfully."

        cursor.execute("""
            SELECT department_id, department_name
            FROM departments
            ORDER BY department_name
        """)

        departments = cursor.fetchall()

        cursor.execute("""
            SELECT course_id, course_name, department_id
            FROM courses
            ORDER BY course_name
        """)

        courses = cursor.fetchall()

        return render_template_string("""
        """ + STYLE + """
        <div class="container">
            <div class="card">
                <h1>Student Profile</h1>

                <p>
                    Keep your personal and academic information up to date.
                </p>

                <p class="success">{{ message }}</p>

                <form method="POST">\n            <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">

                    <h2>Personal Information</h2>

                    <label>Full Name</label>
                    <input
                        name="full_name"
                        value="{{ profile.full_name if profile else '' }}"
                        required
                    >

                    <label>Phone Number</label>
                    <input
                        name="phone"
                        value="{{ profile.phone if profile else '' }}"
                    >

                    <label>Register Number</label>
                    <input
                        name="register_number"
                        value="{{ profile.register_number if profile else '' }}"
                    >

                    <h2>Academic Information</h2>

                    <label>Department</label>

                    <select name="department_id" required>
                        <option value="">Select Department</option>

                        {% for d in departments %}

                        <option
                            value="{{ d.department_id }}"
                            {% if profile and profile.department_id == d.department_id %}selected{% endif %}
                        >
                            {{ d.department_name }}
                        </option>

                        {% endfor %}
                    </select>

                    <label>Course</label>

                    <select name="course_id" required>
                        <option value="">Select Course</option>

                        {% for c in courses %}

                        <option
                            value="{{ c.course_id }}"
                            {% if profile and profile.course_id == c.course_id %}selected{% endif %}
                        >
                            {{ c.course_name }}
                        </option>

                        {% endfor %}
                    </select>

                    <label>Current Semester</label>

                    <input
                        type="number"
                        name="current_semester"
                        min="1"
                        max="12"
                        value="{{ profile.current_semester if profile else '' }}"
                    >

                    <label>CGPA</label>

                    <input
                        type="number"
                        name="cgpa"
                        min="0"
                        max="10"
                        step="0.01"
                        value="{{ profile.cgpa if profile else '' }}"
                    >

                    <label>Backlogs</label>

                    <input
                        type="number"
                        name="backlogs"
                        min="0"
                        value="{{ profile.backlogs if profile else 0 }}"
                    >

                    <button type="submit">Save Profile</button>

                </form>
            </div>

            <a class="btn" href="/dashboard">Back to Dashboard</a>
        </div>
        """,
            profile=profile,
            departments=departments,
            courses=courses,
            message=message
        )

    except Exception:
        connection.rollback()
        app.logger.exception("Student profile error")

        return page("""
        <div class="card error">
            <h2>Unable to load student profile</h2>
            <p>Check the Flask terminal for the error details.</p>
            <a class="btn" href="/dashboard">Back to Dashboard</a>
        </div>
        """)

    finally:
        cursor.close()
        connection.close()


# ==================================================
# MY PERFORMANCE - UPDATED
# ==================================================

@app.route("/my-performance")
def my_performance():
    if not logged_in():
        return redirect(url_for("login"))

    if session.get("role") != "STUDENT":
        return redirect(url_for("dashboard"))

    connection = get_db_connection()

    if not connection:
        return page("""
        <div class="card error">
            <h2>Unable to load performance</h2>
            <p>Database connection failed. Please try again.</p>
            <a class="btn" href="/dashboard">Back to Dashboard</a>
        </div>
        """, "My Performance")

    cursor = connection.cursor(dictionary=True)

    try:
        ensure_performance_table(cursor)
        connection.commit()

        cursor.execute("""
            SELECT activity_type,
                   COUNT(*) AS attempts,
                   ROUND(AVG((score / NULLIF(max_score, 0)) * 100), 1)
                       AS average_percentage,
                   MAX(created_at) AS last_activity
            FROM student_performance
            WHERE user_id = %s
            GROUP BY activity_type
            ORDER BY activity_type
        """, (session["user_id"],))

        summaries = cursor.fetchall()

        cursor.execute("""
            SELECT activity_type,
                   score,
                   max_score,
                   ROUND((score / NULLIF(max_score, 0)) * 100, 1)
                       AS percentage,
                   created_at
            FROM student_performance
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT 20
        """, (session["user_id"],))

        history = cursor.fetchall()

        cursor.execute("""
            SELECT COUNT(*) AS total_attempts,
                   ROUND(AVG((score / NULLIF(max_score, 0)) * 100), 1)
                       AS overall_average,
                   ROUND(MAX((score / NULLIF(max_score, 0)) * 100), 1)
                       AS best_percentage
            FROM student_performance
            WHERE user_id = %s
        """, (session["user_id"],))

        totals = cursor.fetchone() or {}

        cursor.execute("""
            SELECT DATE(created_at) AS activity_date,
                   COUNT(*) AS attempts,
                   ROUND(AVG((score / NULLIF(max_score, 0)) * 100), 1)
                       AS average_percentage
            FROM student_performance
            WHERE user_id = %s
              AND created_at >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)
            GROUP BY DATE(created_at)
            ORDER BY activity_date
        """, (session["user_id"],))

        weekly_rows = cursor.fetchall()

        weekly_lookup = {
            row["activity_date"].strftime("%Y-%m-%d"): row
            for row in weekly_rows
        }

        from datetime import timedelta

        today = date.today()
        weekly_progress = []

        for day_offset in range(6, -1, -1):
            current_day = today - timedelta(days=day_offset)
            key = current_day.strftime("%Y-%m-%d")
            row = weekly_lookup.get(key)

            weekly_progress.append({
                "label": current_day.strftime("%a"),
                "attempts": row["attempts"] if row else 0,
                "average_percentage": (
                    float(row["average_percentage"] or 0)
                    if row else 0
                )
            })

        return render_template_string("""
        """ + STYLE + """
        <style>
            .stat-card {
                min-height: 125px;
            }

            .stat-card h2 {
                margin: 8px 0 0;
                color: #1d4ed8;
            }

            .progress-track {
                width: 100%;
                height: 13px;
                background: #e2e8f0;
                border-radius: 20px;
                overflow: hidden;
                margin: 9px 0 5px;
            }

            .progress-fill {
                height: 100%;
                background: #2563eb;
                border-radius: 20px;
            }

            .week-grid {
                display: grid;
                grid-template-columns: repeat(7, minmax(35px, 1fr));
                gap: 10px;
                align-items: end;
                margin-top: 20px;
            }

            .week-day {
                text-align: center;
                min-width: 0;
            }

            .week-bar-wrap {
                height: 130px;
                display: flex;
                align-items: end;
                justify-content: center;
                background: #f1f5f9;
                border-radius: 8px;
                overflow: hidden;
            }

            .week-bar {
                width: 65%;
                min-height: 3px;
                background: #2563eb;
                border-radius: 6px 6px 0 0;
            }

            .week-day small {
                display: block;
                margin-top: 7px;
            }

            table th, table td {
                text-align: left;
            }

            @media(max-width:600px) {
                .week-grid {
                    gap: 5px;
                }

                .week-bar-wrap {
                    height: 95px;
                }

                .week-bar {
                    width: 75%;
                }
            }
        </style>

        <div class="container">

            <div class="card">
                <h1>My Performance</h1>

                <p>
                    Review your practice results and track your
                    placement preparation progress.
                </p>

                <div class="grid">

                    <div class="card stat-card">
                        <h3>Total Attempts</h3>
                        <h2>{{ totals.total_attempts or 0 }}</h2>
                    </div>

                    <div class="card stat-card">
                        <h3>Overall Average</h3>
                        <h2>
                            {{ totals.overall_average
                               if totals.overall_average is not none
                               else 0 }}%
                        </h2>
                    </div>

                    <div class="card stat-card">
                        <h3>Best Score</h3>
                        <h2>
                            {{ totals.best_percentage
                               if totals.best_percentage is not none
                               else 0 }}%
                        </h2>
                    </div>

                </div>
            </div>

            <div class="card">
                <h2>Last 7 Days</h2>

                <p>
                    Daily average score from your completed activities.
                </p>

                {% if totals.total_attempts %}

                <div class="week-grid">

                    {% for day in weekly_progress %}

                    <div class="week-day">

                        <div class="week-bar-wrap"
                             title="{{ day.average_percentage }}% average, {{ day.attempts }} attempts">

                            <div class="week-bar"
                                 style="height:{{ day.average_percentage if day.average_percentage > 3 else (3 if day.attempts else 0) }}%;">
                            </div>

                        </div>

                        <small>
                            <strong>{{ day.label }}</strong>
                        </small>

                        <small>{{ day.average_percentage }}%</small>

                    </div>

                    {% endfor %}

                </div>

                {% else %}

                <p>
                    Complete a practice activity to start building
                    your progress chart.
                </p>

                {% endif %}
            </div>

            <div class="card">
                <h2>Performance by Activity</h2>

                {% if summaries %}

                    {% for item in summaries %}

                    <div style="margin:18px 0;">

                        <div style="
                            display:flex;
                            justify-content:space-between;
                            gap:10px;
                            flex-wrap:wrap;
                        ">

                            <strong>{{ item.activity_type }}</strong>

                            <span>
                                {{ item.average_percentage }}% average
                                · {{ item.attempts }} attempts
                            </span>

                        </div>

                        <div class="progress-track">
                            <div class="progress-fill"
                                 style="width:{{ item.average_percentage or 0 }}%;">
                            </div>
                        </div>

                    </div>

                    {% endfor %}

                {% else %}

                    <p>
                        No performance records yet. Complete an Aptitude,
                        Logical Reasoning, or AI Mock Interview activity
                        to see your results here.
                    </p>

                {% endif %}
            </div>

            <div class="card">
                <h2>Recent Activity</h2>

                {% if history %}

                <div style="overflow-x:auto;">

                    <table style="
                        width:100%;
                        border-collapse:collapse;
                    ">

                        <tr style="background:#e2e8f0;">
                            <th style="padding:12px;">Activity</th>
                            <th style="padding:12px;">Score</th>
                            <th style="padding:12px;">Percentage</th>
                            <th style="padding:12px;">Date</th>
                        </tr>

                        {% for item in history %}

                        <tr style="border-bottom:1px solid #e2e8f0;">

                            <td style="padding:12px;">
                                {{ item.activity_type }}
                            </td>

                            <td style="padding:12px;">
                                {{ item.score|round(1) }}
                                /
                                {{ item.max_score|round(1) }}
                            </td>

                            <td style="padding:12px;">
                                {{ item.percentage
                                   if item.percentage is not none
                                   else 0 }}%
                            </td>

                            <td style="
                                padding:12px;
                                white-space:nowrap;
                            ">
                                {{ item.created_at.strftime(
                                    '%d %b %Y, %I:%M %p'
                                ) if item.created_at else '' }}
                            </td>

                        </tr>

                        {% endfor %}

                    </table>

                </div>

                {% else %}

                <p>
                    Your completed activities will appear here.
                </p>

                {% endif %}
            </div>

            <a class="btn" href="/dashboard">
                Back to Dashboard
            </a>

        </div>
        """,
            summaries=summaries,
            history=history,
            totals=totals,
            weekly_progress=weekly_progress
        )

    except Exception:
        app.logger.exception("Unable to load student performance.")

        return page("""
        <div class="card error">
            <h2>Unable to load performance</h2>
            <p>Please check the Flask terminal for the error details.</p>
            <a class="btn" href="/dashboard">Back to Dashboard</a>
        </div>
        """, "My Performance")

    finally:
        cursor.close()
        connection.close()


# ==================================================
# AI CAREER ROADMAP
# ==================================================

def ensure_career_roadmap_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS career_roadmaps (
            roadmap_id BIGINT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL,
            career_interest VARCHAR(100) NOT NULL,
            skill_level VARCHAR(30) NOT NULL,
            known_skills TEXT,
            weekly_time VARCHAR(30) NOT NULL,
            roadmap_text MEDIUMTEXT NOT NULL,
            completed_steps TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_career_roadmaps_user (user_id)
        )
    """)


@app.route("/career-roadmap", methods=["GET", "POST"])
def career_roadmap():
    if not logged_in():
        return redirect(url_for("login"))

    if session.get("role") != "STUDENT":
        return redirect(url_for("dashboard"))

    interests = [
        "Software Developer", "Web Developer", "Python Developer",
        "Data Analyst", "Cybersecurity Analyst", "AI/ML Engineer",
        "Cloud Engineer", "Other"
    ]
    levels = ["Beginner", "Intermediate", "Advanced"]
    times = ["2 hours", "5 hours", "7 hours", "10 hours", "15+ hours"]

    roadmap = ""
    error = ""
    career_interest = ""
    skill_level = "Beginner"
    known_skills = ""
    weekly_time = "5 hours"
    roadmap_id = None
    completed_steps = []

    connection = get_db_connection()
    if not connection:
        error = "Database connection is unavailable. Please try again."
    else:
        cursor = connection.cursor(dictionary=True)
        try:
            ensure_career_roadmap_table(cursor)
            connection.commit()

            if request.method == "POST":
                action = request.form.get("action", "generate").strip()
                if action == "update_progress":
                    try:
                        roadmap_id = int(request.form.get("roadmap_id", "0"))
                    except ValueError:
                        roadmap_id = 0
                    cursor.execute("""
                        SELECT roadmap_id FROM career_roadmaps
                        WHERE roadmap_id = %s AND user_id = %s
                    """, (roadmap_id, session["user_id"]))
                    if cursor.fetchone():
                        completed_steps = request.form.getlist("completed_steps")
                        completed_steps = [x for x in completed_steps if x.isdigit() and 1 <= int(x) <= 12]
                        cursor.execute("""
                            UPDATE career_roadmaps SET completed_steps = %s
                            WHERE roadmap_id = %s AND user_id = %s
                        """, (json.dumps(completed_steps), roadmap_id, session["user_id"]))
                        connection.commit()
                    return redirect(url_for("career_roadmap"))

                career_interest = request.form.get("career_interest", "").strip()
                skill_level = request.form.get("skill_level", "Beginner").strip()
                known_skills = request.form.get("known_skills", "").strip()[:3000]
                weekly_time = request.form.get("weekly_time", "5 hours").strip()

                if career_interest not in interests:
                    error = "Please select a valid career interest."
                elif skill_level not in levels:
                    error = "Please select a valid skill level."
                elif weekly_time not in times:
                    error = "Please select a valid weekly study time."
                else:
                    prompt = f"""
You are a practical career mentor helping a BCA student prepare for placements.
Create a personalized, realistic roadmap in simple English. Do not promise a job.
Career goal: {career_interest}
Current level: {skill_level}
Skills already known: {known_skills or 'Not specified'}
Study time available: {weekly_time} per week

Include all these sections with clear headings:
1. Career Path and What the Role Does
2. Skills to Learn (mark priority: High, Medium, or Low)
3. Skill Gap Analysis (already-known vs missing skills)
4. Learning Roadmap (Stage 1 to Stage 4, in order, with milestones)
5. Practical Projects (beginner, intermediate, portfolio-level)
6. Free Learning Resources (name reputable free sites/docs; do not invent URLs)
7. Weekly Study Plan (fit the stated weekly hours)
8. Interview Preparation Plan
9. First Three Actions to Start This Week

Keep it actionable, avoid unrealistic timelines, and explain unfamiliar terms briefly.
"""
                    try:
                        roadmap = ask_ai(prompt)
                        if not roadmap:
                            error = "The AI returned an empty response. Please try again."
                        else:
                            cursor.execute("""
                                INSERT INTO career_roadmaps
                                    (user_id, career_interest, skill_level,
                                     known_skills, weekly_time, roadmap_text, completed_steps)
                                VALUES (%s, %s, %s, %s, %s, %s, %s)
                            """, (session["user_id"], career_interest, skill_level,
                                  known_skills, weekly_time, roadmap, "[]"))
                            connection.commit()
                            roadmap_id = cursor.lastrowid
                    except Exception:
                        connection.rollback()
                        app.logger.exception("AI Career Roadmap generation or save failed")
                        error = "Unable to generate or save your roadmap. Check Gemini and the Flask terminal."

            if not roadmap:
                cursor.execute("""
                    SELECT roadmap_id, career_interest, skill_level, known_skills,
                           weekly_time, roadmap_text, completed_steps
                    FROM career_roadmaps
                    WHERE user_id = %s ORDER BY roadmap_id DESC LIMIT 1
                """, (session["user_id"],))
                saved = cursor.fetchone()
                if saved:
                    roadmap_id = saved["roadmap_id"]
                    career_interest = saved["career_interest"]
                    skill_level = saved["skill_level"]
                    known_skills = saved["known_skills"] or ""
                    weekly_time = saved["weekly_time"]
                    roadmap = saved["roadmap_text"]
                    try:
                        completed_steps = json.loads(saved["completed_steps"] or "[]")
                    except (TypeError, ValueError):
                        completed_steps = []
        except Exception:
            app.logger.exception("Unable to load Career Roadmap")
            error = error or "Unable to load your saved roadmap. Check the Flask terminal."
        finally:
            cursor.close()
            connection.close()

    roadmap_html = format_ai_markdown(roadmap) if roadmap else ""

    return render_template_string(STYLE + """
    <script>document.addEventListener('DOMContentLoaded', function(){ document.body.dataset.student = {{ 'true' if session.get('role') == 'STUDENT' else 'false' }}; });</script>
    <div class="container">
        <div class="card">
            <h1>AI Career Roadmap</h1>
            <p>Create a personalized career path, identify skill gaps, plan weekly learning and track your milestones.</p>
            {% if error %}<p class="error">{{ error }}</p>{% endif %}
            <form method="POST">
                <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">
                <label>Career Interest</label>
                <select name="career_interest" required>
                    <option value="">Choose your career goal</option>
                    {% for item in interests %}<option value="{{ item }}" {% if career_interest == item %}selected{% endif %}>{{ item }}</option>{% endfor %}
                </select>
                <label>Current Skill Level</label>
                <select name="skill_level" required>
                    {% for item in levels %}<option value="{{ item }}" {% if skill_level == item %}selected{% endif %}>{{ item }}</option>{% endfor %}
                </select>
                <label>Skills You Already Know (optional)</label>
                <textarea name="known_skills" rows="3" maxlength="3000" placeholder="Example: C basics, HTML, CSS, Python basics">{{ known_skills }}</textarea>
                <label>Study Time Available Per Week</label>
                <select name="weekly_time">{% for item in times %}<option value="{{ item }}" {% if weekly_time == item %}selected{% endif %}>{{ item }}</option>{% endfor %}</select>
                <button type="submit" name="action" value="generate">Generate My Roadmap</button>
            </form>
        </div>

        {% if roadmap %}
        <div class="card">
            <h2>Your Personalized Career Roadmap</h2>
            <p><strong>Target:</strong> {{ career_interest }} | <strong>Level:</strong> {{ skill_level }} | <strong>Study time:</strong> {{ weekly_time }}/week</p>
            <div class="roadmap-content">{{ roadmap_html|safe }}</div>
        </div>
        <div class="card">
            <h2>Track Your Roadmap Progress</h2>
            <p>Mark milestones as you complete them. Your progress is saved to your account.</p>
            <form method="POST">
                <input type="hidden" name="_csrf_token" value="{{ csrf_token() }}">
                <input type="hidden" name="action" value="update_progress">
                <input type="hidden" name="roadmap_id" value="{{ roadmap_id }}">
                {% for step in range(1, 13) %}
                <label style="display:block; margin:10px 0;">
                    <input type="checkbox" name="completed_steps" value="{{ step }}" {% if step|string in completed_steps %}checked{% endif %}>
                    Milestone {{ step }} completed
                </label>
                {% endfor %}
                <p><strong>{{ completed_steps|length }} of 12 milestones completed</strong></p>
                <button type="submit">Save Progress</button>
            </form>
        </div>
        {% endif %}
        <a class="btn" href="/dashboard">Back to Dashboard</a>
    </div>
    """,
        error=error, roadmap=roadmap, roadmap_html=roadmap_html, career_interest=career_interest,
        skill_level=skill_level, known_skills=known_skills,
        weekly_time=weekly_time, interests=interests, levels=levels,
        times=times, roadmap_id=roadmap_id, completed_steps=completed_steps
    )


# ==================================================
# RUN APPLICATION
# ==================================================

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )