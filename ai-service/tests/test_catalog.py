import logging

import numpy as np
import pandas as pd
import pytest

from app.catalog import Catalog
from tests.helpers import FILM_IDS, FILMS, MODEL, VERSION, write_catalog


# ---------- Catalogo valido ----------

def test_catalog_is_loaded(catalog):
    assert len(catalog) == len(FILMS)
    assert catalog.version == VERSION
    assert catalog.model == MODEL
    assert list(catalog.ids) == FILM_IDS
    assert catalog.titles[0] == "Dust and Gold"
    assert catalog.id_to_index[101] == 0 and catalog.id_to_index[130] == 29
    assert catalog.embeddings.dtype == np.float32
    assert catalog.embeddings.shape == (len(FILMS), 4)
    assert catalog.vote_counts[catalog.id_to_index[118]] == 80
    assert catalog.vote_averages[catalog.id_to_index[118]] == 7.5
    assert catalog.vote_averages.dtype == np.float64


# Generi validi, primo e ultimo anno e durata massima si calcolano dal catalogo (§6)
def test_limits_are_computed_from_the_catalog(catalog):
    assert catalog.genres == ["Action", "Comedy", "Drama", "Horror", "Romance", "Science Fiction", "Thriller", "Western"]
    assert catalog.min_year == 1950
    assert catalog.max_year == 2020
    assert catalog.max_runtime == 180


def test_genre_masks(catalog):
    westerns = [int(catalog.ids[i]) for i in np.flatnonzero(catalog.genre_masks["Western"])]
    assert westerns == [101, 102, 103]


# Un film senza anno ha anno 0 e non conta per il primo anno del catalogo
def test_missing_year_is_ignored_for_the_limits(tmp_path):
    films = FILMS[:3] + [(999, "No Year", None, 90, "Drama", 10, 6.0, (1, 0, 0, 0))]
    catalog = Catalog.load(write_catalog(tmp_path, films))
    assert catalog.years[catalog.id_to_index[999]] == 0
    assert catalog.min_year == 2010


# Un film senza voto ha voto 0, come i film che su TMDB non hanno ancora voti
def test_missing_vote_average_is_zero(tmp_path):
    films = FILMS[:3] + [(999, "No Vote", 2000, 90, "Drama", 0, None, (1, 0, 0, 0))]
    catalog = Catalog.load(write_catalog(tmp_path, films))
    assert catalog.vote_averages[catalog.id_to_index[999]] == 0


# Embedding non normalizzati: si normalizzano all'avvio, con un avviso nel log
def test_embeddings_are_normalized(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="ai-service"):
        catalog = Catalog.load(write_catalog(tmp_path, normalize=False))
    assert np.allclose(np.linalg.norm(catalog.embeddings, axis=1), 1.0)
    assert "normalizzati" in caplog.text


# ---------- Catalogo non valido: errore chiaro invece di risposte sbagliate ----------

@pytest.mark.parametrize("name", ["catalog.csv", "embeddings.npy", "meta.json"])
def test_missing_file(tmp_path, name):
    (write_catalog(tmp_path) / name).unlink()
    with pytest.raises(FileNotFoundError, match="build_catalog"):
        Catalog.load(tmp_path)


# Il voto medio serve all'ordinamento di similar: senza la colonna il servizio non parte
@pytest.mark.parametrize("column", ["vote_count", "vote_average"])
def test_missing_column(tmp_path, column):
    write_catalog(tmp_path)
    df = pd.read_csv(tmp_path / "catalog.csv")
    df.drop(columns=[column]).to_csv(tmp_path / "catalog.csv", index=False)
    with pytest.raises(ValueError, match=column):
        Catalog.load(tmp_path)


def test_empty_catalog(tmp_path):
    with pytest.raises(ValueError, match="vuoto"):
        Catalog.load(write_catalog(tmp_path, films=[]))


def test_duplicate_ids(tmp_path):
    with pytest.raises(ValueError, match="duplicati"):
        Catalog.load(write_catalog(tmp_path, films=FILMS[:2] + [FILMS[0]]))


# Catalogo ed embedding di due versioni diverse (righe in numero diverso)
def test_misaligned_embeddings(tmp_path):
    write_catalog(tmp_path)
    np.save(tmp_path / "embeddings.npy", np.load(tmp_path / "embeddings.npy")[:-1])
    with pytest.raises(ValueError, match="allineati"):
        Catalog.load(tmp_path)
