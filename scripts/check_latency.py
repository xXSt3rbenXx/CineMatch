# Misura dei tempi di risposta dei consigli (obiettivo del documento di progetto: risposta dell'AI Service
# entro 300 ms, esclusa la fase di recupero delle locandine). Tre livelli, per vedere da dove viene il tempo:
#
#   A  calcolo     solo strategy.recommend(), in Python, sul catalogo vero e con il modello vero per i toni
#                  (niente HTTP, niente validazione della richiesta);
#   B  AI          POST /recommend all'AI Service acceso (la definizione dell'obiettivo dei 300 ms);
#   C  Core        la pagina completa dal Core: GET /similar?movie=...&find=true e GET /feeling-lucky?...
#                  (chiamata all'AI, dati del catalogo, template). Le locandine non ci sono: le chiede
#                  dopo il browser, da /api/poster/{id}.
#
# Le richieste sono le stesse per i tre livelli e uguali a quelle che manda il Core (limit 100, nessun
# film escluso, come per un utente non connesso): "similar" su film scelti a caso con un seme fisso,
# "quiz" a rotazione sui 12 toni, metà con il solo tono e metà con generi, decenni e durata (quindi anche
# casi con i filtri allentati). Prima delle misure qualche richiesta di riscaldamento, scartata.
# Per B e C il client tiene aperta la connessione tra una richiesta e l'altra, come un browser, e la apre
# prima delle misure. Gli indirizzi sono 127.0.0.1 e non localhost: su Windows localhost prova prima
# l'IPv6, e la porta dell'AI è aperta solo in IPv4 (docker-compose.yml), quindi ogni connessione nuova
# aspetterebbe circa 2 s prima di ripiegare.
#
# B e C servono i servizi accesi (per esempio con docker compose up -d); un livello che non risponde
# viene saltato. Non modifica niente.
#
# Uso, dalla cartella principale e con il Python dell'AI:
#     ai-service\.venv\Scripts\python scripts\check_latency.py --out latenze.txt
#     ai-service\.venv\Scripts\python scripts\check_latency.py --levels B,C --concurrency 10
from __future__ import annotations

import argparse
import datetime
import http.client
import json
import math
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable
from urllib.parse import urlencode, urlsplit

# Lo script usa il catalogo e le strategie dell'AI Service, gli stessi del servizio
# (Pylance non vede il sys.path qui sotto e segnalerebbe gli import come mancanti: per questo il commento pyright)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "ai-service"))

from app.catalog import Catalog  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.config import default_catalog_dir  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.schemas import RecommendRequest  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.strategies import build_strategies  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.tones import TONE_PHRASES, compute_tone_scores, encode_tones, load_sentence_encoder  # pyright: ignore[reportMissingImports]  # noqa: E402

TARGET_MS = 300          # obiettivo del documento di progetto e del contratto (§1)
AI_LIMIT = 100           # quanti consigli chiede il Core all'AI (AI_LIMIT in core/app/routers/recommend.py)
RUNTIMES = (95, 120, 150)  # durate del form del quiz (RUNTIME_OPTIONS in core/app/quiz.py)
AI_ERROR = "Recommendations are unavailable right now"   # inizio del messaggio del Core se l'AI non risponde
MODES = ("similar", "quiz")


# Le richieste di una prova: un dizionario come il JSON che il Core manda all'AI
def make_requests(catalog: Catalog, count: int, rng: random.Random) -> dict[str, list[dict]]:
    ids = [int(i) for i in catalog.ids]
    similar = [{"mode": "similar", "movie_id": rng.choice(ids), "exclude_ids": [], "limit": AI_LIMIT}
               for _ in range(count)]

    tones = list(TONE_PHRASES)
    decades = list(range(catalog.min_year // 10 * 10, catalog.max_year + 1, 10))
    quiz = []
    for i in range(count):
        answers = {"mode": "quiz", "tone": tones[i % len(tones)], "genres": [], "year_min": None,
                   "year_max": None, "max_runtime": None, "exclude_ids": [], "limit": AI_LIMIT}
        # Una richiesta su due con tutte le risposte, come chi compila il quiz fino in fondo
        if (i // len(tones)) % 2 == 1:
            first, last = sorted(rng.sample(decades, 2))
            answers.update(genres=rng.sample(catalog.genres, rng.choice((1, 2))),
                           year_min=first, year_max=last + 9, max_runtime=rng.choice(RUNTIMES))
        quiz.append(answers)
    return {"similar": similar, "quiz": quiz}


# Indirizzo della pagina del Core che produce la stessa richiesta all'AI
def core_path(payload: dict) -> str:
    if payload["mode"] == "similar":
        return "/similar?" + urlencode({"movie": payload["movie_id"], "find": "true"})
    params: list[tuple[str, object]] = [("tone", payload["tone"])]
    params += [("genres", g) for g in payload["genres"]]
    for key in ("year_min", "year_max", "max_runtime"):
        if payload[key] is not None:
            params.append((key, payload[key]))
    return "/feeling-lucky?" + urlencode(params)


# Client HTTP con la connessione tenuta aperta; se il server l'ha chiusa nel frattempo, la riapre
class Client:
    def __init__(self, base_url: str, timeout: float = 10.0):
        parts = urlsplit(base_url)
        self.host, self.port, self.timeout = parts.hostname, parts.port, timeout
        self.conn = self._connect()

    def _connect(self) -> http.client.HTTPConnection:
        return http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)

    # Restituisce (millisecondi, codice HTTP, corpo). Il tempo va dall'invio all'ultimo byte della risposta
    def call(self, method: str, path: str, body: dict | None = None) -> tuple[float, int, bytes]:
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        for attempt in (1, 2):
            try:
                start = time.perf_counter()
                self.conn.request(method, path, body=data, headers=headers)
                response = self.conn.getresponse()
                content = response.read()
                return (time.perf_counter() - start) * 1000, response.status, content
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                self.conn.close()
                self.conn = self._connect()
                if attempt == 2:
                    raise
        raise AssertionError("non raggiungibile")

    def close(self) -> None:
        self.conn.close()


# Una prova: lancia ogni richiesta e restituisce (tempi in ms, errori). La funzione di chiamata dice
# anche se la risposta è giusta (codice 200 e almeno un consiglio)
Call = Callable[[dict], tuple[float, bool]]


def run(call: Call, warmup: list[dict], measured: list[dict]) -> tuple[list[float], int]:
    for payload in warmup:
        call(payload)
    times, errors = [], 0
    for payload in measured:
        elapsed, ok = call(payload)
        times.append(elapsed)
        errors += not ok
    return times, errors


# Stessa prova con più client in parallelo, ognuno con la sua connessione: misura anche quante richieste
# al secondo regge il servizio
def run_concurrent(make_call: Callable[[], tuple[Call, Callable[[], None]]], measured: list[dict],
                   workers: int) -> tuple[list[float], int, float]:
    times: list[float] = []
    errors = [0]
    lock = threading.Lock()
    chunks = [measured[i::workers] for i in range(workers)]

    def worker(chunk: list[dict]) -> None:
        call, close = make_call()
        try:
            for payload in chunk:
                elapsed, ok = call(payload)
                with lock:
                    times.append(elapsed)
                    errors[0] += not ok
        finally:
            close()

    threads = [threading.Thread(target=worker, args=(chunk,)) for chunk in chunks]
    start = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return times, errors[0], len(measured) / (time.perf_counter() - start)


# Percentile "nearest rank": il valore in posizione ceil(p/100 * n) dei tempi ordinati
def percentile(sorted_times: list[float], p: float) -> float:
    return sorted_times[max(0, math.ceil(p / 100 * len(sorted_times)) - 1)]


def summary(times: list[float]) -> dict[str, float]:
    ordered = sorted(times)
    return {
        "n": len(ordered),
        "media": statistics.fmean(ordered),
        "mediana": statistics.median(ordered),
        "p95": percentile(ordered, 95),
        "p99": percentile(ordered, 99),
        "min": ordered[0],
        "max": ordered[-1],
        "sotto": sum(t < TARGET_MS for t in ordered) / len(ordered) * 100,
    }


def git_commit() -> str:
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                                text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True,
                               text=True, check=True).stdout.strip()
        return commit + (" (con modifiche non committate)" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "sconosciuto"


# Timeout del Core verso l'AI, letti dal codice per confrontarli con i tempi misurati
def core_ai_timeout() -> tuple[float, float] | None:
    source = (ROOT / "core" / "app" / "routers" / "recommend.py").read_text(encoding="utf-8")
    match = re.search(r"AI_TIMEOUT = httpx\.Timeout\(([\d.]+), connect=([\d.]+)\)", source)
    return (float(match.group(1)), float(match.group(2))) if match else None


def main() -> int:
    parser = argparse.ArgumentParser(description="Tempi di risposta dei consigli: calcolo, AI Service e Core.")
    parser.add_argument("--catalog-dir", type=Path, default=None, help="default: CATALOG_DIR o dataset/catalog")
    parser.add_argument("--levels", default="A,B,C", help="livelli da misurare, tra A, B e C (default A,B,C)")
    parser.add_argument("--n", type=int, default=200, help="richieste misurate per modalità (default 200)")
    parser.add_argument("--warmup", type=int, default=20, help="richieste di riscaldamento scartate (default 20)")
    parser.add_argument("--seed", type=int, default=42, help="seme per scegliere film e risposte (default 42)")
    parser.add_argument("--ai-url", default="http://127.0.0.1:8001", help="default http://127.0.0.1:8001")
    parser.add_argument("--core-url", default="http://127.0.0.1:8000", help="default http://127.0.0.1:8000")
    parser.add_argument("--concurrency", type=int, default=1,
                        help="se maggiore di 1, B e C si rifanno anche con questi client in parallelo")
    parser.add_argument("--out", type=Path, default=None, help="scrive tutto in questo file invece che a schermo")
    args = parser.parse_args()
    levels = [level.strip().upper() for level in args.levels.split(",") if level.strip()]
    if not set(levels) <= {"A", "B", "C"} or args.n < 1 or args.warmup < 0 or args.concurrency < 1:
        parser.error("--levels tra A, B e C; --n e --concurrency almeno 1; --warmup non negativo")

    # I titoli hanno lettere non inglesi: senza questo la console di Windows va in errore
    sys.stdout.reconfigure(encoding="utf-8")
    out = args.out.open("w", encoding="utf-8") if args.out else sys.stdout

    def say(text: str = "") -> None:
        print(text, file=out, flush=True)

    def progress(text: str) -> None:
        print(text, file=sys.stderr, flush=True)

    catalog = Catalog.load(args.catalog_dir or default_catalog_dir())
    rng = random.Random(args.seed)
    warmup = make_requests(catalog, args.warmup, rng)
    measured = make_requests(catalog, args.n, rng)

    say(f"Misura dei tempi di risposta, {datetime.datetime.now():%d/%m/%Y %H:%M}, commit {git_commit()}")
    say(f"Catalogo {catalog.version}: {len(catalog)} film. {args.n} richieste misurate per modalità, "
        f"{args.warmup} di riscaldamento, seme {args.seed}, limit {AI_LIMIT}")
    say(f"Script: Python {platform.python_version()} su {platform.platform()}, {os.cpu_count()} CPU logiche")
    say(f"Obiettivo: {TARGET_MS} ms (livello B)")

    results: list[tuple[str, str, dict[str, float], int, float | None]] = []

    # Livello A: il calcolo da solo, con le strategie costruite come nel servizio
    if "A" in levels:
        progress("Livello A: caricamento del modello e calcolo dei toni...")
        started = time.perf_counter()
        tone_scores = compute_tone_scores(catalog, encode_tones(load_sentence_encoder(catalog.model)))
        strategies = build_strategies(catalog, tone_scores)
        say(f"\nLivello A: strategie pronte in {time.perf_counter() - started:.1f} s (modello e toni)")

        def call_a(payload: dict) -> tuple[float, bool]:
            request = RecommendRequest(**payload)
            start = time.perf_counter()
            result = strategies[request.mode].recommend(request)
            return (time.perf_counter() - start) * 1000, bool(result.results)

        for mode in MODES:
            progress(f"Livello A, {mode}...")
            times, errors = run(call_a, warmup[mode], measured[mode])
            results.append(("A calcolo", mode, summary(times), errors, None))

    # Livelli B e C: prima /health, per sapere se il servizio è acceso e con quale catalogo
    def reachable(name: str, url: str) -> bool:
        try:
            client = Client(url, timeout=5)
            _, status, body = client.call("GET", "/health")
            client.close()
        except OSError as exc:
            say(f"\n{name} non raggiungibile su {url} ({exc.__class__.__name__}): livello saltato")
            return False
        info = body.decode(errors="replace")
        say(f"\n{name} su {url}: /health {status} {info}")
        if '"catalog_version"' in info and catalog.version not in info:
            say(f"ATTENZIONE: l'AI usa un catalogo diverso da {catalog.version}")
        return status == 200

    # Ogni client apre la connessione con un /health non misurato, così le misure non contano la connessione
    def ai_call_factory() -> tuple[Call, Callable[[], None]]:
        client = Client(args.ai_url)
        client.call("GET", "/health")

        def call(payload: dict) -> tuple[float, bool]:
            elapsed, status, body = client.call("POST", "/recommend", payload)
            return elapsed, status == 200 and bool(json.loads(body).get("results"))
        return call, client.close

    def core_call_factory() -> tuple[Call, Callable[[], None]]:
        client = Client(args.core_url)
        client.call("GET", "/health")

        def call(payload: dict) -> tuple[float, bool]:
            elapsed, status, body = client.call("GET", core_path(payload))
            return elapsed, status == 200 and AI_ERROR.encode() not in body
        return call, client.close

    http_levels = [("B", "B AI", "AI Service", args.ai_url, ai_call_factory),
                   ("C", "C Core", "Core", args.core_url, core_call_factory)]
    for level, label, name, url, factory in http_levels:
        if level not in levels or not reachable(name, url):
            continue
        for mode in MODES:
            progress(f"Livello {level}, {mode}...")
            call, close = factory()
            try:
                times, errors = run(call, warmup[mode], measured[mode])
            finally:
                close()
            results.append((label, mode, summary(times), errors, None))
            if args.concurrency > 1:
                progress(f"Livello {level}, {mode}, {args.concurrency} client in parallelo...")
                times, errors, rate = run_concurrent(factory, measured[mode], args.concurrency)
                results.append((f"{label} ×{args.concurrency}", mode, summary(times), errors, rate))

    if not results:
        say("\nNessuna misura fatta.")
        return 1

    say("\n=== Tempi in millisecondi (nearest rank per i percentili)")
    say(f"  {'livello':12} {'modalità':8} {'n':>4} {'media':>8} {'mediana':>8} {'P95':>8} {'P99':>8}"
        f" {'min':>7} {'max':>8} {'<300 ms':>8} {'errori':>6} {'rich./s':>8}")
    for label, mode, s, errors, rate in results:
        say(f"  {label:12} {mode:8} {s['n']:4d} {s['media']:8.2f} {s['mediana']:8.2f} {s['p95']:8.2f}"
            f" {s['p99']:8.2f} {s['min']:7.2f} {s['max']:8.2f} {s['sotto']:7.1f}% {errors:6d}"
            f" {'' if rate is None else f'{rate:8.1f}':>8}")

    # Margine sui timeout del Core: quante volte il P99 dell'AI sta dentro il timeout di lettura
    timeout = core_ai_timeout()
    ai_p99 = [s["p99"] for label, _, s, _, rate in results if label == "B AI"]
    if timeout and ai_p99:
        read, connect = timeout
        worst = max(ai_p99)
        say(f"\nTimeout del Core verso l'AI: connessione {connect:g} s, lettura {read:g} s. "
            f"P99 peggiore dell'AI: {worst:.2f} ms, cioè {read * 1000 / worst:.0f} volte sotto il timeout di lettura")

    say("\nA = solo il calcolo della strategia; B = POST /recommend all'AI; C = pagina del Core senza locandine.")
    say("errori = risposte non 200, senza consigli o con il messaggio \"AI non disponibile\" del Core.")
    if args.out:
        out.close()
        progress(f"Scritto in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
