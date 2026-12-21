import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app import database

CORE_DIR = Path(__file__).resolve().parent.parent
FETCH = {"X-Requested-With": "fetch"}


# Registra un utente (la registrazione lo lascia già loggato)
def register(client, username="mario", password="password123"):
    return client.post("/register", data={"username": username, "password": password}, follow_redirects=False)


# Il cookie di sessione non parte nelle richieste POST da altri siti (SameSite=lax, la difesa dal CSRF)
# e il JavaScript della pagina non lo può leggere (HttpOnly). In locale niente Secure: si attiva con COOKIE_SECURE
def test_session_cookie_is_samesite_lax_and_httponly(client):
    cookie = register(client).headers["set-cookie"].lower()
    assert "samesite=lax" in cookie
    assert "httponly" in cookie
    assert "; secure" not in cookie


# Nel database c'è solo l'hash bcrypt della password, mai la password in chiaro
def test_password_is_stored_as_bcrypt_hash(client):
    register(client, password="my-secret-password")
    with sqlite3.connect(database.DB_PATH) as conn:
        (stored,) = conn.execute("SELECT password_hash FROM users WHERE username = 'mario'").fetchone()
    assert stored.startswith("$2b$")
    assert "my-secret-password" not in stored


# Le azioni che cambiano i dati accettano solo POST: un link o un'immagine su un altro sito (GET)
# non può aggiungere film o fare logout, e con SameSite=lax le POST da altri siti partono senza cookie
@pytest.mark.parametrize("path", ["/watchlist/add", "/watchlist/remove", "/watchlist/watched", "/logout"])
def test_changes_only_with_post(client, path):
    register(client)
    assert client.get(path).status_code == 405


# Ogni utente vede e modifica solo la sua watchlist: l'utente viene dalla sessione, mai dalla richiesta
def test_users_see_only_their_watchlist(client):
    register(client, username="alice")
    client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH)
    client.post("/logout")

    register(client, username="bob")
    assert 'data-movie-id="11"' not in client.get("/watchlist").text
    # Togliere un film che bob non ha non tocca la watchlist di alice
    client.post("/watchlist/remove", data={"movie_id": 11}, headers=FETCH)
    client.post("/logout")

    client.post("/login", data={"username": "alice", "password": "password123"})
    assert 'data-movie-id="11"' in client.get("/watchlist").text


# Il testo che arriva dall'indirizzo viene mostrato come testo: i template fanno l'escape dell'HTML
def test_user_text_is_escaped_in_pages(client):
    response = client.get("/login", params={"next_url": "/<script>alert(1)</script>"})
    assert "<script>alert(1)</script>" not in response.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in response.text


# Senza SECRET_KEY, o con una chiave sotto i 32 caratteri, il Core non parte. Si prova in un processo
# a parte, con il .env ignorato, perché la configurazione si legge una volta sola all'import
@pytest.mark.parametrize("secret", [None, "too-short"])
def test_startup_requires_a_long_secret_key(secret):
    setup = "os.environ.pop('SECRET_KEY', None)" if secret is None else f"os.environ['SECRET_KEY'] = {secret!r}"
    code = f"import os, dotenv; dotenv.load_dotenv = lambda *a, **k: None; {setup}; import app.config"
    result = subprocess.run([sys.executable, "-c", code], cwd=CORE_DIR, capture_output=True, text=True)
    assert result.returncode != 0
    assert "SECRET_KEY" in result.stderr
