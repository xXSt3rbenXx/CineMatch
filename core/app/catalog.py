import json
import re
import unicodedata
import pandas as pd

from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

from app.stats import MIN_VOTES
from app.theme_words import THEME_ALIASES


# Il file generato da scripts/build_catalog.py (si trova nella cartella principale del progetto)
CATALOG_PATH = Path(__file__).resolve().parents[2] / "dataset" / "catalog" / "catalog.csv"

# Nella stessa cartella: meta.json con la versione del catalogo, da confrontare con quella dell'AI
META_PATH = CATALOG_PATH.parent / "meta.json"

# Il catalogo resta in memoria: viene caricato una volta sola, all'avvio
_catalog = None
_search = None  # i titoli in versione "pulita", per la ricerca (vedi normalize)
_version = None  # la versione letta da meta.json (vedi catalog_version)

# Correzione degli errori di battitura nella ricerca (vedi similar_titles)
TYPO_MIN_LETTERS = 4     # sotto queste lettere niente correzione: le parole corte somigliano a tutto
TYPO_SIMILARITY = 0.75   # quanto deve somigliare l'inizio del titolo: circa un errore ogni 4 lettere


def load_catalog() -> None:
    global _catalog, _search, _version
    if not CATALOG_PATH.exists():
        raise RuntimeError(
            "catalog.csv mancante: dalla cartella principale lancia "
            "python scripts/build_catalog.py --catalog-only"
        )
    # keep_default_na=False: i campi vuoti (es. regista) restano testo vuoto
    df = pd.read_csv(CATALOG_PATH, keep_default_na=False)
    _catalog = df.set_index("id", drop=False)

    # Titoli puliti, preparati una volta sola all'avvio invece che a ogni ricerca
    words = _catalog["title"].map(normalize)
    _search = pd.DataFrame({
        "words": words,                                    # "the godfather part ii"
        "compact": words.str.replace(" ", ""),             # "thegodfatherpartii"
        "no_article": words.str.replace(r"^(the|a|an) ", "", regex=True).str.replace(" ", ""),
    })
    _version = read_version()


# Versione del catalogo scritta da build_catalog.py in meta.json; None se il file manca o non si legge.
# Si legge all'avvio insieme al CSV, così è la versione del catalogo che il Core ha davvero in memoria
def read_version() -> str | None:
    try:
        return json.loads(META_PATH.read_text(encoding="utf-8")).get("version")
    except (OSError, ValueError):
        return None


def catalog_version() -> str | None:
    return _version
  

# Numeri di tutto il catalogo, per confrontare i gusti dell'utente nella pagina delle statistiche.
# Calcolati dal catalogo caricato, così valgono anche se un giorno il catalogo cambia
def catalog_numbers() -> dict:
    return {
        # Solo i film con un voto affidabile, come per i film dell'utente (vedi stats.ratings)
        "average_rating": float(_catalog.loc[_catalog["vote_count"] >= MIN_VOTES, "vote_average"].mean()),
        "sorted_votes": sorted(_catalog["vote_count"]),  # voti di tutti i film, dal meno votato
        "keyword_counts": keyword_counts(),
    }


# In quanti film del catalogo compare ogni keyword (vedi stats.themes). Vuoto se il catalogo non le ha
def keyword_counts() -> Counter:
    if "keywords" not in _catalog:
        return Counter()
    counts = Counter()
    for value in _catalog["keywords"]:
        # Accorpate come in stats.themes: un film con "gay" e "lgbt" conta una volta sola
        counts.update({THEME_ALIASES.get(k, k) for k in value.split("|") if k})
    return counts


# Generi e decenni di tutto il catalogo, per i menu del quiz. Calcolati dal catalogo, che può cambiare
def catalog_options() -> tuple[list[str], list[int]]:
    genres = sorted({g for value in _catalog["genres"] for g in value.split("|") if g})
    decades = sorted({year // 10 * 10 for year in _catalog["year"]})
    return genres, decades


# Un film a caso del catalogo, escludendo gli id dati (es. quelli già in watchlist); None se non ne resta nessuno
def random_movie(exclude_ids: set[int]) -> dict | None:
    candidates = _catalog[~_catalog["id"].isin(exclude_ids)]
    if candidates.empty:
        return None
    return get_movie(int(candidates["id"].sample().iloc[0]))


# Restituisce i dati di un film come dizionario, oppure None se l'id non è nel catalogo
def get_movie(movie_id: int) -> dict | None:
    if _catalog is None or movie_id not in _catalog.index:
        return None
    movie = _catalog.loc[movie_id].to_dict()
    movie["genres"] = movie["genres"].split("|")  # da "Crime|Comedy" a ["Crime", "Comedy"]
    # Le keywords di TMDB (i temi del film); lista vuota se il film o il catalogo non le hanno
    movie["keywords"] = [k for k in movie.get("keywords", "").split("|") if k]
    return movie


# Versione "pulita" di un testo, per confrontare titoli e ricerche senza badare alla forma:
# minuscole, niente accenti, niente punteggiatura ("Spider-Man" -> "spiderman", "Amélie" -> "amelie")
def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())  # separa le lettere dagli accenti...
    text = "".join(c for c in text if not unicodedata.combining(c))  # ...e toglie gli accenti
    text = re.sub(r"[^\w\s]", "", text)
    return " ".join(text.split())  # spazi doppi ridotti a uno


# Cerca i film per titolo, ordinati per come il testo corrisponde e poi per popolarità:
# 1) il titolo inizia così (anche saltando "The", "A", "An": "godfather" trova "The Godfather")
# 2) una parola del titolo inizia così ("potter" trova "Harry Potter and...")
# 3) le lettere sono in mezzo a una parola ("st" trova "Interstellar"): ultimi, ma non spariscono
def search_movies(query: str, limit: int = 20) -> list[dict]:
    words = normalize(query)
    compact = words.replace(" ", "")  # senza spazi: "spider man" trova anche "Spider-Man"
    if _catalog is None or not compact:
        return []

    starts = _search["no_article"].str.startswith(compact) | _search["compact"].str.startswith(compact)
    word_starts = _search["words"].str.contains(r"\b" + re.escape(words), regex=True)
    inside = _search["compact"].str.contains(compact, regex=False)

    # Livello di ogni film: si parte da 3 e si sale se corrisponde meglio
    rank = pd.Series(3, index=_catalog.index).mask(word_starts, 2).mask(starts, 1)
    found = _catalog.assign(rank=rank)[starts | word_starts | inside]
    found = found.sort_values(["rank", "vote_count"], ascending=[True, False]).head(limit)

    # Nessun risultato: forse c'è un errore di battitura
    if found.empty and len(compact) >= TYPO_MIN_LETTERS:
        return similar_titles(compact, limit)
    return [get_movie(movie_id) for movie_id in found["id"]]


# Ripiego per gli errori di battitura ("imception" trova "Inception"), usato solo quando la ricerca normale
# non trova niente. Il testo scritto si confronta con l'inizio di ogni titolo, della stessa lunghezza
# (con e senza "The", "A", "An"), così funziona anche a parola non finita.
# Prima i titoli più somiglianti, poi i più votati
def similar_titles(compact: str, limit: int) -> list[dict]:
    matcher = SequenceMatcher()
    matcher.set_seq2(compact)
    length = len(compact)
    found = []
    for movie_id, votes, no_article, full in zip(
        _catalog["id"], _catalog["vote_count"], _search["no_article"], _search["compact"]
    ):
        best = 0
        for start in (no_article[:length], full[:length]):
            matcher.set_seq1(start)
            # quick_ratio è una stima veloce che non sbaglia per difetto: se è già sotto la soglia,
            # il calcolo vero (più lento) si salta. Così la ricerca resta sotto i 30 ms
            if matcher.quick_ratio() >= TYPO_SIMILARITY:
                best = max(best, matcher.ratio())
        if best >= TYPO_SIMILARITY:
            found.append((-best, -votes, movie_id))
    found.sort()
    return [get_movie(movie_id) for _, _, movie_id in found[:limit]]
