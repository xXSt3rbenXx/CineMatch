from pathlib import Path
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.database import get_user_by_id
from app.stats import duration, votes

BASE_DIR = Path(__file__).resolve().parent

templates = Jinja2Templates(directory=BASE_DIR / "templates")


# Restituisce l'utente della sessione, oppure None se non è loggato o non esiste più
def get_current_user(request: Request):
    # Nella pagina dell'errore 500 la sessione non c'è: l'header si mostra come da non loggati
    if "session" not in request.scope:
        return None
    user_id = request.session.get("user_id")
    if user_id is None:
        return None
    user = get_user_by_id(user_id)
    if user is None:
        request.session.clear()  # l'utente non esiste più: togliamo l'id dalla sessione
    return user


# Vero se la richiesta arriva dal JavaScript (cuore, ✓...), che vuole JSON invece di una pagina o di un redirect
def wants_json(request: Request) -> bool:
    return request.headers.get("X-Requested-With") == "fetch"


# Indirizzo della pagina corrente con i suoi parametri (es. /watchlist?genre=Drama): è il next_url
# per tornare qui dopo il login
def current_url(request: Request) -> str:
    query = request.url.query
    return request.url.path + ("?" + query if query else "")


# Risposta per chi non ha fatto login: 401 al JavaScript, altrimenti la pagina di login,
# che dopo l'accesso riporta a next_url (con "/" basta /login, che torna già alla home)
def login_required(request: Request, next_url: str = "/"):
    if wants_json(request):
        return JSONResponse({"error": "login required"}, status_code=401)
    if next_url == "/":
        return RedirectResponse("/login", status_code=303)
    # quote come il filtro urlencode dei template: "/" resta, "?", "=" e "&" no
    return RedirectResponse("/login?next_url=" + quote(next_url, safe="/"), status_code=303)


# Indirizzo di un file statico con la data di modifica: static_url("css/base.css") ->
# "/static/css/base.css?v=1733500000". Quando il file cambia cambia l'indirizzo, e il browser
# scarica la versione nuova invece di usare quella in cache (niente più Ctrl+Shift+R)
def static_url(path: str) -> str:
    file = BASE_DIR / "static" / path
    if not file.is_file():
        return "/static/" + path  # file mancante: indirizzo normale, il browser darà 404
    return f"/static/{path}?v={int(file.stat().st_mtime)}"


# Rende le funzioni usabili dentro i template
templates.env.globals["get_current_user"] = get_current_user
templates.env.globals["current_url"] = current_url
templates.env.globals["static_url"] = static_url


# Filtro per scrivere le durate nei template: {{ 290|duration }} -> "4 h 50 min"
templates.env.filters["duration"] = duration
templates.env.filters["votes"] = votes  # {{ 1|votes }} -> "1 vote"