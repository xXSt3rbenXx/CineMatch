import os
from pathlib import Path

# Impostazioni dell'AI Service. L'unica è la cartella del catalogo (catalog.csv, embeddings.npy, meta.json)

# In locale il catalogo è quello del repository, lo stesso che legge il Core
REPO_CATALOG_DIR = Path(__file__).resolve().parents[2] / "dataset" / "catalog"


# In Docker la cartella arriva da CATALOG_DIR (/data/catalog, dove il compose monta il catalogo);
# senza la variabile si usa quella del repository
def default_catalog_dir() -> Path:
    return Path(os.getenv("CATALOG_DIR") or REPO_CATALOG_DIR)
