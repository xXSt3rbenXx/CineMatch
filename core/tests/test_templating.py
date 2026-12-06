from app.templating import static_url


def test_static_url_has_version():
    url = static_url("css/base.css")
    # La versione è la data di modifica del file, in secondi
    assert url.startswith("/static/css/base.css?v=")
    assert url.split("?v=")[1].isdigit()


def test_static_url_missing_file():
    assert static_url("css/nope.css") == "/static/css/nope.css"


def test_pages_use_versioned_files(client):
    html = client.get("/").text
    assert 'href="/static/css/base.css?v=' in html
    assert 'src="/static/js/load_more.js?v=' in html
