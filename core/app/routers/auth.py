import re

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.database import create_user, get_user_by_username
from app.security import hash_password, safe_next, verify_password
from app.templating import templates

router = APIRouter()


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, next_url: str = "/"):
    # next_url: la pagina dove tornare dopo la registrazione, come per il login
    return templates.TemplateResponse(
        request, "register.html", {"title": "Register", "error": None, "next_url": safe_next(next_url)}
    )

@router.post("/register", response_class=HTMLResponse)
def register(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next_url: str = Form("/"),
):
    username = username.strip()

    # Controlli lato server (quelli del browser si possono aggirare)
    error = None
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,14}", username):
        error = "Invalid username: use 3 to 14 characters (letters, numbers, _ . -)."
    elif len(password) < 8:
        error = "Password must be at least 8 characters."
    elif len(password.encode("utf-8")) > 72:
        # bcrypt non accetta password più lunghe di 72 byte
        error = "Password is too long."

    if error is None:
        user_id = create_user(username, hash_password(password))
        if user_id is None:
            error = "Username already taken."

    if error:
        return templates.TemplateResponse(
            request,
            "register.html",
            {"title": "Register", "error": error, "next_url": safe_next(next_url)},
            status_code=400,
        )

    # Dopo la registrazione l'utente è già loggato
    request.session["user_id"] = user_id
    return RedirectResponse(safe_next(next_url), status_code=303)


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next_url: str = "/"):
    # next_url: la pagina dove tornare dopo il login (es. /login?next_url=/watchlist)
    return templates.TemplateResponse(
        request,
        "login.html",
        {"title": "Log in", "error": None, "next_url": safe_next(next_url)},
    )


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next_url: str = Form("/"),
):
    username = username.strip()
    user = get_user_by_username(username)

    # bcrypt non accetta password oltre i 72 byte: non possono corrispondere a nessun hash
    valid = (
        user is not None
        and len(password.encode("utf-8")) <= 72
        and verify_password(password, user["password_hash"])
    )

    if not valid:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"title": "Log in", "error": "Invalid username or password.", "next_url": safe_next(next_url)},
            status_code=401,
        )

    # Svuotiamo la sessione prima di salvare l'utente: nessun dato di una sessione precedente sopravvive al login
    request.session.clear()
    request.session["user_id"] = user["id"]
    return RedirectResponse(safe_next(next_url), status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)
