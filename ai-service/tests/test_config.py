from pathlib import Path

from app.config import default_catalog_dir

# La cartella principale del repository: tests -> ai-service -> CineMatch
REPO_ROOT = Path(__file__).resolve().parents[2]


# In Docker: la cartella arriva da CATALOG_DIR
def test_catalog_dir_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("CATALOG_DIR", str(tmp_path))
    assert default_catalog_dir() == tmp_path


# In locale: dataset/catalog del repository, lo stesso del Core
def test_catalog_dir_default(monkeypatch):
    monkeypatch.delenv("CATALOG_DIR", raising=False)
    assert default_catalog_dir() == REPO_ROOT / "dataset" / "catalog"


# Una variabile vuota vale come assente
def test_empty_catalog_dir_uses_the_default(monkeypatch):
    monkeypatch.setenv("CATALOG_DIR", "")
    assert default_catalog_dir() == REPO_ROOT / "dataset" / "catalog"
