# Statistiche della watchlist: funzioni pure, testabili senza HTTP, login né database.
# Ricevono i film salvati (dizionari come quelli di get_movie) e restituiscono i numeri per la pagina
import math
import re

from bisect import bisect_left
from collections import Counter

from app.theme_words import (
    DEFAULT_PHRASE, HIDDEN_THEMES, PHRASES, THEME_ACRONYMS, THEME_ALIASES, THEME_PROPER_NOUNS,
)
from app.watchlist_filters import decade_of


TOP_GENRES = 5           # quanti generi mostrare
TOP_DIRECTORS = 5        # quanti registi mostrare al massimo
EVENING_MINUTES = 120    # una "serata" di film, per dire quante ne servono a finire la lista
CLOSE_RATING = 0.3       # entro questa differenza dal catalogo, il voto medio è "nella media"
HIDDEN_GEM_MAX = 50      # una gemma è "nascosta" solo se è meno votata di metà del catalogo
QUICK_MINUTES = 100      # durata massima del "Quick one for tonight"
TOP_THEMES = 5           # quanti temi mostrare come barre
EXTRA_THEMES = 15        # quanti altri temi mostrare come pillole, aprendo "Show more themes"
MIN_THEME_MOVIES = 2     # un tema "si ripete" se compare in almeno 2 film
MIN_VOTES = 50           # sotto questi voti il voto TMDB non è affidabile (es. 10 con 1 voto, 0 senza voti)


# Barre di un grafico: la più lunga è piena (100%), le altre in proporzione
def bars(counts: list[tuple[str, int]]) -> list[dict]:
    if not counts:
        return []
    top = max(count for _, count in counts)
    return [{"label": label, "count": count, "width": round(count / top * 100)} for label, count in counts]


# Durata leggibile: 290 -> "4 h 50 min", 180 -> "3 h", 45 -> "45 min", 0 -> "0 min"
def duration(minutes: int) -> str:
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours} h {minutes} min"
    if hours:
        return f"{hours} h"
    return f"{minutes} min"


# Numero di voti leggibile: 1 -> "1 vote", 13752 -> "13,752 votes"
def votes(count: int) -> str:
    return f"{count:,} {'vote' if count == 1 else 'votes'}"


# Numeri principali: film salvati e visti, ore viste e da vedere, serate per finire la lista
def overview(movies: list[dict], watched_ids: set[int]) -> dict:
    watched = [m for m in movies if m["id"] in watched_ids]
    minutes_watched = sum(m["runtime"] for m in watched)
    minutes_to_watch = sum(m["runtime"] for m in movies) - minutes_watched
    return {
        "saved": len(movies),
        "watched": len(watched),
        "percent": round(len(watched) / len(movies) * 100) if movies else 0,
        "minutes_watched": minutes_watched,
        "minutes_to_watch": minutes_to_watch,
        "evenings": math.ceil(minutes_to_watch / EVENING_MINUTES),
    }


# I generi più presenti; un film conta in ognuno dei suoi generi.
# A parità di film vale l'ordine alfabetico, così il risultato non cambia da una visita all'altra
def top_genres(movies: list[dict], limit: int = TOP_GENRES) -> list[dict]:
    counts = Counter(g for m in movies for g in m["genres"])
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return bars(ordered[:limit])


# Nome di un tema dentro una frase, con sigle e nomi propri sistemati:
# "world war ii" -> "world war II", "middle-earth (tolkien)" -> "middle-earth (Tolkien)"
def theme_name(keyword: str) -> str:
    words = []
    for word in keyword.split():
        bare = word.strip("()")  # "(nsa)" -> "nsa": le parentesi restano dove sono
        words.append(word.replace(bare, bare.upper()) if bare in THEME_ACRONYMS else word)
    name = " ".join(words)
    for proper in THEME_PROPER_NOUNS:
        name = re.sub(rf"\b{re.escape(proper)}\b", proper.title(), name)
    return name


# Nome di un tema come etichetta, con l'iniziale maiuscola: "world war ii" -> "World war II"
def theme_label(keyword: str) -> str:
    name = theme_name(keyword)
    return name[:1].upper() + name[1:]


# I temi che si ripetono di più nella watchlist, dalle keywords di TMDB. Un tema conta una volta
# per film e solo se compare in almeno MIN_THEME_MOVIES film. A parità di film viene prima il tema
# più raro nel catalogo ("time travel" dice di più di "murder"), poi l'ordine alfabetico.
# catalog_counts: in quanti film del catalogo compare ogni keyword (vedi catalog.keyword_counts).
# None se nessun tema si ripete: la sezione non si mostra
def themes(movies: list[dict], catalog_counts: dict[str, int]) -> dict | None:
    # Ogni film con i suoi temi, accorpati (vedi THEME_ALIASES) e senza quelli nascosti
    movie_themes = [{THEME_ALIASES.get(k, k) for k in m.get("keywords", [])} - HIDDEN_THEMES for m in movies]
    counts = Counter(k for found in movie_themes for k in found)
    recurring = [(k, n) for k, n in counts.items() if n >= MIN_THEME_MOVIES]
    if not recurring:
        return None
    recurring.sort(key=lambda item: (-item[1], catalog_counts.get(item[0], 0), item[0]))
    top = recurring[:TOP_THEMES]
    extra = recurring[TOP_THEMES:TOP_THEMES + EXTRA_THEMES]
    first, first_count = top[0]
    return {
        # Le barre mostrano solo quanto pesa un tema rispetto al primo: niente numeri, che sarebbero bassi
        "bars": bars([(theme_label(k), n) for k, n in top]),
        "extra": [theme_label(k) for k, _ in extra],  # i successivi, nello stesso ordine
        "minor": len(recurring) - len(top) - len(extra),  # quelli che restano, solo contati
        "phrase": theme_phrase(first, first_count),
    }


# La frase sotto il titolo, sul tema in cima: quella scritta apposta in theme_words.py, se c'è
def theme_phrase(keyword: str, count: int) -> str:
    return PHRASES.get(keyword, DEFAULT_PHRASE).format(n=count, theme=theme_name(keyword))


# Tutti i decenni presenti, in ordine di tempo, come una linea del tempo
def decades(movies: list[dict]) -> list[dict]:
    counts = Counter(decade_of(m["year"]) for m in movies)
    return bars([(f"{decade}s", counts[decade]) for decade in sorted(counts)])


# I film con un voto affidabile, cioè con almeno MIN_VOTES voti: servono per scegliere il film
# col voto più alto o più basso, così un 10 con 1 voto non diventa il "top" e uno 0 senza voti il "lowest".
# Se nessun film ne ha abbastanza li teniamo tutti, così la scelta non resta vuota
def reliable(movies: list[dict]) -> list[dict]:
    return [m for m in movies if m["vote_count"] >= MIN_VOTES] or movies


# Divide i film in affidabili e con pochi voti (vedi reliable), mantenendo l'ordine.
# Se reliable li tiene tutti, la seconda lista resta vuota
def split_reliable(movies: list[dict]) -> tuple[list[dict], list[dict]]:
    good = reliable(movies)
    good_ids = {m["id"] for m in good}
    return good, [m for m in movies if m["id"] not in good_ids]


# I registi più presenti nella lista: prima chi ha più film, a parità chi ha il film col voto più alto.
# Così la classifica è piena anche quando ogni regista compare una volta sola (il regista mancante non conta)
def top_directors(movies: list[dict]) -> list[dict]:
    films = {}  # regista -> i suoi film
    for m in movies:
        if m["director"]:
            films.setdefault(m["director"], []).append(m)
    # Il film col voto più alto di ogni regista, tra quelli con un voto affidabile
    best = {name: max(reliable(group), key=lambda m: m["vote_average"]) for name, group in films.items()}
    ordered = sorted(films, key=lambda name: (-len(films[name]), -best[name]["vote_average"], name))
    return [{"name": name, "count": len(films[name]), "best": best[name]} for name in ordered[:TOP_DIRECTORS]]


# Popolarità di un film: la percentuale di film del catalogo con meno voti (64 = più votato del 64%).
# catalog_votes sono i voti di tutto il catalogo, in ordine crescente (vedi catalog_numbers)
def popularity(votes: int, catalog_votes: list[int]) -> int:
    return round(bisect_left(catalog_votes, votes) / len(catalog_votes) * 100)


# Nicchia o mainstream: la popolarità media dei film salvati, confrontata con tutto il catalogo
def taste(movies: list[dict], catalog_votes: list[int], catalog_average: float) -> dict | None:
    if not movies:
        return None
    average = round(sum(popularity(m["vote_count"], catalog_votes) for m in movies) / len(movies))
    verdict = next(name for limit, name in TASTE_LEVELS if average >= limit)

    most_known = max(movies, key=lambda m: m["vote_count"])
    least_known = min(movies, key=lambda m: m["vote_count"])

    # La gemma nascosta: il meno votato tra i film con un voto affidabile e almeno nella media del catalogo
    # (un film con 0 voti non è una gemma, è un film di cui non si sa niente). Se è più votata di metà
    # del catalogo non è "nascosta", e non c'è
    good = [m for m in reliable(movies) if m["vote_average"] >= catalog_average]
    gem = min(good, key=lambda m: m["vote_count"]) if good else None
    if gem and popularity(gem["vote_count"], catalog_votes) >= HIDDEN_GEM_MAX:
        gem = None

    # Ogni film compare in una sola mini scheda: se due coincidono, resta la prima
    if gem and gem["id"] == most_known["id"]:
        gem = None
    if least_known["id"] in (most_known["id"], gem and gem["id"]):
        least_known = None

    return {
        "popularity": average,
        "niche": 100 - average,  # posizione del segno sulla scala, da Mainstream (0) a Niche (100)
        "verdict": verdict,
        "most_known": most_known,
        "hidden_gem": gem,  # None se non c'è
        "least_known": least_known,  # None se coincide con una delle altre due
    }


# Gusto: popolarità media (0-100) -> giudizio. Cinque fasce uguali, come i cinque tratti della scala
# da Mainstream a Niche: il segno sulla scala e la frase vanno sempre d'accordo
TASTE_LEVELS = [
    (80, "mainstream"),
    (60, "mostly_mainstream"),
    (40, "mixed"),
    (20, "mostly_niche"),
    (0, "niche"),
]


# Voto medio dei film salvati, confrontato con quello di tutto il catalogo.
# Contano solo i film con un voto affidabile: un film senza voti (0.0) abbasserebbe la media senza motivo
def ratings(movies: list[dict], catalog_average: float) -> dict:
    rated = reliable(movies)
    average = sum(m["vote_average"] for m in rated) / len(rated) if movies else 0
    difference = average - catalog_average

    if difference >= CLOSE_RATING:
        verdict = "higher"
    elif difference <= -CLOSE_RATING:
        verdict = "lower"
    else:
        verdict = "close"
    return {
        "yours": round(average, 1),
        "catalog": round(catalog_average, 1),
        # Larghezza delle barre su una scala da 0 a 10
        "yours_width": round(average * 10),
        "catalog_width": round(catalog_average * 10),
        "verdict": verdict,
        # Il più alto e il più basso tra i film con un voto affidabile
        "top_rated": max(rated, key=lambda m: m["vote_average"]) if movies else None,
        "lowest_rated": min(rated, key=lambda m: m["vote_average"]) if movies else None,
    }


# Primati tra i film salvati; a parità vince il primo trovato (il salvato più di recente)
def records(movies: list[dict]) -> dict | None:
    if not movies:
        return None
    return {
        "longest": max(movies, key=lambda m: m["runtime"]),
        "shortest": min(movies, key=lambda m: m["runtime"]),
        "newest": max(movies, key=lambda m: m["year"]),
        "oldest": min(movies, key=lambda m: m["year"]),
    }


# Consigli dalla propria lista, tra i film non visti:
# - best_rated: quello col voto più alto
# - quick_one: il voto più alto tra quelli di QUICK_MINUTES o meno, escluso best_rated (None se non c'è)
def watch_next(movies: list[dict], watched_ids: set[int]) -> dict | None:
    to_watch = [m for m in movies if m["id"] not in watched_ids]
    if not to_watch:
        return None
    best = max(reliable(to_watch), key=lambda m: m["vote_average"])
    quick = [m for m in to_watch if m["runtime"] <= QUICK_MINUTES and m is not best]
    return {
        "best_rated": best,
        "quick_one": max(reliable(quick), key=lambda m: m["vote_average"]) if quick else None,
    }