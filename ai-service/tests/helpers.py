import csv
import json
from pathlib import Path

import numpy as np

from app.tones import TONE_PHRASES

VERSION = "test-catalog-1"
MODEL = "fake-model"

# Mini catalogo dei test: 30 film inventati, ognuno pensato per uno o più casi del contratto.
# Gli embedding hanno 4 dimensioni: le prime tre sono i toni "light", "tense" e "scary" del
# codificatore finto (sotto), la quarta è "tutto il resto". Si normalizzano quando si scrive il catalogo.
# Anni del catalogo: dal 1950 al 2020. Durata massima: 180 minuti
#        id   titolo                     anno  durata generi               voti  voto  embedding
FILMS = [
    # Western e horror: pochi film, per provare i filtri sui generi e l'allentamento
    (101, "Dust and Gold",             2010,  85, "Western",            500,  6.8, (0.2, 0.9, 0.1, 0.3)),
    (102, "Silver Spur",               2011,  95, "Western|Drama",      300,  6.2, (0.9, 0.1, 0.0, 0.4)),
    (103, "Last Stand at Red Rock",    2015, 120, "Western|Action",     800,  7.1, (0.5, 0.5, 0.2, 0.6)),
    (104, "Night House",               2011,  88, "Horror",             700,  6.0, (0.0, 0.3, 0.95, 0.1)),
    (105, "The Cellar",                1995,  92, "Horror|Thriller",    400,  5.8, (0.1, 0.5, 0.8, 0.2)),
    # Bordi degli anni: 2000 e 2005 sono dentro l'intervallo 2000-2005, 1999 e 2006 fuori
    (106, "Year Two Thousand",         2000, 100, "Drama",               50,  6.4, (0.3, 0.2, 0.1, 0.9)),
    (107, "Mid Decade",                2005, 100, "Drama",               50,  6.1, (0.35, 0.25, 0.1, 0.85)),
    (108, "Last of the Nineties",      1999, 100, "Drama",               50,  5.9, (0.4, 0.2, 0.15, 0.8)),
    (109, "Early Sequel",              2006, 100, "Drama",               50,  5.5, (0.45, 0.3, 0.1, 0.75)),
    # Bordi della durata: 90 minuti è dentro "fino a 90", 91 fuori; 0 = durata mancante
    (110, "Exactly Ninety",            1980,  90, "Comedy",              60,  6.3, (0.8, 0.1, 0.0, 0.5)),
    (111, "Ninety One",                1980,  91, "Comedy",              60,  6.0, (0.75, 0.15, 0.05, 0.5)),
    (112, "Unknown Length",            1980,   0, "Comedy",              60,  5.7, (0.7, 0.2, 0.0, 0.5)),
    (113, "Short One",                 1980,  50, "Comedy",              60,  6.5, (0.85, 0.05, 0.0, 0.45)),
    (114, "Short Two",                 1980,  55, "Comedy",              60,  5.4, (0.65, 0.1, 0.05, 0.6)),
    # Spareggi: stesso embedding e stesso voto; 117 ha più voti, tra 115 e 116 (stessi voti) vince l'id più basso
    (115, "Twin A",                    1990, 110, "Drama",              200,  7.0, (0.6, 0.6, 0.3, 0.4)),
    (116, "Twin B",                    1990, 110, "Drama",              200,  7.0, (0.6, 0.6, 0.3, 0.4)),
    (117, "Twin Popular",              1990, 110, "Drama",              900,  7.0, (0.6, 0.6, 0.3, 0.4)),
    # Estremi del catalogo: primo anno, ultimo anno, film più lungo
    (118, "Oldest",                    1950, 130, "Drama",               80,  7.5, (0.55, 0.55, 0.3, 0.45)),
    (119, "Newest",                    2020, 125, "Science Fiction",     80,  6.6, (0.1, 0.7, 0.1, 0.7)),
    (120, "Longest",                   1970, 180, "Drama",               80,  7.2, (0.3, 0.4, 0.2, 0.8)),
    # L'opposto di 101: somiglianza negativa, che nella risposta diventa 0
    (121, "Opposite",                  1985, 105, "Comedy",              90,  4.9, (-0.2, -0.9, -0.1, -0.3)),
    # Altri film, per arrivare oltre la soglia di 20
    (122, "Sunny Days",                1962, 100, "Comedy|Romance",     150,  6.7, (0.9, 0.0, 0.0, 0.3)),
    (123, "Rainy Nights",              1968, 105, "Drama|Romance",      120,  6.3, (0.2, 0.3, 0.1, 0.9)),
    (124, "City Lights Again",         1975, 110, "Comedy",             330,  7.4, (0.7, 0.3, 0.0, 0.6)),
    (125, "Harbor",                    1983, 115, "Drama",              210,  6.1, (0.1, 0.6, 0.2, 0.7)),
    (126, "Second Chances",            1991, 120, "Drama|Romance",      260,  6.5, (0.5, 0.2, 0.0, 0.8)),
    (127, "Deep Space",                2002, 125, "Science Fiction",    610,  7.3, (0.1, 0.8, 0.3, 0.5)),
    (128, "The Long Road",             2009, 130, "Drama",              180,  6.9, (0.3, 0.4, 0.1, 0.85)),
    (129, "Laugh Track",               2013, 100, "Comedy",             420,  5.6, (0.95, 0.1, 0.0, 0.2)),
    (130, "Final Hour",                2018, 140, "Thriller",           510,  6.4, (0.1, 0.95, 0.4, 0.1)),
]

FILM_IDS = [film[0] for film in FILMS]
COLUMNS = ("id", "title", "year", "runtime", "genres", "vote_count", "vote_average")


# Scrive catalog.csv, embeddings.npy e meta.json come li scrive scripts/build_catalog.py.
# Un valore None diventa una cella vuota (es. un film senza anno)
def write_catalog(directory: Path, films=FILMS, normalize: bool = True) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    with open(directory / "catalog.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        for film in films:
            writer.writerow(["" if value is None else value for value in film[:7]])
    vectors = np.array([film[7] for film in films], dtype=np.float32).reshape(len(films), 4)
    if normalize:
        vectors = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
    np.save(directory / "embeddings.npy", vectors)
    meta = {"version": VERSION, "model": MODEL, "count": len(films), "dim": 4}
    (directory / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return directory


# Codificatore finto al posto del modello: ogni frase dei toni diventa uno dei 4 assi.
# light, tense e scary hanno un asse a testa; thought_provoking ha due frasi su due assi diversi,
# per provare la media; tutti gli altri toni (e ogni altro testo) stanno sull'asse "altro"
AXES = np.eye(4, dtype=np.float32)
PHRASE_AXES = {("light", 0): 0, ("tense", 0): 1, ("scary", 0): 2, ("thought_provoking", 0): 0, ("thought_provoking", 1): 1}
_PHRASE_KEYS = {phrase: (tone, n) for tone, phrases in TONE_PHRASES.items() for n, phrase in enumerate(phrases)}


def fake_encoder(texts) -> np.ndarray:
    return np.array([AXES[PHRASE_AXES.get(_PHRASE_KEYS.get(text), 3)] for text in texts])


# Ordine atteso secondo il contratto (§4): score decrescente, poi voti decrescenti, poi id crescente
def expected_order(catalog, scores: np.ndarray, movie_ids) -> list[int]:
    def key(movie_id):
        index = catalog.id_to_index[movie_id]
        return (-scores[index], -catalog.vote_counts[index], movie_id)
    return sorted(movie_ids, key=key)


def ids(data: dict) -> list[int]:
    return [item["movie_id"] for item in data["results"]]
