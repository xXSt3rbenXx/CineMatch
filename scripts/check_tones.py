# Verifica delle frasi dei toni del quiz (docs/ai-contract.md, §5 "Come verificarle"), con il modello vero:
# per ogni tono stampa i primi film del catalogo, poi la somiglianza tra i toni, segnalando le coppie
# troppo vicine (sopra 0.8 una delle due frasi va riscritta). Esce con codice 1 se ce ne sono.
#
# Uso, dalla cartella principale e con il Python dell'AI (serve il modello):
#     ai-service\.venv\Scripts\python scripts\check_tones.py
#     ai-service\.venv\Scripts\python scripts\check_tones.py --tone dark --top 30
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Lo script usa il codice dell'AI Service (app.tones, app.catalog): stessa logica del servizio
# (Pylance non vede il sys.path qui sotto e segnalerebbe gli import come mancanti: per questo il commento pyright)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "ai-service"))

from app.catalog import Catalog  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.config import default_catalog_dir  # pyright: ignore[reportMissingImports]  # noqa: E402
from app.tones import TONE_PHRASES, load_sentence_encoder, tone_report  # pyright: ignore[reportMissingImports]  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Primi film di ogni tono e somiglianza tra i toni.")
    parser.add_argument("--catalog-dir", type=Path, default=None, help="default: CATALOG_DIR o dataset/catalog")
    parser.add_argument("--top", type=int, default=15, help="quanti film mostrare per tono (default 15)")
    parser.add_argument("--tone", choices=sorted(TONE_PHRASES), help="mostra solo questo tono")
    parser.add_argument("--too-close", type=float, default=0.8, help="soglia per due toni troppo vicini")
    args = parser.parse_args()

    # I titoli hanno lettere non inglesi: senza questo la console di Windows va in errore
    sys.stdout.reconfigure(encoding="utf-8")

    catalog = Catalog.load(args.catalog_dir or default_catalog_dir())
    print(f"Catalogo {catalog.version}: {len(catalog)} film, modello {catalog.model}\n")
    report = tone_report(catalog, load_sentence_encoder(catalog.model), top=args.top, too_close=args.too_close)

    for tone, movies in report["top"].items():
        if args.tone and tone != args.tone:
            continue
        print(f"=== {tone}")
        for movie in movies:
            print(f"  {movie['score']:.3f}  {movie['title'][:45]:45}  {movie['year']}  {movie['genres'].replace('|', ', ')}")
        print()

    print("=== Toni più vicini tra loro")
    for a, b, value in report["pairs"][:5]:
        print(f"  {value:.3f}  {a} / {b}")

    if report["too_close"]:
        print(f"\nTroppo vicini (sopra {args.too_close}): riscrivere una delle due frasi")
        for a, b, value in report["too_close"]:
            print(f"  {value:.3f}  {a} / {b}")
        return 1
    print(f"\nNessuna coppia sopra {args.too_close}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
