# Header usato dal JavaScript del cuore
FETCH = {"X-Requested-With": "fetch"}


# Registra un utente di prova (la registrazione lo lascia già loggato)
def login_user(client):
    client.post("/register", data={"username": "mario", "password": "password123"})


# Da non loggato la watchlist non si può modificare
def test_add_requires_login(client):
    response = client.post("/watchlist/add", data={"movie_id": 11}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    # Con next_url il login riporta alla pagina da cui si è partiti
    response = client.post("/watchlist/add", data={"movie_id": 11, "next_url": "/?movie=11"}, follow_redirects=False)
    assert response.headers["location"] == "/login?next_url=/%3Fmovie%3D11"

# Dal JavaScript, da non loggato, la risposta è un errore 401
def test_add_requires_login_fetch(client):
    response = client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH)
    assert response.status_code == 401


# Aggiungere e togliere un film cambia il cuore sulla scheda
def test_add_and_remove(client):
    login_user(client)
    assert client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH).json() == {"saved": True}
    assert "Remove from watchlist" in client.get("/watchlist?movie=11").text  # cuore pieno
    assert client.post("/watchlist/remove", data={"movie_id": 11}, headers=FETCH).json() == {"saved": False}
    assert "Add to watchlist" in client.get("/watchlist?movie=11").text  # cuore vuoto


# Dopo il clic dal form si torna alla pagina di partenza
def test_add_redirects_back(client):
    login_user(client)
    response = client.post(
        "/watchlist/add",
        data={"movie_id": 11, "next_url": "/?movie=11"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/?movie=11"


# Un indirizzo esterno come pagina di ritorno viene ignorato
def test_redirect_to_external_site_is_blocked(client):
    login_user(client)
    response = client.post(
        "/watchlist/add",
        data={"movie_id": 11, "next_url": "//evil.com"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/"


# Da non loggato la scheda non mostra il cuore
def test_no_heart_when_logged_out(client):
    text = client.get("/?movie=11").text
    assert "Add to watchlist" not in text
    assert "Remove from watchlist" not in text


# I 4 film di prova, salvati in quest'ordine (l'ultimo salvato è 12 Angry Men)
TEST_MOVIES = [11, 157336, 808, 389]


# Salva i film di prova nella watchlist dell'utente loggato
def save_test_movies(client):
    for movie_id in TEST_MOVIES:
        client.post("/watchlist/add", data={"movie_id": movie_id}, headers=FETCH)


# Vero se i titoli compaiono nella pagina esattamente in quest'ordine
def in_order(text, titles):
    positions = [text.index(title) for title in titles]
    return positions == sorted(positions)


# Da non loggato la pagina rimanda al login, che poi riporta qui con gli stessi filtri
def test_watchlist_requires_login(client):
    response = client.get("/watchlist", follow_redirects=False)
    assert response.headers["location"] == "/login?next_url=/watchlist"
    response = client.get("/watchlist", params={"genre": "Drama", "sort": "title"}, follow_redirects=False)
    assert response.headers["location"] == "/login?next_url=/watchlist%3Fgenre%3DDrama%26sort%3Dtitle"


# Watchlist vuota: compare l'invito a cercare un film
def test_watchlist_empty(client):
    login_user(client)
    assert "Your watchlist is empty" in client.get("/watchlist").text


# Senza filtri: tutti i film, dal più recente
def test_watchlist_recent_first(client):
    login_user(client)
    save_test_movies(client)
    text = client.get("/watchlist").text
    assert in_order(text, ["12 Angry Men", "Shrek", "Interstellar", "Star Wars"])


# Filtro per genere
def test_filter_genre(client):
    login_user(client)
    save_test_movies(client)
    text = client.get("/watchlist", params={"genre": "Drama"}).text
    assert "Interstellar" in text and "12 Angry Men" in text
    assert "Star Wars" not in text and "Shrek" not in text


# Filtri combinati senza risultati: messaggio con il link per toglierli
def test_filters_no_match(client):
    login_user(client)
    save_test_movies(client)
    text = client.get("/watchlist", params={"genre": "Animation", "decade": "1950"}).text
    assert "No saved movies match these filters" in text


# Un genere che non è nella watchlist viene ignorato: si vedono tutti i film
def test_unknown_genre_is_ignored(client):
    login_user(client)
    save_test_movies(client)
    text = client.get("/watchlist", params={"genre": "Western"}).text
    assert "Star Wars" in text and "Shrek" in text


# Ordinamento per anno di uscita, dal più vecchio
def test_sort_oldest(client):
    login_user(client)
    save_test_movies(client)
    text = client.get("/watchlist", params={"sort": "oldest"}).text
    assert in_order(text, ["12 Angry Men", "Star Wars", "Shrek", "Interstellar"])


# Segna (watched=1) o toglie (watched=0) il ✓ di un film, come fa il JavaScript
def set_watched(client, movie_id, watched):
    return client.post(
        "/watchlist/watched",
        data={"movie_id": movie_id, "watched": watched},
        headers=FETCH,
    )


# Da non loggato il ✓ non si può usare
def test_watched_requires_login(client):
    assert set_watched(client, 11, 1).status_code == 401


# Segnare e togliere il ✓ cambia lo stato mostrato nella watchlist
def test_mark_and_unmark_watched(client):
    login_user(client)
    client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH)
    assert set_watched(client, 11, 1).json() == {"watched": True}
    assert "Mark as not watched" in client.get("/watchlist").text  # ✓ verde
    assert set_watched(client, 11, 0).json() == {"watched": False}
    assert "Mark as not watched" not in client.get("/watchlist").text  # ✓ grigio


# Un film non salvato non può essere segnato come visto (e non viene aggiunto)
def test_watched_on_unsaved_movie_does_nothing(client):
    login_user(client)
    set_watched(client, 11, 1)
    assert "Your watchlist is empty" in client.get("/watchlist").text


# Filtri "Watched" e "To watch"
def test_filter_watched_status(client):
    login_user(client)
    save_test_movies(client)
    set_watched(client, 808, 1)  # Shrek visto
    watched = client.get("/watchlist", params={"status": "watched"}).text
    assert "Shrek" in watched and "Interstellar" not in watched
    to_watch = client.get("/watchlist", params={"status": "to_watch"}).text
    assert "Interstellar" in to_watch and "Shrek" not in to_watch

# Filtro "Watched" senza nessun film visto: spiega come segnarne uno
def test_filter_watched_none_yet(client):
    login_user(client)
    save_test_movies(client)
    text = client.get("/watchlist", params={"status": "watched"}).text
    assert "No watched movies yet" in text
    assert "No saved movies match these filters" not in text


# Filtro "To watch" con tutti i film visti
def test_filter_to_watch_all_watched(client):
    login_user(client)
    save_test_movies(client)
    for movie_id in TEST_MOVIES:
        set_watched(client, movie_id, 1)
    text = client.get("/watchlist", params={"status": "to_watch"}).text
    assert "You've watched every movie on your list" in text


# Con almeno un film visto, "Watched" più un genere senza visti dà il messaggio normale
def test_filter_watched_with_genre_no_match(client):
    login_user(client)
    save_test_movies(client)
    set_watched(client, 808, 1)  # Shrek: animazione
    text = client.get("/watchlist", params={"status": "watched", "genre": "Drama"}).text
    assert "No saved movies match these filters" in text

# "Highest rated": i film con pochi voti (Stiff Upper Lips, 10 con 1 voto) vanno in fondo, in una sezione a parte
def test_sort_rating_few_votes_section(client):
    login_user(client)
    save_test_movies(client)
    client.post("/watchlist/add", data={"movie_id": 89861}, headers=FETCH)
    text = client.get("/watchlist", params={"sort": "rating"}).text
    assert in_order(text, ["12 Angry Men", "Not enough votes yet", "Stiff Upper Lips"])


    # "Lowest rated": stessa sezione in fondo, e sopra si parte dal voto più basso
    text = client.get("/watchlist", params={"sort": "lowest"}).text
    assert in_order(text, ["Shrek", "12 Angry Men", "Not enough votes yet", "Stiff Upper Lips"])


# Senza film poco votati, o con un altro ordinamento, la sezione non c'è
def test_few_votes_section_only_when_needed(client):
    login_user(client)
    save_test_movies(client)
    assert "Not enough votes yet" not in client.get("/watchlist", params={"sort": "rating"}).text
    client.post("/watchlist/add", data={"movie_id": 89861}, headers=FETCH)
    assert "Not enough votes yet" not in client.get("/watchlist").text


# Il ✓ compare solo nella watchlist, non nella scheda della home
def test_check_only_in_watchlist(client):
    login_user(client)
    client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH)
    assert "Mark as watched" in client.get("/watchlist").text
    assert "Mark as watched" not in client.get("/?movie=11").text


# Senza filtri il contatore conta tutta la watchlist
def test_counter(client):
    login_user(client)
    save_test_movies(client)
    set_watched(client, 808, 1)
    set_watched(client, 11, 1)
    text = client.get("/watchlist").text
    assert '<span id="count-total">4</span>' in text
    assert '<span id="count-watched">2</span>' in text
    assert "count-shown" not in text
    assert "clear-filters" not in text


# Con un filtro conta i film mostrati, su quanti sono in tutto
def test_counter_with_filter(client):
    login_user(client)
    save_test_movies(client)
    set_watched(client, 808, 1)  # Shrek: animazione, visto
    set_watched(client, 11, 1)   # Star Wars: visto, ma non è animazione
    text = client.get("/watchlist", params={"genre": "Animation"}).text
    assert '<span id="count-shown">1</span>' in text
    assert '<span id="count-total">4</span>' in text
    assert '<span id="count-watched">1</span>' in text  # solo Shrek: Star Wars è fuori dal filtro


# La ricerca nella watchlist mostra la scheda del film scelto, col cuore per salvarlo e senza ✓
def test_watchlist_selected_movie(client):
    login_user(client)
    response = client.get("/watchlist", params={"movie": 157336})
    assert "Interstellar" in response.text
    assert "Add to watchlist" in response.text
    assert "Mark as watched" not in response.text


# "Clear" toglie i filtri ma tiene l'ordinamento
def test_clear_filters_keeps_sort(client):
    login_user(client)
    save_test_movies(client)
    text = client.get("/watchlist", params={"genre": "Animation", "sort": "rating"}).text
    assert 'href="/watchlist?sort=rating" class="clear-filters"' in text

    
# Da non loggato le statistiche portano al login, che poi riporta qui
def test_stats_requires_login(client):
    response = client.get("/stats", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login?next_url=/stats"


# Watchlist vuota: un messaggio invece dei numeri
def test_stats_empty(client):
    login_user(client)
    text = client.get("/stats").text
    assert "No stats yet" in text
    assert "Overview" not in text


# Con 4 film salvati e 1 visto (Shrek) le sezioni ci sono e i numeri tornano
def test_stats_page(client):
    login_user(client)
    save_test_movies(client)
    set_watched(client, 808, 1)
    text = client.get("/stats").text
    assert '<span class="stats-number">4</span> movies saved' in text
    assert '<span class="stats-number">1</span> movies watched' in text
    for section in ["Overview", "Genres", "Decades", "Your taste", "Ratings", "Records", "Watch next"]:
        assert f"<h2>{section}</h2>" in text


# I temi: la trilogia di Star Wars ha in comune "jedi", "space opera"... Con un film solo nessun tema si ripete
def test_stats_themes(client):
    login_user(client)
    client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH)
    assert "Themes you love" not in client.get("/stats").text
    for movie_id in (1891, 1892):
        client.post("/watchlist/add", data={"movie_id": movie_id}, headers=FETCH)
    text = client.get("/stats").text
    assert "<h2>Themes you love</h2>" in text
    assert "3 of your movies are about" in text
    assert "Space opera" in text
    # 11 temi in comune: 5 barre e 6 pillole, nessun tema minore
    assert "Show 6 more themes" in text
    assert "minor theme" not in text


# Basta un film perché la pagina mostri tutte le sezioni
def test_stats_one_movie(client):
    login_user(client)
    client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH)
    text = client.get("/stats").text
    for section in ["Overview", "Genres", "Decades", "Your taste", "Directors", "Ratings", "Records", "Watch next"]:
        assert f"<h2>{section}</h2>" in text
        assert "grow your directors' ranking" in text  # un solo regista: sotto c'è l'invito ad aggiungere film


# Tutto visto: Watch next mostra un film a caso che non è nella watchlist, e il pulsante per cambiarlo
def test_stats_random_movie_when_all_watched(client):
    login_user(client)
    client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH)
    set_watched(client, 11, 1)
    text = client.get("/stats").text
    assert "How about a random one?" in text
    assert "Show another" in text
    assert "/stats?skip=11#" not in text  # il film a caso non è Star Wars, che è già salvato


# I film nelle statistiche portano alla loro scheda nella watchlist, che si riconosce dall'id del film
def test_stats_links_open_watchlist_card(client):
    login_user(client)
    client.post("/watchlist/add", data={"movie_id": 11}, headers=FETCH)
    assert 'href="/watchlist#movie-11"' in client.get("/stats").text
    assert 'class="movie-card" data-movie-id="11"' in client.get("/watchlist").text
