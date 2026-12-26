# CineMatch: accordi tra Core e AI Service

Riferimento unico per le parti in comune. Chi cambia qualcosa qui avvisa gli altri prima di farlo.

## 1. Infrastruttura

- Servizio `ai` nel docker-compose, porta **8001**.
- Il Core lo raggiunge con la variabile `AI_SERVICE_URL`:
  - `http://ai:8001` dentro Docker;
  - `http://127.0.0.1:8001` in locale (non `localhost`: su Windows prova prima l'IPv6 e rallenta ogni chiamata).
- L'AI monta `dataset/catalog` **in sola lettura** e legge `catalog.csv`, `embeddings.npy` e `meta.json`. Gli ID sono quelli di `catalog.csv`.
  - La cartella arriva dalla variabile `CATALOG_DIR`: in Docker vale `/data/catalog`, dove il compose monta il catalogo, ed è impostata nel Dockerfile dell'AI. Senza la variabile, in locale, l'AI usa `dataset/catalog` della cartella principale, la stessa che legge il Core.
- Modello: `all-MiniLM-L6-v2`.
- PyTorch **solo CPU**: nel requirements usare `--extra-index-url https://download.pytorch.org/whl/cpu`.
- Il modello si scarica **durante la build dell'immagine**, non al primo avvio.
- L'AI è **stateless**: tutto quello che serve arriva nella richiesta.
- Il Core si avvia anche se l'AI è spenta (niente `depends_on` bloccante). In quel caso mostra "Recommendations are unavailable right now. Please try again in a moment." e il resto del sito funziona.
- Il Core usa un timeout di **1 s per la connessione e 2 s per la lettura** verso l'AI. Per l'AI non c'è Circuit Breaker: c'è solo sulle locandine TMDB.
- Obiettivo di prestazioni: risposta entro **300 ms**, esclusa la fase di recupero delle locandine. Misurato sul prototipo con `scripts/check_latency.py`: P95 di 6,1 ms in `similar` e 2,6 ms in `quiz` su 200 richieste per modalità, al massimo 125 ms con 10 richieste in parallelo.

> **Nota:** le route dell'AI possono essere normali `def` (sincrone). Il calcolo con NumPy è lavoro di CPU: dentro un `async def` bloccherebbe l'unico thread che gestisce le richieste, e il servizio non risponderebbe a nessun altro (nemmeno a `/health`) finché il calcolo non finisce. Con `def`, FastAPI esegue ogni richiesta in un thread a parte. Il Core invece chiama l'AI con un client asincrono (`httpx.AsyncClient`), perché aspetta la rete e non calcola; le locandine di TMDB passano da una route `def` con client sincrono, che FastAPI esegue nel threadpool. Le scelte dei due servizi sono indipendenti e non cambiano il contratto.

## 2. `GET /health`

```json
{ "status": "ok", "catalog_version": "50ace13fc9b2" }
```

- `catalog_version` è il campo `version` di `dataset/catalog/meta.json`.
- L'endpoint serve all'healthcheck del compose.
- Il Core la confronta con la propria: alla prima risposta riuscita di `POST /recommend` chiede `GET /health` e, se le versioni sono diverse, scrive un avviso nel suo log ("Catalogo diverso tra Core e AI"). Il controllo non blocca niente e l'utente non lo vede; si ripete dopo una chiamata fallita all'AI, che potrebbe essere stata riavviata con un altro catalogo.

## 3. `POST /recommend`

Un solo endpoint. Il campo `mode` sceglie la strategia (Strategy Registry).

### Richiesta

| Campo | Tipo | Obbligatorio | Note |
|---|---|---|---|
| `mode` | string | sempre | `"similar"` oppure `"quiz"`, cioè una delle chiavi del `REGISTRY` (§7) |
| `movie_id` | int | solo in `similar` | il film scelto dall'utente |
| `genres` | list[string] | no (default `[]`) | da 0 a 2, nomi **esatti** del catalogo (vedi §6) |
| `year_min` | int o null | no | compreso nell'intervallo; null = nessun limite |
| `year_max` | int o null | no | compreso nell'intervallo; null = nessun limite |
| `max_runtime` | int o null | no | minuti, compreso; null = nessun limite |
| `tone` | string | solo in `quiz` | una delle chiavi del §5 |
| `exclude_ids` | list[int] | no (default `[]`) | film da non restituire: la watchlist dell'utente, se l'interruttore "Hide movies already in my watchlist" è acceso (vedi sotto) |
| `limit` | int | no (default `20`) | da 1 a 100; il Core chiede 100 per il "Load more". In `quiz`, se si allenta qualche filtro, la risposta ha al massimo 20 film, o `limit` se è più piccolo (vedi §4) |

In `similar` i campi del quiz vengono ignorati.

**Film già in watchlist.** In tutte e due le pagine, sopra i risultati, l'utente trova l'interruttore "Hide movies already in my watchlist", **acceso di default**: normalmente vede solo film che non ha ancora salvato.
- Interruttore acceso e utente con il login fatto: il Core manda in `exclude_ids` gli id della sua watchlist.
- Interruttore spento, oppure utente senza login: il Core manda una lista vuota.

L'AI non sa niente dell'interruttore né della watchlist: toglie semplicemente gli id che riceve.

```json
{ "mode": "similar", "movie_id": 155, "exclude_ids": [13, 680], "limit": 100 }
```

```json
{
  "mode": "quiz",
  "genres": ["Thriller", "Crime"],
  "year_min": 1990,
  "year_max": 2010,
  "max_runtime": 120,
  "tone": "tense",
  "exclude_ids": [],
  "limit": 100
}
```

### Risposta (200)

```json
{
  "results": [
    { "movie_id": 238, "score": 0.734 },
    { "movie_id": 680, "score": 0.712 }
  ],
  "relaxed_filters": ["runtime", "years"],
  "exact_count": 1,
  "applied": {
    "genres": ["Thriller", "Crime"],
    "year_min": 1980,
    "year_max": 2020,
    "max_runtime": null
  }
}
```

- `results`: al massimo `limit` film, già in ordine (§4). In `quiz`, se si è allentato qualche filtro, al massimo 20 (o `limit`, se è più piccolo).
- `score`: da 0 a 1, arrotondato a 3 decimali e portato a 0 se negativo. Il Core decide come mostrarlo: "73% match" in `similar`, "73% mood" in `quiz`.
  - In `similar` unisce la somiglianza di descrizione col film scelto, i generi in comune e il voto (§4).
  - In `quiz` è la cosine similarity con il tono. Generi, anni e durata sono solo filtri e non entrano nello score: per questo il Core lo chiama "mood" e non "match".
- `relaxed_filters`: i filtri allentati, nell'ordine in cui è successo. Valori possibili: `"runtime"`, `"years"`, `"genres"`. In `similar` è sempre `[]`.
- `applied`: i filtri **realmente usati** dopo l'allentamento, con null = tolto. Il Core li usa per mostrare all'utente i filtri allargati, come pillole scritte in decenni (es. "1980s – 2010s"). In `similar` vale `null`.
- `exact_count`: in `quiz`, quanti tra i primi film di `results` sono **esatti** (rispettano tutti i filtri scelti); quelli dopo sono **allentati**. Il Core lo usa per mostrare due sezioni. Se non si è allentato niente vale quanto la lunghezza di `results`. In `similar` vale `null`.

### Errori

- **404**: `movie_id` non presente nel catalogo.
- **422**: input non valido, con il formato automatico di FastAPI. Casi:
  - campo obbligatorio mancante;
  - `mode` che non è una chiave del `REGISTRY`;
  - tono sconosciuto;
  - genere che non esiste;
  - più di 2 generi;
  - `year_min > year_max`;
  - `limit` fuori da 1–100.

## 4. Strategie

### Regole comuni
- **Deterministico**: stessa richiesta, stessa risposta. Niente casualità (niente shuffle o sample).
- **Ordinamento stabile**: a parità di punteggio vince il film con **più voti** (`vote_count`). Se anche i voti sono uguali, vince l'**id più basso**.
- I film in `exclude_ids` vengono tolti **prima** di ordinare e di allentare i filtri. Quando contiene la watchlist (interruttore "Hide movies already in my watchlist" acceso), i risultati sono tutti film nuovi per l'utente.

### `similar` ("What do you like?")
Due passi:
1. **Gruppo**: si tolgono il film scelto e gli `exclude_ids`, poi si prendono i **100 film più simili per descrizione** (cosine similarity tra gli embedding). A parità di somiglianza entrano prima i più votati, poi l'id più basso.
2. **Riordino**: ogni film del gruppo riceve lo `score`

   ```
   score = (1 − g − 0,10) × cosine + g × generi in comune + 0,10 × voto
   ```

   - **generi in comune**: indice di Jaccard tra i generi dei due film (generi in comune / generi in tutto), da 0 a 1.
   - **g**, il peso dei generi, dipende dal film scelto e va da 0 a 0,30. La rarità di un genere è `log(film del catalogo / film con quel genere)`, e `g = 0,30 × min(1, rarità media dei generi del film scelto / log(1 / 0,05))`: è al massimo quando i generi del film sono rari come un genere che ha il 5% dei film o meno. Così un genere raro (Western, Documentary, Animation) dice molto del film e uno comune (Drama) poco. Esempi: Fight Club (solo Drama) 7%, Forrest Gump 11%, Interstellar 16%, Toy Story 21%, un film solo Western o solo Documentary 30%.
   - **voto**: voto corretto come fa IMDb, `(voti × voto medio + 50 × media del catalogo) / (voti + 50)`, con la media del catalogo pesata sui voti, poi riportato da 0 (il peggiore del catalogo) a 1 (il migliore). Con pochi voti si avvicina alla media: tre voti da 10 non bastano a passare davanti a un classico. 50 è lo stesso `MIN_VOTES` delle statistiche del Core.
- Ordine: `score` decrescente, poi voti, poi id. La percentuale mostrata è questo `score`, quindi i risultati sono sempre in ordine di percentuale.
- Nel punteggio il voto conta solo il 10%, quindi in pratica decide tra film quasi ugualmente simili: sposta lo `score` di circa 2 punti, quasi sempre meno di 4.
- Rarità dei generi, pesi e voti si calcolano dal catalogo **una volta all'avvio**. I numeri (100, 0,30, 5%, 0,10, 50) sono costanti in cima a `app/strategies/similar.py`, scelte misurando su tutto il catalogo con `scripts/check_similar.py` (§8).

### `quiz` ("Feeling lucky")

**Filtri** (un film passa se li rispetta tutti):
- **Generi**: ha **almeno uno** dei generi scelti (OR). Con la lista vuota passano tutti.
- **Anni**: `year_min ≤ year ≤ year_max`. Un limite a null non conta.
- **Durata**: `runtime ≤ max_runtime`. Con il filtro durata attivo, i film senza durata (vuota o 0) vengono esclusi.

**Come funziona**, passo per passo:
1. Si applicano al catalogo i filtri e `exclude_ids`: restano i film **esatti**, quelli che rispettano tutte le risposte dell'utente.
2. Se gli esatti sono 20 o più, non si allenta niente: si ordinano (vedi **Ordine**) e si restituiscono i primi `limit`.
3. Se sono meno di 20, si mettono da parte e si allenta un filtro alla volta (vedi **Allentamento**), rifiltrando ogni volta, finché i candidati, esatti compresi, non arrivano a 20 o non resta niente da allentare. I film in più trovati così sono gli **allentati**.
4. Esatti e allentati si ordinano **separatamente** (vedi **Ordine**). La risposta contiene prima tutti gli esatti, poi gli allentati, fino a 20 in tutto (o fino a `limit`, se è più piccolo). I due gruppi non si mescolano mai: un film allentato non passa davanti a un film esatto, anche se ha uno score più alto.

**Tono**:
- Non è un filtro: ordina i candidati.
- Ogni tono è l'embedding della sua frase (o la media, se le frasi sono due), calcolato all'avvio.
- Anche gli embedding dei film sono fissi, quindi lo `score` di ogni film per ogni tono si può calcolare **una volta all'avvio**. A ogni richiesta restano solo filtri e ordinamento, e allentare non obbliga a ricalcolare niente.

**Ordine**: si confronta la prima chiave, e solo a parità si passa alla successiva.
1. `score` col tono, decrescente;
2. `vote_count`, decrescente;
3. `id`, crescente.

I generi servono **solo a filtrare** (almeno uno di quelli scelti) e non spostano l'ordine. Un film con entrambi i generi ma lontano dal tono non passa davanti a un film con un genere solo ma vicino al tono. Così l'ordine dei risultati coincide sempre con la percentuale mostrata all'utente.

L'ordinamento usa lo `score` completo. L'arrotondamento a 3 decimali si fa solo nella risposta.

**Allentamento** (passo 3): un filtro alla volta, in quest'ordine:
  1. **Durata**: +30 minuti a ogni passo. Quando supera il film più lungo del catalogo, il filtro è tolto.
  2. **Anni**: −10 a `year_min` e +10 a `year_max` a ogni passo (es. 1990–2010 → 1980–2020 → 1970–2030 → …). Ogni limite si ferma al primo o all'ultimo anno del catalogo, e si continua ad allargare l'altro. Così l'intervallo resta il più vicino possibile a quello scelto.
  3. **Generi**: si tolgono tutti insieme. L'ordine resta lo stesso: solo per tono.

- Il risultato non è mai vuoto: senza filtri resta tutto il catalogo ordinato per tono.
- Il "Load more" ha senso solo finché i film rispettano tutte le risposte dell'utente. Per questo in `quiz` un `limit` sopra 20 vale solo nel passo 2, quando non si allenta niente. Se si allenta (passi 3 e 4) la risposta ha al massimo 20 film, o `limit` se è più piccolo: dopo i primi 20 si scenderebbe solo verso film sempre più lontani dalle risposte.

## 5. Toni

Le **chiavi** sono fisse: il Core le usa nel form con le sue etichette. Le **frasi** le scegliete voi e restano dentro l'AI: l'utente vede solo l'etichetta.

| Chiave | Etichetta nel form |
|---|---|
| `light` | Light & fun |
| `tense` | Tense |
| `emotional` | Emotional |
| `romantic` | Romantic |
| `epic` | Epic adventure |
| `mind_bending` | Mind-bending |
| `scary` | Scary |
| `dark` | Dark & gritty |
| `thought_provoking` | Thought-provoking |
| `inspiring` | Inspiring |
| `musical` | Music & dance |
| `coming_of_age` | Growing up |

### Come scrivere frasi efficaci
L'embedding di un film non contiene solo la sinossi: contiene titolo, `Genres: …`, `Keywords: …` (i temi di TMDB, fino a 15), `Director: …` e sinossi (vedi `movie_text` in `scripts/build_catalog.py`). Le frasi dei toni funzionano meglio se **imitano lo stesso formato**: una frase in stile sinossi, seguita da una riga di keywords tipiche del tono.
- **In inglese**, come i testi dei film e il modello.
- **Descrivere situazioni e temi**, non l'effetto su chi guarda. "A detective races against time to stop a killer" funziona meglio di "a movie that keeps you on the edge of your seat".
- **Keywords reali**: prenderle tra quelle che compaiono davvero nel catalogo (es. le più frequenti nei film del genere più vicino al tono), non inventarle.
- **Niente negazioni** ("not scary", "without violence"): gli embedding le ignorano, e "not scary" finisce vicino a "scary".
- **Una frase per tono** per iniziare. Se il tono dipende troppo da poche parole, se ne aggiunge una seconda e si usa la media dei due vettori: equivale alla media delle due similarità.

### Come verificarle
- Per ogni tono, stampare i primi 15 film del catalogo e controllare a occhio che siano giusti.
- Controllare la similarità tra i vettori dei toni: se due toni superano circa 0.8, sono troppo vicini e una delle frasi va riscritta.

I due controlli li fa `scripts/check_tones.py`, che usa il modello vero e il catalogo. Si lancia dalla cartella principale con il Python dell'AI, `ai-service\.venv\Scripts\python scripts\check_tones.py`. Le opzioni `--top` e `--tone` scelgono quanti film mostrare e quale tono. Se due toni sono troppo vicini, lo script esce con codice 1.

### Frasi in uso
Le keywords sono state verificate sul catalogo: ognuna compare in almeno 10 film, tranne `parallel world` che è in 9.

- **light**: "A group of friends get into hilarious misadventures on a road trip. Keywords: friendship, best friend, group of friends, road trip, party, holiday."
- **tense**: "A detective races against time to stop a ruthless killer before he strikes again. Keywords: murder, serial killer, suspense, kidnapping, hostage, race against time."
- **emotional**: "After a tragedy, a man struggles to rebuild his life and find hope again. Keywords: dying and death, loss of father, loss of mother, loss of family, cancer, father son relationship."
- **romantic**: "Two strangers fall in love despite everything standing in their way. Keywords: love, new love, love of one's life, romance, romantic comedy."
- **epic**: "A hero embarks on an epic quest across vast lands to defeat a powerful enemy. Keywords: battle, army, war, hero, kingdom, sword and sorcery."
- **mind_bending**: "Reality starts to fall apart as a man uncovers a mystery about time and memory. Keywords: time travel, dream, virtual reality, memory, parallel world, identity."
- **scary**: "A family moves into a house haunted by a terrifying evil presence. Keywords: ghost, supernatural, demon, haunted house, demonic possession, curse, exorcism."
- **dark**: "A man is drawn into a violent world of gangsters, corruption and revenge. Keywords: corruption, gangster, revenge, prison, violence, drug dealer, neo-noir."
- **thought_provoking** (due frasi, si usa la media dei due vettori): "A scientist creates a machine that thinks and feels, and must decide what it means to be human. Keywords: artificial intelligence, philosophy, identity, clone, afterlife." e "An ordinary man discovers that his whole life is a lie and starts to question the world he lives in. Keywords: philosophy, faith, religion, loneliness, midlife crisis, dystopia."
- **inspiring**: "An underdog fights against all odds to make his dream come true. Keywords: sport, underdog, based on true story, biography, competition, teacher."
- **musical**: "A young singer chases her dream of performing on the big stage, one song and one dance at a time. Keywords: musical, music, singer, dancing, dance, concert."
- **coming_of_age**: "A shy teenager survives high school, first crushes and a summer that changes everything. Keywords: coming of age, teenager, high school, school, summer."

Gli ultimi cinque toni sono stati aggiunti dopo e provati il 10/12/2026 con `tone_report` (i primi 15 film di ogni tono e la similarità tra i toni). Nessuna coppia supera 0.8: la più vicina è `mind_bending` / `thought_provoking` con 0.444. `dark`, `inspiring`, `musical` e `coming_of_age` danno film coerenti (gangster e crimine; sport e storie di riscatto; danza e canto; scuola e adolescenza). `thought_provoking` con una frase sola ("A lonely man questions his identity...") era il più debole: punteggi bassi (0.35–0.45) e film presi per parole singole come "lonely" o "life" (es. *A Lonely Place to Die*). Ora ha due frasi, una sull'essere umani e una sul mettere in dubbio il mondo in cui si vive: i primi film sono tra gli altri *A.I.*, *The Man from Earth*, *Her*, *The Matrix*, *Gattaca* e *The Invention of Lying*, i punteggi salgono a 0.42–0.55 e il tono più vicino diventa `mind_bending` con 0.444 (con `emotional` scende da 0.567 a 0.387). Il 16/12/2026 tutte e dodici le frasi sono state riverificate con `scripts/check_tones.py` sul catalogo `50ace13fc9b2`, con gli stessi risultati.

## 6. Dati del catalogo utili

- 4743 film, anni dal 1916 al 2017, durata massima 338 minuti. Oggi tutti hanno la durata.
- Nel CSV i generi sono separati da `|`.
- Generi validi: Action, Adventure, Animation, Comedy, Crime, Documentary, Drama, Family, Fantasy, Foreign, History, Horror, Music, Mystery, Romance, Science Fiction, TV Movie, Thriller, War, Western.
- Il primo e l'ultimo anno, la durata massima e i generi validi vanno **calcolati dal catalogo all'avvio**, non scritti nel codice: il catalogo può cambiare.
- Da `catalog.csv` l'AI legge le colonne `id`, `title`, `year`, `runtime`, `genres`, `vote_count` e `vote_average` (quest'ultima serve al voto di `similar`). Sono obbligatorie: se ne manca una il servizio non parte e il messaggio d'errore la nomina. `keywords`, `director` e `overview` servono solo a costruire gli embedding e al Core.

## 7. Chi fa cosa

**AI Service**:
- `GET /health` e `POST /recommend` come sopra;
- le due strategie nel Registry;
- le frasi dei toni, scelte e provate;
- il Dockerfile;
- i test con pytest (vedi sotto).

**Core**:
- il client verso l'AI, con i timeout;
- un finto AI con lo stesso formato, per lavorare in parallelo: `scripts/fake_ai.py`, che si avvia dalla cartella principale con `core\.venv\Scripts\python -m uvicorn --app-dir scripts fake_ai:app --port 8001`. In `similar` ordina per generi in comune e voti, nel quiz applica filtri e allentamento veri ma ordina per voti, con percentuali finte;
- le pagine "What do you like?" e "Feeling lucky", con:
  - l'interruttore "Hide movies already in my watchlist", acceso di default: se è acceso, il Core manda in `exclude_ids` i film della watchlist;
  - il "Load more" (20 film per volta, fino a 100): in "What do you like?" sempre, in "Feeling lucky" solo se `relaxed_filters` è vuoto;
  - in "Feeling lucky", sopra i risultati, "Try different answers", che riapre il form con le risposte già compilate;
  - i risultati del quiz in due sezioni, esatti e allentati, usando `exact_count`;
  - la percentuale: "% match" in "What do you like?", "% mood" in "Feeling lucky", con le maschere del teatro e una spiegazione al passaggio del mouse;
  - il messaggio sui filtri allentati;
  - il messaggio "AI non disponibile".

### Struttura del codice: Strategy e Registry
I nomi qui sotto sono quelli del diagramma delle classi consegnato nel documento sui design pattern: vanno usati così, altrimenti il diagramma non corrisponde più al codice.

- **Registry** in `app/strategies/__init__.py`:

  ```python
  REGISTRY: dict[str, type[Strategy]] = {
      "similar": SimilarMovieStrategy,
      "quiz": QuizStrategy,
  }

  def build_strategies(catalog: Catalog, tone_scores: dict[str, np.ndarray]) -> dict[str, Strategy]:
      return {mode: cls(catalog, tone_scores) for mode, cls in REGISTRY.items()}
  ```

- **Context** in `app/main.py`: la funzione `create_app` crea l'applicazione e, all'avvio (nel `lifespan`), carica il catalogo, calcola i punteggi dei toni con `compute_tone_scores(catalog, encode_tones(encoder))` e chiama `build_strategies` una volta sola, salvando il risultato in `app.state.strategies`. La route `recommend(body: RecommendRequest, request: Request) -> RecommendResponse` (con `def`, non `async def`) prende la strategia con `request.app.state.strategies[body.mode]` e chiama il suo `recommend(body)`. Nessun `if` sul `mode`: la scelta la fa il dizionario. `create_app` accetta anche la cartella del catalogo e il codificatore, che i test sostituiscono con un mini catalogo e un codificatore finto.
- **`Recommendation`** in `strategies/base.py` ha anche il campo `exact_count: int | None = None`. Lo riempie `QuizStrategy`; in `similar` resta `None`.
- **Errori delle strategie**: in `strategies/base.py` ci sono `MovieNotFoundError` (film non nel catalogo) e `UnknownGenreError` (generi che non esistono, con la loro posizione nella lista). Le strategie le alzano e due `exception_handler` in `main.py` le trasformano in 404 e in 422, quest'ultimo con lo stesso formato dei 422 automatici di FastAPI. Così la route non deve conoscere gli errori delle singole strategie.
- **Validazione di `mode`**: in `schemas.py` il campo è `mode: str`, non un `Literal`, con un `field_validator` che accetta solo le chiavi del `REGISTRY` e altrimenti alza `ValueError` (FastAPI lo trasforma in 422). Il `REGISTRY` va importato dentro il validatore, per evitare l'import circolare con le strategie:

  ```python
  @field_validator("mode")
  @classmethod
  def _check_mode(cls, value: str) -> str:
      from app.strategies import REGISTRY
      if value not in REGISTRY:
          raise ValueError(f"Unknown mode '{value}'. Valid modes: {', '.join(REGISTRY)}")
      return value
  ```

  Le regole dei campi in `_check_mode_rules` valgono solo per la loro modalità (`movie_id` per `similar`, `tone` e filtri per `quiz`): una modalità nuova non eredita quelle del quiz.

- **Aggiungere una strategia**: una classe che estende `Strategy` e una riga nel `REGISTRY`, che associa la nuova modalità alla classe. `mode` la accetta da solo, e né l'endpoint né il Core cambiano; il Core la userà quando avrà una pagina per lei. Va aggiunta anche in questo contratto.

### Test dell'AI Service
Come per il Core, i test si lanciano con `pytest` e devono passare prima di ogni push. pytest e `httpx2` (che serve al `TestClient`) non sono in `requirements.txt`, perché all'immagine Docker non servono: stanno in `requirements-dev.txt`, da installare una volta nel `.venv` dell'AI con `pip install -r requirements-dev.txt`. Poi, dalla cartella `ai-service`, basta `python -m pytest`. Coprono almeno:
- **il contratto**, con il `TestClient` di FastAPI: formato di `/health` e di `/recommend` (nomi e tipi dei campi, compreso `exact_count`), 404 per un film inesistente, 422 per un input non valido (`mode` sconosciuto, tono sconosciuto, genere che non esiste, più di 2 generi, anni invertiti, `limit` fuori da 1–100);
- **`similar`**: il film scelto e gli `exclude_ids` non compaiono mai (e si tolgono prima di scegliere i 100), i risultati sono al massimo `limit`, la stessa richiesta dà sempre la stessa risposta; un film fuori dai 100 non torna mai; ordine e `score` seguono la formula, ricalcolata a mano nel test; i generi in comune fanno salire un film e quelli rari pesano di più; il voto corretto con pochi voti; gli spareggi nella scelta dei 100 e nell'ordine;
- **`quiz`**: i filtri (generi in OR, anni e durata compresi), l'ordine per tono e poi per voti e id, l'allentamento nell'ordine giusto (durata, anni, generi) con `relaxed_filters` e `applied` corretti, il risultato mai vuoto; gli esatti sempre prima degli allentati, con `exact_count` giusto; al massimo 20 film quando si allenta, fino a `limit` quando non si allenta;
- **il Registry**: le due strategie registrate, un'istanza per modalità, e una strategia finta aggiunta solo al `REGISTRY` che risponde senza toccare l'endpoint (`tests/test_registry.py`).

Per non caricare il modello vero, i test usano un mini catalogo di 30 film inventati, ognuno pensato per un caso (`tests/helpers.py`), con embedding a 4 dimensioni scritti a mano e un codificatore finto che dà a ogni tono un asse fisso. Anche `build_catalog.py` accetta un codificatore da sostituire nei test.

Questo elenco è il minimo indispensabile: ogni nuova funzione, correzione o caso particolare scoperto durante lo sviluppo va accompagnato dal suo test, così chi modifica il codice in seguito si accorge subito se rompe qualcosa.

## 8. Miglioramenti possibili

### Catalogo più pulito (fatto)
`scripts/build_catalog.py` toglie dalla colonna `keywords` del CSV le parole che parlano di come è fatto il film e non di cosa racconta (`NOISE_KEYWORDS`: `duringcreditsstinger`, `woman director`, `independent film`, `based on novel`, `sequel`, ecc.). Prima finivano negli embedding di centinaia di film diversi e li avvicinavano senza motivo.
- Sono tolte dal CSV e non solo dal testo per gli embedding, quindi è cambiata anche la versione del catalogo (oggi `50ace13fc9b2`): Core e AI si accorgono se uno dei due ha il catalogo vecchio.
- Gli ID e i film sono gli stessi di prima: le watchlist salvate non cambiano.
- `dataset/catalog/` non è nel repository: dopo il pull **ognuno rilancia** `build_catalog.py` completo (non `--catalog-only`) con il Python dell'AI, dalla cartella principale: `ai-service\.venv\Scripts\python scripts\build_catalog.py`.

### Ordinamento di `similar` con generi e voto (fatto)
Con la sola cosine similarity i consigli mescolavano argomento e registro (Interstellar → *Escape from Planet Earth*, Toy Story → horror) e si facevano ingannare dalle parole del titolo (Water → *Lady in the Water*, The Running Man → *Runner Runner*). Ora lo `score` di `similar` tiene conto anche dei generi e del voto (§4).
- `scripts/check_similar.py` confronta, su tutti i 4743 film, i primi 20 consigli di prima (sola cosine) con quelli del servizio, che chiama direttamente. I consigli con un genere "di registro" (Animation, Family, Comedy, Horror, Documentary) che il film scelto non ha scendono dal 28,0% al 13,2%, quelli senza nessun genere in comune dal 21,7% al 3,4%; la somiglianza media di descrizione cala poco (dal 48,7% al 46,5%) e il voto medio dei consigli sale (da 6,44 a 6,63). Lo script stampa anche, per un campione di 45 film, i primi consigli delle due versioni affiancati (uso: `ai-service\.venv\Scripts\python scripts\check_similar.py --out prova_similar.txt`, oppure `--movie <id>` per singoli film).
- Il gruppo dei 100 serve a non perdere l'argomento: generi e voto riordinano film già simili per descrizione, non ne portano di lontani.
- Il formato della risposta non cambia e il catalogo non va rigenerato: cambia solo il significato di `score` in `similar`, e l'AI ora legge anche `vote_average`. Il Core non cambia.
- Limite: dove il catalogo non ha buoni vicini anche i consigli migliori restano lontani. Per esempio, per Garfield, dopo il seguito tutti gli altri film hanno una cosine tra 0,35 e 0,50.