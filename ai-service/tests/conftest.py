import pytest
from fastapi.testclient import TestClient

from app.catalog import Catalog
from app.main import create_app
from app.tones import compute_tone_scores, encode_tones
from tests.helpers import fake_encoder, write_catalog


# Il mini catalogo, scritto in una cartella temporanea nuova per ogni test
@pytest.fixture
def catalog_dir(tmp_path):
    return write_catalog(tmp_path / "catalog")


@pytest.fixture
def catalog(catalog_dir):
    return Catalog.load(catalog_dir)


# I punteggi dei toni calcolati come all'avvio del servizio, per confrontarli con le risposte
@pytest.fixture
def tone_scores(catalog):
    return compute_tone_scores(catalog, encode_tones(fake_encoder))


# Il servizio vero con il mini catalogo e il codificatore finto: il modello non si carica mai.
# Con il with parte anche lifespan, come all'avvio di uvicorn
@pytest.fixture
def client(catalog_dir):
    with TestClient(create_app(catalog_dir=catalog_dir, encoder=fake_encoder)) as test_client:
        yield test_client
