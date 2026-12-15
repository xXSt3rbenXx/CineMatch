import logging

from app.main import HideHealthChecks


# Una riga del log di uvicorn, come la scrive lui: client, metodo, percorso, versione HTTP, codice
def _access_record(path: str, status: int) -> logging.LogRecord:
    args = ("127.0.0.1:50000", "GET", path, "1.1", status)
    return logging.LogRecord("uvicorn.access", logging.INFO, __file__, 0, '%s - "%s %s HTTP/%s" %d', args, None)


# Gli healthcheck riusciti di Docker non riempiono il log
def test_successful_health_checks_are_hidden():
    assert not HideHealthChecks().filter(_access_record("/health", 200))


# Un healthcheck fallito resta nel log, così l'anomalia si vede
def test_failed_health_checks_are_kept():
    assert HideHealthChecks().filter(_access_record("/health", 503))


def test_other_requests_are_kept():
    assert HideHealthChecks().filter(_access_record("/recommend", 200))
    assert HideHealthChecks().filter(_access_record("/health?verbose=1", 200))


# Le righe che non vengono dalle richieste (senza i 5 dati) passano sempre
def test_other_log_lines_are_kept():
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 0, "messaggio libero", None, None)
    assert HideHealthChecks().filter(record)


def test_filter_is_on_the_uvicorn_access_log():
    assert any(isinstance(f, HideHealthChecks) for f in logging.getLogger("uvicorn.access").filters)
