# Log delle modifiche: completamento dell'AI Service

Seguito di `docs/log-modifiche.md`, che resta com'è e riguarda la sessione precedente (fino al 10/12/2026). Qui c'è ogni modifica fatta dal 15/12/2026 in poi, in ordine.

**Punto di partenza.** Il vostro commit `db6937a` ("Aggiunto main") è partito da `92aba97`, perché il nostro commit del 10/12 (voci 39-42 del vecchio log) non era ancora stato pushato. L'abbiamo riapplicato sopra il vostro con un rebase, e ora è su GitHub come `7894949`. L'unico conflitto era su `ai-service/app/strategies/__init__.py`, creato da tutti e due: abbiamo tenuto la nostra versione, che è uguale alla vostra salvo i commenti, il nome `mode` al posto di `name` (come nel §7 del contratto) e l'`__all__`, che non usava nessuno. Se avevate altre modifiche locali su quel file, fate attenzione al prossimo pull.

## 15/12/2026

### 1. Tolto `ai-service/README.md`

**Problema**: il README dell'AI ripeteva in parte il contratto (struttura del codice, regole dei test, un pezzo di compose), e le copie erano già diverse dagli originali: ad esempio i valori dell'healthcheck non erano quelli del `docker-compose.yml`.

**Cosa cambia**: il file è tolto. Alla fine, quando l'applicativo funziona, scriveremo un solo README, quello nella cartella principale, che è la pagina del repository su GitHub. Conterrà le istruzioni pratiche per installare, generare il catalogo, avviare e lanciare i test, e rimanderà al contratto per tutto il resto. I comandi utili del vecchio README (avvio in locale, test) li riprendiamo lì.

### 2. Creato `ai-service/app/config.py`

**Problema**: `main.py` importa `default_catalog_dir` da `app.config`, ma il file non era nel repository, quindi il servizio si fermava subito con un `ImportError`, sia in locale sia in Docker.

**Cosa cambia**: `default_catalog_dir()` restituisce la cartella indicata da `CATALOG_DIR`, se la variabile c'è (in Docker vale `/data/catalog`, dove il compose monta il catalogo). Altrimenti restituisce `dataset/catalog` nella cartella principale del repository, la stessa che legge il Core. La variabile si legge a ogni chiamata, così i test possono cambiarla.

Provato con `uvicorn app.main:app --port 8001` dal `.venv` dell'AI, senza variabili: il servizio trova il catalogo (`50ace13fc9b2`, 4743 film), carica il modello in circa 10 s, e `/health`, `similar` e `quiz` rispondono.

### 3. `main.py` senza `if` sul mode, errori trasformati da gestori di eccezioni

**Problema**: la route `recommend` controllava a mano il film (con `if body.mode == "similar"`) e i generi (nel ramo `else`) prima di chiamare la strategia. Funzionava, ma andava contro il §7 del contratto e il diagramma consegnato ("Nessun `if` sul `mode`: la scelta la fa il dizionario"): con una terza strategia, il ramo `else` le avrebbe applicato il controllo dei generi del quiz. In più `MovieNotFoundError`, che `similar.py` alza dal 10/12, non veniva mai usata, ed `exact_count` non arrivava nella risposta.

**Cosa cambia**:
- **`strategies/base.py`**: nuova `UnknownGenreError`, accanto a `MovieNotFoundError`. Si porta dietro la posizione e il nome di ogni genere sconosciuto.
- **`strategies/quiz.py`**: all'inizio di `recommend` controlla i generi sul catalogo e alza `UnknownGenreError` (prima i generi sconosciuti venivano scartati in silenzio). Il controllo non può stare in `schemas.py`, perché i generi validi si conoscono solo dal catalogo.
- **`main.py`**: due `@app.exception_handler`, con `MovieNotFoundError` che diventa 404 e `UnknownGenreError` che diventa 422. Il 422 lo costruisce `request_validation_exception_handler` di FastAPI, quindi ha lo stesso formato degli altri errori di validazione, con `loc` che indica il genere sbagliato (es. `["body", "genres", 1]`). La route ora è una riga, `strategies[body.mode].recommend(body)`, e passa anche `exact_count` nella risposta (che resta `null` finché `quiz.py` non lo calcola, voce successiva). `HTTPException` non serve più.

Per chi chiama non cambia niente: stessi codici di prima. Il testo del 404 ora dice anche l'id (`"Movie 1 is not in the catalog"`), ma il Core non lo legge. In `similar` i generi continuano a essere ignorati, come dice il §3.

Provato con il servizio vero e con il catalogo: `similar` e `quiz` danno 200, un film inesistente 404, un genere inesistente 422 (con la sua posizione, uno per ogni genere sbagliato), un `mode` sconosciuto 422.

### 4. Quiz: esatti e allentati separati, al massimo 20 film, `exact_count` riempito

**Problema**: `QuizStrategy` ordinava tutti i candidati insieme per tono, anche quando aveva allentato i filtri, quindi un film allentato poteva finire davanti a uno che rispetta tutte le risposte. In più con l'allentamento restituiva fino a `limit` film (il Core ne chiede 100) invece di 20 al massimo, ed `exact_count` restava `null`. Esempio con Western, 2005-2010, al massimo 100 minuti: 47 film, con i 6 esatti sparsi in mezzo (`aEaaaaaaaaaaaEaaa…`). Il Core tiene solo i primi 20, quindi l'utente ne avrebbe visti 2 su 6.

**Cosa cambia** (`strategies/quiz.py`), come nel §4 del contratto:
- gli **esatti** si calcolano prima di allentare e si tengono da parte;
- se sono 20 o più non si allenta niente: si restituiscono i primi `limit`, con `exact_count` uguale al numero di risultati (risultati identici a prima);
- altrimenti si allenta come prima; gli **allentati** sono i candidati finali meno gli esatti (`np.setdiff1d`). I due gruppi si ordinano separatamente e la risposta ha prima gli esatti, poi gli allentati, al massimo 20 in tutto (o `limit`, se è più piccolo), con `exact_count` uguale al numero di esatti;
- il nuovo metodo `_ranked` ordina un gruppo per tono con `rank`, per non ripetere la stessa chiamata;
- in `_candidates` il filtro che scartava i generi sconosciuti è tolto: ora danno 422 prima (voce 3).

**Contratto** (§3 e §4): chiarito il caso di un `limit` sotto 20 con l'allentamento. Due frasi dicevano "al massimo `limit`" e altre due "con l'allentamento al massimo 20, `limit` non conta"; ora tutte dicono "al massimo 20, o `limit` se è più piccolo". Il Core chiede sempre 100, quindi per il sito non cambia niente.

Provato con 500 richieste a caso sul catalogo vero (generi, anni, durata, tono, `limit` ed `exclude_ids` a caso), confrontando la versione vecchia e la nuova. Senza allentamento (267 casi) i risultati sono identici. Con l'allentamento (233 casi) non ci sono mai più di 20 film né più di `limit`, gli esatti vengono sempre prima, ogni gruppo è in ordine, e `exact_count` è sempre pari agli esatti disponibili, quindi nessun esatto va perso. La versione vecchia mescolava i due gruppi in 67 casi su 233. L'esempio Western ora dà 20 film, i 6 esatti in testa (`EEEEEEaaaaaaaaaaaaaa`).

### 5. Core: anni scritti in decenni anche con un limite solo

**Problema**: quando l'AI allenta gli anni, un limite può arrivare al bordo del catalogo e venire tolto (`null`). La pillola dei filtri allentati mostrava allora l'anno secco, ad esempio "Up to 1979", mentre il resto della pagina parla in decenni ("1950s – 1960s"). Lo stesso succedeva nel riepilogo delle risposte scegliendo nel form solo "From" o solo "To" ("From 1980").

**Cosa cambia** (`core/app/quiz.py`, `years_text`): con un limite solo, se l'anno viene dal form (inizio decennio per "From", fine decennio per "To") si scrive il decennio, "From 1980s" e "Up to 1970s". Gli anni che non vengono dal form (ad esempio un URL scritto a mano con `year_min=1985`) restano numeri. Nell'AI non cambia niente: con i decenni del form l'allentamento di ±10 anni lascia i limiti allineati.

Test aggiornato in `test_quiz.py` (due casi nuovi). 160 test del Core verdi.

### 6. Core: pulsanti pieni più evidenti al passaggio del mouse

**Problema**: i pulsanti pieni (`.button-primary`: "Log in", "Create account", "Get recommendations", "Find similar movies") al passaggio del mouse si schiarivano appena, mentre quelli con il bordo si riempiono. Sembravano non reagire.

**Cosa cambia** (`core/app/static/css/forms.css`): restano pieni, perché sono l'azione principale della pagina. Al passaggio del mouse si alzano di 2px con la stessa ombra scura delle schede dei film (`0 6px 16px rgba(0, 0, 0, 0.35)`), oltre a schiarirsi come prima. Un alone arancio è stato provato e scartato: sullo sfondo scuro sembrava una macchia. Come gli altri effetti, vale solo con il mouse (`@media (hover: hover)`).

### 7. Test dell'AI Service

**Problema**: l'AI non aveva test. Il contratto (§7) li chiede, con un elenco minimo; abbiamo scelto di andare oltre e provare che tutto funzioni come deve, come nel Core.

**Cosa cambia** (file nuovi in `ai-service/`):
- **`requirements-dev.txt`**: `requirements.txt` più `pytest` e `httpx2` (serve al `TestClient`), con le stesse versioni del Core.
- **`pytest.ini`**: `pythonpath = .`, come nel Core.
- **`tests/helpers.py`**: il mini catalogo, 30 film inventati in una tabella leggibile, ognuno pensato per un caso (bordi di anni e durata, film senza durata, tre film con lo stesso embedding per gli spareggi, il primo e l'ultimo anno, il film più lungo, un film "opposto" con somiglianza negativa). Gli embedding hanno 4 dimensioni scelte a mano. Il codificatore finto dà a ogni frase dei toni un asse fisso, quindi gli ordinamenti sono prevedibili e il modello vero non si carica mai.
- **`tests/conftest.py`**: le fixture `catalog_dir`, `catalog`, `tone_scores` e `client`, che avvia il servizio vero (`create_app`, con lifespan) sul mini catalogo.
- **I test**, 104 in tutto:
  - `test_api.py`: formato di `/health` e `/recommend`, 404, tutti i 422 del §3 (anche il genere sconosciuto con la sua posizione), i bordi validi, i campi ignorati, l'avvio con `CATALOG_DIR` e con il modello letto da `meta.json`, l'errore chiaro senza catalogo;
  - `test_similar.py`: film scelto ed `exclude_ids` mai presenti, `limit`, ordine per somiglianza, spareggi, score arrotondati e mai negativi, determinismo;
  - `test_quiz.py`: filtri (generi in OR, anni e durata compresi agli estremi, film senza durata), ordine per tono con spareggi, allentamento passo per passo (durata di 30 in 30 fino a toglierla, anni fermi al bordo del catalogo mentre l'altro limite continua, generi), ordine durata, anni, generi, risultato mai vuoto, esatti prima degli allentati con `exact_count`, tetto di 20 (o `limit`), `exclude_ids` tolti prima di contare;
  - `test_registry.py`: il Registry del §7, e una strategia finta aggiunta solo al `REGISTRY` che funziona senza toccare l'endpoint;
  - `test_base.py`, `test_tones.py`, `test_catalog.py`, `test_config.py`: `rank`, `excluded_mask`, le eccezioni, i 12 toni del contratto, la media delle due frasi, gli score dei toni, `tone_report`, i controlli sul catalogo (file mancanti, colonne, duplicati, embedding non allineati o non normalizzati) e la cartella del catalogo.

**Controprova**: gli stessi test lanciati sul codice com'era stamattina (con `config.py` aggiunto) falliscono in 24 casi, proprio sui difetti corretti nelle voci 3 e 4. Sul codice di adesso passano tutti.

**Come si lanciano** (da `ai-service/`, con il `.venv` dell'AI attivo): una volta `pip install -r requirements-dev.txt`, poi `python -m pytest`.

### 8. Test: ignorato l'avviso di `opentelemetry` dentro fastapi

**Problema**: ricreando i venv, pip ha installato `opentelemetry-api` 1.46.1, una libreria che fastapi si porta dietro e che noi non fissiamo (fastapi chiede solo "1.44 o più recente"). Da quella versione, il modulo `opentelemetry._logs` che fastapi importa (sia 0.162.4 nel Core sia 0.165.0 nell'AI) è segnato come deprecato, e pytest mostrava un `DeprecationWarning` a ogni esecuzione. Non dipende dal nostro codice e non cambia niente nel funzionamento.

**Cosa cambia**: in `core/pytest.ini` e `ai-service/pytest.ini` una riga `filterwarnings` ignora solo quel messaggio; gli altri avvisi continuano a comparire. Da togliere quando si aggiorna fastapi a una versione che non lo dà più.

160 test del Core e 104 dell'AI verdi, senza avvisi.

**Nota per chi ha i venv**: se il prompt mostra `(.venv)`, non si capisce quale dei due è attivo. Prima di un `pip install` conviene controllare con `(Get-Command python).Source`: deve finire con `core\.venv\...` o `ai-service\.venv\...`. Oggi i pacchetti dell'AI (torch compreso) erano finiti per errore nel venv del Core, che abbiamo ricreato da zero.

### 9. `scripts/check_tones.py` e un commento del Core

**`scripts/check_tones.py`** (file nuovo): verifica delle frasi dei toni con il modello vero, come chiede il §5 del contratto ("Come verificarle"). Per ogni tono stampa i primi film del catalogo (15, o quanti se ne chiedono con `--top`), poi le coppie di toni più vicine, e segnala quelle sopra 0.8. In quel caso esce con codice 1. Con `--tone` mostra un tono solo. Usa `tone_report` di `app/tones.py`, già coperta dai test, quindi lo script si limita a stampare. Si lancia dalla cartella principale con il Python dell'AI: `ai-service\.venv\Scripts\python scripts\check_tones.py`. Gli import hanno un commento `pyright: ignore`, perché Pylance non vede il `sys.path` che lo script aggiunge e li segnalerebbe come mancanti.

Provato sul catalogo `50ace13fc9b2`: i risultati coincidono con quelli del 10/12 (voce 42 del vecchio log). La coppia più vicina è `mind_bending` / `thought_provoking` con 0.444, e nessuna supera 0.8.

**Core, `routers/recommend.py`**: il commento sopra `_exclude_ids` citava ancora la vecchia casella "Include movies in my watchlist". Ora parla dell'interruttore "Hide movies already in my watchlist", acceso di default (`include_watchlist` assente). Il codice non cambia.

### 10. Prova in Docker: Core e AI funzionano insieme

Non è una modifica al codice, ma la prima volta che l'AI Service gira in Docker. Con `docker compose up --build` dalla cartella principale (prima build circa 15 minuti, quasi tutti per scaricare PyTorch e il modello; le successive usano la cache):
- l'AI carica il catalogo `50ace13fc9b2` e il modello in circa 4 s, senza rete (`HF_HUB_OFFLINE=1`), con l'utente `app` e Python 3.12 dell'immagine;
- tutti e due i container risultano `healthy` in `docker compose ps`;
- il Core raggiunge l'AI con `http://ai:8001` sulla rete interna del compose: "What do you like?" con Interstellar dà i 100 consigli del "Load more", e "Feeling lucky" con risposte strette dà 20 film nelle due sezioni, esatti e allentati.

### 11. Log senza le chiamate riuscite a `/health`

**Problema**: in Docker l'healthcheck chiama `/health` di ogni servizio ogni 30 secondi, e uvicorn scriveva una riga per ogni chiamata. Le righe utili (richieste vere, errori, avvio) sparivano in mezzo a centinaia di `GET /health 200 OK`.

**Cosa cambia** (`core/app/main.py` e `ai-service/app/main.py`, stesso codice): un filtro `HideHealthChecks` sul logger `uvicorn.access` scarta solo le righe di `/health` con risposta 200. Un `/health` che fallisce resta nel log, così l'anomalia si vede, e tutte le altre richieste compaiono come prima. Lo stato dei servizi si controlla con `docker compose ps`, che scrive `(healthy)` o `(unhealthy)` in base proprio a quelle chiamate; per il dettaglio degli ultimi controlli c'è `docker inspect`.

5 test nuovi per servizio (`tests/test_health_log.py`): healthcheck riuscito nascosto, fallito tenuto, altre richieste tenute, righe diverse tenute, filtro attivo sul logger di uvicorn. Core 165 test, AI 109. Provato anche in Docker: nessuna riga `GET /health` e tutti e due i servizi `healthy`.

### 12. Tolto l'healthcheck dal Dockerfile dell'AI

**Problema**: l'healthcheck era scritto due volte, nel `Dockerfile` dell'AI (ogni 15 s) e nel `docker-compose.yml` (ogni 30 s). Valeva quello del compose, ma due definizioni diverse confondono.

**Cosa cambia**: in `ai-service/Dockerfile` l'istruzione `HEALTHCHECK` è tolta; resta solo quella del `docker-compose.yml`, come per il Core.

### 13. Commit e piccole aggiunte al contratto

Le voci 1-12 sono su GitHub in tre commit: `3aab822` per l'AI Service (con `scripts/check_tones.py`), `cb643fb` per il Core, `626ae68` per il contratto e questo log.

Dopo, nel contratto, due aggiunte di solo testo. Nel §5, "Come verificarle", c'è ora un paragrafo che rimanda a `scripts/check_tones.py` (voce 9), con il comando per lanciarlo. Nel §7, "Test dell'AI Service", è spiegato che pytest e `httpx2` stanno in `requirements-dev.txt` (voce 7) e come si lanciano i test.

## 17/12/2026

### 14. `similar` ordina anche per generi e voto

> **Per Pansini e Rossi**: questa modifica cambia il cuore della vostra `SimilarMovieStrategy`. Leggete il §4 del contratto ("`similar`") e questa voce: all'esame dovete saper spiegare la formula e perché è fatta così (riassunto in fondo alla voce). Non dovete fare niente nel codice e il catalogo non va rigenerato.

**Approvazione**: la modifica è stata proposta al gruppo sul branch `similar-generi`, con un documento che confrontava la nuova soluzione e quella semplice (pro, contro e lavoro in più). Con l'ok dei colleghi è entrata in `main` il 20/12/2026 (commit `6115709`); il branch è stato poi cancellato.

**Problema**: con la sola cosine similarity i consigli mescolavano l'argomento con il registro del film e si facevano ingannare dalle parole del titolo, che sta nel testo degli embedding. Interstellar dava cartoni a tema spazio (*Escape from Planet Earth* al 3° posto), Toy Story dava horror con giocattoli (*Child's Play 2*, *Funny Games*), Monster House dava *Nightmare on Elm Street*, Water dava *Lady in the Water*, *Dark Water* e *Open Water*, The Running Man dava *Runner Runner* al primo posto, The Imitation Game dava *Spy Kids 3-D: Game Over*.

**Prove**: per scegliere abbiamo scritto `scripts/check_similar.py`, che misura i primi 20 consigli di **tutti** i 4743 film e stampa un campione di 45 film da leggere a mano (i casi sopra più, per ogni genere, il film più votato e uno con i voti nella media del genere). Abbiamo provato o discusso e poi scartato:
- **togliere il titolo dagli embedding**: corregge le trappole del titolo, ma rovina altri film (Forrest Gump → *Rambo*, Monster House → *Freddy*) e obbliga a rigenerare il catalogo;
- **ordinare con il voto ma mostrare la percentuale senza voto**: le percentuali comparivano fuori ordine in tutti i film;
- **usare il voto solo per gli spareggi sulla percentuale arrotondata**: il voto non servirebbe quasi mai;
- **due ordinamenti a scelta dell'utente** (per somiglianza pura o con i generi): l'obiettivo è una sola lista, quella dei film più simili; con due l'utente dovrebbe chiedersi quale sia quella giusta e la percentuale avrebbe due significati;
- **riordino nel Core**: il Core mostrerebbe percentuali calcolate da sé, mentre calcolare i consigli è compito dell'AI;
- **riordinare tutto il catalogo invece dei 100 più simili**: entrano film con gli stessi generi ma lontani per argomento (Toy Story → *Doug's 1st Movie*, *The Simpsons Movie*, con una somiglianza del 34-38%);
- **niente generi per i film con un genere solo**: peggiora proprio i film con un genere raro (*Capitalism: A Love Story*, documentario, tornava ad avere *The Wolf of Wall Street* e *American Psycho*) e i consigli con un genere estraneo risalivano dal 14% al 18%; il problema vero è un genere comune come Drama, e lo risolve già il peso g;
- **Jaccard pesato con la rarità dei generi**: misure quasi uguali al Jaccard semplice, anzi un po' peggiori (15,4% contro 14,1% di consigli con un genere estraneo); la rarità serve invece a decidere g;
- **toni del quiz** dentro `similar`: i punteggi dei toni vengono dagli stessi embedding, quindi non aggiungono informazioni; da soli davano liste quasi uguali a prima (Toy Story ridava *Funny Games*);
- **anni** del film: dicono poco sulla somiglianza (per Interstellar, *2001: Odissea nello spazio* del 1968 è un ottimo consiglio);
- **diversificazione** dei risultati (MMR): risolve un altro problema (i sette Batman per The Dark Knight) e va contro l'obiettivo dei film più simili.

Leggendo a mano il campione di 45 film, la versione con i soli generi (senza voto) migliorava circa 25 film, ne lasciava circa 15 quasi uguali e ne peggiorava un po' 3 (*Super Size Me*, Forrest Gump, Inception). Il voto, confrontato con quella versione, aiuta quasi sempre: per Inception *Memento* torna al 4° posto, per Forrest Gump *The Notebook* passa primo. Restano due piccoli scivoloni: *Super Size Me*, e *Sharknado*, dove entrano horror famosi che non parlano di squali.

**Cosa cambia**: un solo ordinamento, nella stessa `SimilarMovieStrategy` (stesso `mode`, niente strategia nuova, Registry e Core invariati). Due passi:
1. si tolgono il film scelto e gli `exclude_ids` e si prendono i **100 film più simili per descrizione** (cosine), a parità di somiglianza prima i più votati, poi l'id più basso;
2. si riordinano con `score = (1 − g − 0,10) × cosine + g × generi in comune + 0,10 × voto`, dove i **generi in comune** sono l'indice di Jaccard, **g** (da 0 a 0,30) cresce con la rarità dei generi del film scelto (un Western dice molto, un Drama poco) e il **voto** è corretto come fa IMDb con 50 voti verso la media del catalogo, poi riportato da 0 a 1.

La formula completa, con gli esempi del peso dei generi, è nel §4 del contratto. La percentuale mostrata nel sito è questo `score`, quindi i risultati sono sempre in ordine di percentuale. Il voto sposta lo `score` di circa 2 punti (9 volte su 10 meno di 4, al massimo circa 7).

**File**:
- **`ai-service/app/catalog.py`**: `vote_average` è tra le colonne obbligatorie (senza, il servizio non parte e l'errore la nomina) e c'è il nuovo campo `vote_averages`.
- **`ai-service/app/strategies/similar.py`**: riscritto. In cima le costanti commentate (`POOL` 100, `GENRES_MAX` 0,30, `RARE_SHARE` 0,05, `QUALITY` 0,10, `MIN_VOTES` 50), poi sei funzioni pubbliche (`genre_matrix`, `genre_weights`, `genre_overlap`, `corrected_votes`, `vote_quality`, `similar_score`) che usa anche lo script. Generi, pesi e voti si calcolano una volta in `__init__`, all'avvio (circa 1 ms); ogni richiesta prende circa 1 ms. L'ordine finale resta quello di `rank()` di `base.py`. Il commento sulla cosine similarity del vector space model è rimasto, riscritto come commento normale.
- **`ai-service/tests/helpers.py`**: la colonna `voto` nel mini catalogo. I tre gemelli 115-117 hanno lo stesso voto, 7,0, sopra la media, così il 117 con più voti resta primo anche con il voto corretto.
- **`ai-service/tests/test_catalog.py`**: voto letto, voto mancante uguale a 0, colonna `vote_average` mancante.
- **`ai-service/tests/test_similar.py`**: riscritto, 18 test. Lo score atteso è ricalcolato a mano nel test con i numeri del contratto, senza usare il codice del servizio. Test nuovi: film fuori dai 100 mai restituito (con `POOL` abbassato nel test), `exclude_ids` tolti prima di scegliere i 100, spareggi nella scelta dei 100, i generi in comune che fanno salire un film, i generi rari che pesano di più, il voto corretto con pochi voti, il voto da 0 a 1. Per controprova abbiamo rotto apposta `similar.py` in cinque modi (senza voto, senza gruppo, spareggio invertito, voto non corretto, peso senza tetto): ogni volta almeno un test fallisce.
- **`scripts/check_similar.py`** (nuovo): confronta i consigli di prima (sola cosine) con quelli del servizio, chiamando `SimilarMovieStrategy` per ogni film, quindi misura esattamente ciò che si vede nel sito. Si lancia dalla cartella principale con il Python dell'AI: `ai-service\.venv\Scripts\python scripts\check_similar.py --out prova_similar.txt`, oppure con `--movie <id>` per singoli film. Ci mette circa 40 secondi.
- **`docs/ai-contract.md`**: riga dello `score` nel §3, `similar` nel §4, colonne lette dall'AI nel §6, test di `similar` nel §7, nuova sottosezione nel §8.

**Numeri** (primi 20 consigli di tutti i 4743 film, prima → dopo):

| misura | prima | dopo |
|---|---|---|
| consigli con un genere di registro (Animation, Family, Comedy, Horror, Documentary) che il film scelto non ha | 28,0% | 13,2% |
| consigli senza nessun genere in comune | 21,7% | 3,4% |
| somiglianza media di descrizione | 48,7% | 46,5% |
| voto corretto medio dei consigli | 6,44 | 6,63 |
| consigli che c'erano già prima | | 69,1% |

Qualche esempio dei primi posti dopo la modifica. Interstellar: *The Martian*, *A.I.*, *Close Encounters of the Third Kind*. Toy Story: *Toy Story 2* e *3*, *The Lego Movie*, *A Christmas Story*. Water: *The Painted Veil*, *Water for Elephants*. The Running Man: *Death Race 2000*, *Death Race*, *The Matrix*. The Imitation Game: *U-571*, *Schindler's List*.

**Limite noto**: dove il catalogo non ha buoni vicini anche i consigli migliori restano lontani. Per Garfield, dopo il seguito, tutti gli altri film hanno una cosine tra 0,35 e 0,45; con il "Load more" compare *Batman* (1966), la versione comica con Adam West (Family|Comedy, keyword "black cat"), che prima era al 5° posto e ora è al 22°.

Test verdi: AI 120 (erano 109), Core 165 senza toccarli. Provato anche nel sito.

**Come spiegarlo all'esame**, in breve:
- gli embedding rappresentano la descrizione di ogni film e la cosine misura quanto due descrizioni si somigliano;
- si lavora in due passi: prima i 100 più simili per descrizione, così l'argomento non si perde, poi un riordino con generi e voto;
- i generi rari contano di più perché dicono di più sul film (un Western è quasi sempre un Western, un Drama può essere qualsiasi cosa); il peso si calcola dal catalogo, come l'IDF;
- il voto è corretto come fa IMDb, perché pochi voti non sono affidabili; nel punteggio conta solo il 10%, quindi in pratica decide tra film quasi ugualmente simili;
- i numeri sono stati scelti misurando su tutto il catalogo con `check_similar.py`, non a occhio;
- l'architettura non è cambiata: grazie alla Strategy è cambiata solo una classe, e né l'endpoint né il Core se ne sono accorti;
- sviluppo futuro: usare i dati degli utenti (filtraggio collaborativo, ad esempio con MovieLens), oppure un catalogo TMDB più grande, che le formule gestiscono da sole perché calcolano tutto dal catalogo.

## 20/12/2026

### 15. `core/.env.example` e una riga in meno nel `.dockerignore` dell'AI

- **`core/.env.example`** (nuovo): il modello delle impostazioni del Core, da copiare in `core/.env`. Ha gli stessi nomi del `.env` (`SECRET_KEY`, `COOKIE_SECURE`, `TMDB_TOKEN`, più `AI_SERVICE_URL` commentato perché facoltativo), con i valori segreti vuoti e il comando per generare la `SECRET_KEY`. Il `.gitignore` esclude solo il file che si chiama esattamente `.env`, quindi questo va su git. Lo citerà il README.
- **`ai-service/.dockerignore`**: tolta la riga `README.md`, rimasta da quando c'era il README dell'AI (voce 1).

## 21/12/2026

### 16. L'AI Service in Docker usa Python 3.14, come il Core

**Problema**: il Dockerfile dell'AI partiva da `python:3.12-slim`, quello del Core da `python:3.14-slim`, e i venv in locale di tutti e due i servizi sono già sulla 3.14. Il motivo della 3.12 non era scritto da nessuna parte: probabilmente prudenza, perché un tempo PyTorch arrivava in ritardo sulle versioni nuove di Python. Oggi `torch==2.9.1` funziona anche con la 3.14, come mostravano già i test e gli script con il modello vero nel venv dell'AI.

- **`ai-service/Dockerfile`**: `FROM python:3.14-slim`.

Prova in Docker: l'immagine si ricostruisce senza errori (PyTorch, sentence-transformers e il modello si installano come prima), nel container c'è Python 3.14.11, l'AI carica il catalogo `50ace13fc9b2` e il modello in 3,6 s, `/health` risponde `ok`, e "similar" dà gli stessi consigli di prima (per Interstellar *The Martian*, *A.I.*, *Close Encounters of the Third Kind*). Provati anche "similar" e quiz dal sito. Quello che dice la voce 10 sulla 3.12 riguarda la prova del 16/12.

### 17. Nel quiz il bollino dice "mood", con le maschere del teatro

**Problema**: nel quiz la percentuale misura solo quanto il film è vicino al tono scelto. Generi, anni e durata sono filtri e non entrano nello score (contratto, §4). Il bollino però diceva "% match", come in "similar", e faceva pensare a "quanto il film rispetta le mie risposte": un film esatto con "49% match" sembrava un consiglio scarso.

Abbiamo valutato di aggiungere allo score un punteggio per i filtri rispettati, senza cambiare la classifica, e l'abbiamo scartato. Tra gli esatti tutti i film avrebbero lo stesso bonus, quindi i numeri salirebbero senza dire niente di più; il peso del bonus sarebbe inventato; e per gli allentati quello che non rispettano lo dicono già la sezione "Expanding your search a bit" e le pillole dei filtri allargati. Abbiamo cambiato la parola, non il numero.

- **`core/app/templates/partials/movie_card.html`**: con la nuova variabile facoltativa `mood` il bollino diventa "49% mood", con l'icona delle maschere e la spiegazione al passaggio del mouse ("Mood match: how close this movie is to the mood you picked"). Senza `mood` resta "49% match".
- **`core/app/templates/feeling_lucky.html`**: passa `mood = true` ai film esatti e a quelli allentati. Nel benvenuto del quiz l'argomento "Mood" ha le maschere al posto della luna, che resta solo nelle statistiche ("About 3 evenings to go"), così nel sito ogni icona ha un solo significato.
- **`core/app/templates/partials/icons.html`**: nuova icona `masks` (commedia e tragedia), nello stesso stile delle altre.
- **`core/app/templates/partials/recommendations.html`**: commento con la variabile `mood`, che passa alle schede.
- **`core/app/static/css/card.css`**: le maschere nel bollino sono un po' più piccole (14 px) delle altre icone.
- **`core/tests/test_recommend.py`**: nei test del quiz "% match" diventa "% mood", e si controlla che nel quiz non compaia "% match" e in "similar" non compaia "% mood".

Contratto, AI e classifica non cambiano. Test del Core: 165, tutti verdi.

**Limite noto (sviluppo futuro)**: il tono misura l'argomento ma non il registro, come "similar" prima della voce 14. Con Dark & gritty, Mystery o Adventure, dal 1980 e al massimo 95 minuti, al secondo posto esce *The Book of Life*, un cartone per famiglie che parla di morte (keyword "afterlife", "day of the dead"). È un caso isolato: dei 257 film esatti 117 sono Animation o Family, ma nei primi 20 entra solo lui, e con il solo tono "dark" è 65° su 4743 e l'unico film per famiglie nei primi 100. Un'idea per il futuro è penalizzare i generi di registro (Animation, Family) per i toni cupi come "dark" e "tense", rimisurando tutti i 12 toni come fatto per "similar".

### 18. Contratto nella sua forma finale

Prima di aggiornare il documento di progetto abbiamo confrontato i due log con il contratto. Le modifiche che toccano lo scambio tra Core e AI c'erano già tutte; mancavano solo alcune frasi rimaste indietro rispetto al codice. Solo testo in `docs/ai-contract.md`, nessun cambiamento a cosa devono fare i due servizi:
- **§1**: dove l'AI trova il catalogo (`CATALOG_DIR`, in Docker `/data/catalog`, altrimenti `dataset/catalog` della cartella principale, voce 2) e il messaggio "AI non disponibile" scritto per intero, come nel sito.
- **§3**: lo `score` si mostra come "% match" in `similar` e "% mood" in `quiz`, con il motivo (nel quiz conta solo il tono, voce 17). L'esempio di `applied` parlava ancora della vecchia frase "We widened the years to 1980–2020": ora dice che il Core mostra i filtri allargati come pillole in decenni (voce 25 del vecchio log e voce 5 di questo).
- **§5**: il titolo "Proposta iniziale da provare" diventa "Frasi in uso", con la verifica del 16/12 fatta con `check_tones.py` (voce 9).
- **§7, Core**: nome e comando di `scripts/fake_ai.py` (voce 24 del vecchio log) e la percentuale nelle due pagine ("% match" e "% mood").
- **§7, struttura del codice**: descritto `main.py` com'è davvero (voce 3). Le strategie si creano in `create_app`, nel `lifespan`, e stanno in `app.state.strategies`; la route è `recommend(body, request)`. Aggiunte `MovieNotFoundError` e `UnknownGenreError`, che due `exception_handler` trasformano in 404 e 422. Il diagramma delle classi consegnato va ricontrollato nella revisione finale.
- **§7, test**: il Registry tra le cose provate (una strategia finta registrata solo nel `REGISTRY` risponde senza toccare l'endpoint) e il mini catalogo dei test descritto al presente, com'è fatto (30 film inventati, embedding a 4 dimensioni, codificatore finto, voce 7).

### 19. Documento di progetto, versione 5

Il documento di progetto (fuori dal repository, come le versioni precedenti) è passato alla versione 5, aggiornata con l'applicativo completo. È la base per scrivere la relazione finale, quindi descrive anche i dettagli. Rispetto alla versione 4:
- **1 e 1.2**: voto nei consigli di "Cosa ti piace?", "% mood" nel quiz, token di TMDB che resta sul server, il Backend for Frontend che decide etichette e "Load more", lo Strategy messo alla prova dal nuovo `similar` e dal test del Registry.
- **1.3**: nuovo **ADR-5**, "Ordinamento di "Cosa ti piace?" con generi e voto, dentro la stessa strategia", con contesto, alternative scartate e conseguenze misurate (voce 14).
- **2.1**: anche l'AI su `python:3.14-slim` (voce 16), `CATALOG_DIR`, avvio senza rete in 4-6 s, immagini da 0,5 e 2,2 GB, RAM a riposo misurata il 21/12 (circa 100 MB il Core, 500 MB l'AI), healthcheck solo nel compose e log senza `/health` (voci 11 e 12), `core/.env.example` (voce 15).
- **2.2**: CSS e JS con il parametro di versione (voce 31 del vecchio log), 165 test.
- **2.3**: riscritta in buona parte. Route sincrone, calcoli all'avvio, formula di `similar`, toni verificati, errori con le due eccezioni, i 120 test dell'AI, l'organizzazione del codice, `check_tones.py` e `check_similar.py`, i limiti dichiarati (Garfield, *The Book of Life*) con gli sviluppi possibili. Tolto scikit-learn, che il codice non usa (lo installa solo sentence-transformers).
- **2.4 e 2.5**: come si rigenera il catalogo, il nuovo `similar` nel flusso "Cosa ti piace?", benvenuto del quiz, "% mood", interruttore e "Try different answers" anche nel quiz, frasi dei toni tarate. Corretto anche il testo degli embedding, che contiene pure titolo e regia.

**Verifica finale (21/12)**: rilette tutte le parti del codice (Core, interfaccia, AI, Docker, script, test) e ricontrollati a ritroso i dati del documento, ricalcolando i numeri dell'AI con `check_tones.py` e `check_similar.py`. Correzioni e aggiunte:
- **Garfield**: dopo il seguito gli altri film hanno una similarità tra 0,35 e 0,50, non 0,45 (Keanu 0,495, Catwoman 0,486). Corretto nella 2.3 e nel contratto (§7, Word rigenerato); la voce 14 resta com'era.
- **Core, dettagli**: ordinamento per anno nei due versi, i due consigli di "cosa vedere dopo" (voto più alto e "Quick one for tonight"), temi (almeno 2 film, 5 barre e fino a 15 pillole), soglia di 0,3 del voto medio, definizione della "gemma nascosta", "Show another"; locandine `w342` e `original`, chieste solo per i film del catalogo; correzione dei refusi da 4 lettere con somiglianza 0,75; ID sconosciuti dall'AI saltati (ADR-2); avvio del Core (tabelle e catalogo); utente già connesso dopo la registrazione.
- **Interfaccia (2.2)**: tre voci nuove. "Interfaccia" (home, header e menu del profilo, scheda del film, ricerca anche da tastiera, dettagli della watchlist), "Adattamento, animazioni e accessibilità" (telefono, effetti solo con il mouse, View Transitions, "riduci movimento", lettori di schermo, focus) e "Identità grafica" (quattro colori, logo, favicon, motto, icone). Rilette poi nel codice: le notifiche hanno una striscia colorata (verde per aggiunto o visto, arancio negli altri casi), il visore mostra la locandina sfocata finché non arriva quella grande, "Clear filters" tiene anche il film scelto. Nel flusso del quiz (2.5) il riepilogo "Ready for your movie night?", la matita e "Done", "Next" solo dopo il tono.
- **AI, dettagli (2.3 e 2.5)**: il modello si legge da `meta.json` (stesso modello per film e toni, il servizio non parte se le dimensioni non coincidono); catalogo vuoto, embedding normalizzati all'avvio con un avviso, riepilogo del catalogo nel log; punteggio arrotondato a 3 decimali e 0 se negativo; in `similar` i campi del quiz sono ignorati, nel quiz i generi ripetuti contano una volta; i film esclusi si tolgono prima di contare e allentare.
- **Infrastruttura, script e test (2.1, 2.2, 2.3, 2.4)**: volume `cinematch-data`, `HF_HUB_OFFLINE`, librerie installate prima del codice, cosa lasciano fuori i `.dockerignore`, margine di 10 s del Core e healthcheck in Python (niente curl nelle immagini slim), Core senza `depends_on`; nuovo paragrafo su come rigenerare il catalogo da zero (CSV di TMDB 5000 da scaricare, `--catalog-only`, contenuto di `meta.json`); dettagli di `seed_watchlist.py`, `fake_ai.py` e `check_similar.py`; test del filtro dei log, della versione di CSS e JS e di `CATALOG_DIR`, database temporaneo nei test del Core. Il documento passa da 158 a 162 paragrafi.

### 20. `check_similar.py`: corretta la misura "uguali a oggi"

**Problema**: la colonna "uguali a oggi" (quanti dei primi 20 consigli c'erano già prima della voce 14) era calcolata male. Il confronto tra le due liste non avveniva film per film, per un errore di indici in NumPy. Lo si vedeva dalla riga "oggi", che confronta la versione con sé stessa: doveva dare 100% e dava 72,9%. Anche il 69,1% della tabella della voce 14 era quindi sbagliato. Ce ne siamo accorti controllando il documento sulla validazione, che riportava quel numero.

**Cosa cambia**: in `scripts/check_similar.py` il confronto ora prende, per ogni film, i consigli di oggi e quelli della versione e controlla quali compaiono in entrambe le liste. Rilanciato sul catalogo `50ace13fc9b2`: la riga "oggi" dà 100%, la versione finale **53,0%**. Quindi circa metà dei primi 20 consigli è cambiata, non un terzo; nei primi 10 ne resta il 47,5%. Le altre misure (somiglianza, generi di registro, nessun genere in comune, voto, voti) non cambiano. La voce 14 resta com'era; il 69,1% non compare nel contratto né nel documento di progetto v5.

### 21. Nuovo `scripts/check_latency.py`: tempi di risposta dei consigli

**Problema**: l'obiettivo dei 300 ms (documento di progetto e contratto, §1) non aveva ancora una misura ripetibile. La prima misura del documento sulla validazione era fatta a mano, con il cronometro di PowerShell, su 10 richieste e un solo film.

**Cosa cambia**: lo script misura i tempi su tre livelli, con le stesse richieste che manda il Core (limit 100, nessun film escluso):
- **A, calcolo**: solo `recommend()` della strategia, sul catalogo vero e con il modello vero per i toni;
- **B, AI**: `POST /recommend` all'AI accesa, cioè la definizione dei 300 ms;
- **C, Core**: la pagina completa (`/similar?movie=...&find=true` e `/feeling-lucky?...`), senza le locandine, che il browser chiede dopo.

Per ogni modalità fa 20 richieste di riscaldamento e ne misura 200: in `similar` su film scelti a caso con un seme fisso, nel quiz a rotazione sui 12 toni, metà con il solo tono e metà con generi, decenni e durata. Stampa media, mediana, P95, P99, minimo, massimo, quota sotto i 300 ms ed errori, più data, commit e versione del catalogo. Confronta anche il P99 dell'AI con il timeout di lettura del Core, letto da `core/app/routers/recommend.py`. Con `--concurrency N` rifà B e C con N client in parallelo e misura anche le richieste al secondo. Un livello spento viene saltato. Usa solo la libreria standard per l'HTTP e si lancia con il Python dell'AI:

```powershell
ai-service\.venv\Scripts\python scripts\check_latency.py --out latenze.txt
```

**Da sapere**: gli indirizzi predefiniti sono `127.0.0.1` e non `localhost`. Su Windows `localhost` prova prima l'IPv6, e la porta dell'AI è aperta solo in IPv4 (`127.0.0.1:8001` nel compose): ogni connessione nuova aspettava circa 2 s prima di ripiegare. Ce ne siamo accorti nella prova in parallelo, dove la prima richiesta di ogni client durava 2,1 s. Per lo stesso motivo ogni client apre la connessione con un `/health` non misurato prima delle misure. Il Core non ha questo problema: dentro Compose chiama l'AI con il nome del servizio.

### 22. Test di sicurezza del Core: `core/tests/test_security.py`

**Problema**: alcune protezioni del Core non avevano un test. Il cookie di sessione `SameSite=lax` (la difesa dal CSRF), l'hash bcrypt nel database, le azioni che accettano solo POST, l'obbligo della `SECRET_KEY`, la separazione tra le watchlist di utenti diversi e l'escape del testo nelle pagine funzionavano, ma lo si vedeva solo leggendo il codice. Ce ne siamo accorti nella validazione, facendo l'elenco delle misure di sicurezza con il test che copre ciascuna.

**Cosa cambia**: un file nuovo con 10 test (6 funzioni, due con più casi):
- il cookie di sessione ha `SameSite=lax` e `HttpOnly`, e in locale non ha `Secure` (si attiva con `COOKIE_SECURE=true`);
- nel database c'è solo l'hash bcrypt (`$2b$…`), mai la password;
- `GET` su `/watchlist/add`, `/watchlist/remove`, `/watchlist/watched` e `/logout` risponde 405;
- alice e bob vedono solo la propria watchlist, e un "togli" di bob non tocca quella di alice;
- un `<script>` passato nell'indirizzo (`next_url` del login) arriva nella pagina come testo (`&lt;script&gt;`);
- senza `SECRET_KEY`, o con una chiave sotto i 32 caratteri, il Core non parte. Questo test usa un processo a parte che ignora il `.env`, perché la configurazione si legge una volta sola all'import.

Per controprova abbiamo spento l'autoescape dei template e messo il cookie a `SameSite=none` (solo in memoria, senza toccare i file): ogni volta il test corrispondente fallisce. Il codice dell'app non cambia.

Test verdi: Core 175 (erano 165), AI 120.
