# Prova dell'ordinamento di "similar". Confronta, per ogni film del catalogo, i consigli di due versioni:
#
#   oggi       solo la somiglianza di contenuto (cosine similarity degli embedding), come prima della modifica;
#   finale     quella del servizio (app/strategies/similar.py): i POOL film più simili per contenuto,
#              riordinati con i generi in comune (che pesano di più quando quelli del film scelto sono rari)
#              e con il voto corretto come fa IMDb.
#
# Le due versioni usano il codice dell'AI Service: "finale" chiama proprio SimilarMovieStrategy, quindi le
# misure sono quelle dei consigli che si vedono nel sito. Per provare altri pesi si cambiano le costanti in
# cima a similar.py e si rilancia lo script.
#
# Stampa le misure medie su tutto il catalogo e, per un campione di film (i casi già discussi più, per ogni
# genere, il film più votato e uno con i voti nella media del genere), i primi consigli delle due versioni
# uno accanto all'altro, con la percentuale che si vede nella pagina. Non modifica niente.
#
# Uso, dalla cartella principale e con il Python dell'AI:
#     ai-service\.venv\Scripts\python scripts\check_similar.py --out prova_similar.txt
#     ai-service\.venv\Scripts\python scripts\check_similar.py --movie 157336 --movie 13
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

# Lo script usa il catalogo e la strategia dell'AI Service, gli stessi del servizio
# (Pylance non vede il sys.path qui sotto e segnalerebbe gli import come mancanti: per questo il commento pyright)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ai-service"))

from app.catalog import Catalog  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.config import default_catalog_dir  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.schemas import RecommendRequest  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.strategies.base import rank  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.strategies.similar import (  # pyright: ignore[reportMissingImports]  # noqa: E402
    GENRES_MAX, MIN_VOTES, POOL, QUALITY, RARE_SHARE, SimilarMovieStrategy, corrected_votes, genre_overlap,
)

# Generi che dicono il "tipo" di film più che l'argomento: servono solo a misurare il problema di Interstellar
# (cartoni e commedie tra i consigli di un film che non lo è), non entrano nel punteggio
REGISTER_GENRES = ("Animation", "Family", "Comedy", "Horror", "Documentary")

# Film già discussi, sempre nel campione se sono nel catalogo
DISCUSSED = {
    862: "Toy Story: horror tra i consigli",
    157336: "Interstellar: cartoni a tema spazio",
    13: "Forrest Gump: solo generi comuni",
    550: "Fight Club: un solo genere, comune",
    155: "The Dark Knight: tanti Batman",
    27205: "Inception: cinque generi",
}

COLUMN = 34      # larghezza di ogni colonna nel campione


# Consigli di "oggi" per il film in posizione index: tutti gli altri film per sola cosine similarity,
# con lo stesso ordine e lo stesso arrotondamento del servizio (rank di base.py)
def today(catalog: Catalog, index: int, top: int) -> list[tuple[int, float]]:
    cosine = catalog.embeddings @ catalog.embeddings[index]
    others = np.flatnonzero(np.arange(len(catalog)) != index)
    return rank(catalog, others, cosine[others], top)


def main() -> int:
    parser = argparse.ArgumentParser(description="Confronto tra i consigli di similar di oggi e quelli finali.")
    parser.add_argument("--catalog-dir", type=Path, default=None, help="default: CATALOG_DIR o dataset/catalog")
    parser.add_argument("--top", type=int, default=20, help="consigli su cui fare le misure (default 20)")
    parser.add_argument("--show", type=int, default=10, help="consigli mostrati nel campione (default 10)")
    parser.add_argument("--movie", type=int, action="append", help="id di un film da mostrare (anche più volte)")
    parser.add_argument("--out", type=Path, default=None, help="scrive tutto in questo file invece che a schermo")
    args = parser.parse_args()
    if not 0 < args.show <= args.top <= min(POOL, 100):
        parser.error(f"serve 0 < --show <= --top <= {min(POOL, 100)}")

    # I titoli hanno lettere non inglesi: senza questo la console di Windows va in errore
    sys.stdout.reconfigure(encoding="utf-8")
    out = args.out.open("w", encoding="utf-8") if args.out else sys.stdout

    def say(text: str = "") -> None:
        print(text, file=out)

    catalog = Catalog.load(args.catalog_dir or default_catalog_dir())
    n = len(catalog)
    strategy = SimilarMovieStrategy(catalog, {})
    genres = strategy.genres
    corrected = corrected_votes(catalog)

    # I consigli delle due versioni per ogni film: (indici dei film consigliati, percentuali della pagina)
    print(f"Calcolo dei consigli per {n} film...", file=sys.stderr)
    versions: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    for name in ("oggi", "finale"):
        picked = np.empty((n, args.top), dtype=np.int64)
        shown = np.empty((n, args.top))
        for index in range(n):
            if name == "oggi":
                results = today(catalog, index, args.top)
            else:
                request = RecommendRequest(mode="similar", movie_id=int(catalog.ids[index]), limit=args.top)
                results = strategy.recommend(request).results
            picked[index] = [catalog.id_to_index[movie_id] for movie_id, _ in results]
            shown[index] = [score for _, score in results]
        versions[name] = picked, shown

    say(f"Catalogo {catalog.version}: {n} film. Gruppo di {POOL} film più simili, misure sui primi {args.top} consigli")
    say(f"Generi: peso da 0 a {GENRES_MAX:.0%}, al massimo con i generi che hanno il {RARE_SHARE:.0%} dei film o meno")
    say(f"Voto: {QUALITY:.0%}, corretto con {MIN_VOTES} voti verso la media del catalogo")
    say("Peso dei generi di alcuni film: " + ", ".join(
        f"{catalog.titles[catalog.id_to_index[i]]} {strategy.genre_weights[catalog.id_to_index[i]]:.0%}"
        for i in DISCUSSED if i in catalog.id_to_index))

    # 1. Misure medie su tutto il catalogo. "uguali a oggi" = quanti dei primi consigli c'erano già oggi
    register = np.array([name in REGISTER_GENRES for name in catalog.genres])
    chosen = genres[:, None, :]
    today_picked = versions["oggi"][0]
    say(f"\n=== Misure medie su tutti i {n} film")
    say(f"  {'versione':8} {'contenuto':>10} {'genere estraneo':>16} {'nessun genere':>14} {'voto':>6} {'voti (mediana)':>15} {'uguali a oggi':>14}")
    for name, (picked, _) in versions.items():
        cosine = np.einsum("ij,ikj->ik", catalog.embeddings, catalog.embeddings[picked])
        extra_register = (genres[picked][:, :, register] & ~chosen[:, :, register]).any(axis=2)
        overlap = genre_overlap(chosen, genres[picked])
        # Per ogni film: [i, j, k] = il j-esimo consiglio di oggi è il k-esimo di questa versione
        same = (today_picked[:, :, None] == picked[:, None, :]).any(axis=1)
        say(f"  {name:8} {cosine.mean() * 100:9.1f}% {extra_register.mean() * 100:15.1f}%"
            f" {(overlap == 0).mean() * 100:13.1f}% {corrected[picked].mean():6.2f}"
            f" {np.median(catalog.vote_counts[picked], axis=1).mean():15.0f} {same.mean() * 100:13.1f}%")
    say("\ncontenuto = somiglianza media dei consigli (la percentuale di oggi); genere estraneo = consigli con")
    say("/".join(REGISTER_GENRES) + " che il film scelto non ha; nessun genere = consigli senza generi in comune;")
    say("voto = voto corretto medio dei consigli; voti = quanto sono conosciuti i film consigliati.")

    # 2. Campione da leggere a mano: per ogni genere il film più votato e uno con i voti nella media
    # del genere, più i casi già discussi (o solo i film chiesti con --movie)
    sample: dict[int, str] = {}
    if args.movie:
        for movie_id in args.movie:
            index = catalog.id_to_index.get(movie_id)
            if index is None:
                print(f"Film {movie_id} non trovato nel catalogo", file=sys.stderr)
            else:
                sample[index] = "scelto con --movie"
    else:
        for movie_id, reason in DISCUSSED.items():
            if movie_id in catalog.id_to_index:
                sample[catalog.id_to_index[movie_id]] = reason
        votes = catalog.vote_counts
        for genre, column in sorted(zip(catalog.genres, genres.T), key=lambda x: -x[1].sum()):
            members = np.flatnonzero(column)
            famous = [i for i in members[np.lexsort((catalog.ids[members], -votes[members]))] if i not in sample]
            if famous:
                sample[famous[0]] = f"{genre}: il più votato"
            reliable = members[votes[members] >= MIN_VOTES]
            if reliable.size:
                median = np.median(votes[reliable])
                typical = [i for i in reliable[np.lexsort((catalog.ids[reliable], np.abs(votes[reliable] - median)))]
                           if i not in sample]
                if typical:
                    sample[typical[0]] = f"{genre}: voti nella media del genere"

    say(f"\n\n=== Campione di {len(sample)} film: i primi {args.show} consigli delle due versioni, con la percentuale")
    say("che si vede nella pagina; [7.3] = voto corretto del film consigliato")
    for index, reason in sample.items():
        say(f"\n--- {catalog.titles[index]} ({catalog.years[index]}) [{catalog.genre_strings[index].replace('|', ', ')}]"
            f" - {reason} - peso dei generi {strategy.genre_weights[index]:.0%}")
        say("     " + "".join(f"{name:{COLUMN}}" for name in versions))
        for position in range(args.show):
            cells = []
            for picked, shown in versions.values():
                movie = picked[index, position]
                text = f"{shown[index, position] * 100:3.0f}% {catalog.titles[movie]}"
                text = text[:COLUMN - 7] + f" [{corrected[movie]:.1f}]"
                cells.append(f"{text:{COLUMN}}")
            say(f"  {position + 1:2} " + "".join(cells))

    if args.out:
        out.close()
        print(f"Scritto in {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
