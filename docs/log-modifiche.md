# Log delle modifiche dopo l'integrazione dell'AI Service

Elenco delle modifiche fatte dopo il pull dei vostri commit (fino a `ce3fb28`), in ordine. Per ognuna c'è cosa cambia e cosa serve fare dalla vostra parte.

## In breve: cosa serve dall'AI Service

1. **File mancanti nel repository**: il README li cita, ma su git non ci sono, quindi il servizio non si avvia (`uvicorn app.main:app` fallisce). Probabilmente non sono mai stati aggiunti con `git add`:
   - `ai-service/app/main.py` (route `/health` e `/recommend`, avvio, errori 404/422), da scrivere con i nomi del contratto (§7, "Struttura del codice", voce 39);
   - ~~`ai-service/app/strategies/__init__.py` (il Registry delle strategie)~~: creato con i nomi del §7 (voce 40);
   - `ai-service/tests/` e `ai-service/requirements-dev.txt` (i test chiesti dal contratto, §7);
   - `scripts/check_tones.py`.
2. **Quiz con esatti e allentati** (voci 1 e 2): tenere da parte gli esatti prima di allentare, ordinare i due gruppi separatamente, riempire `exact_count` (il campo c'è già, voce 41); `limit` vale solo se non si allenta niente, altrimenti al massimo 20 film.
3. ~~**Toni** (voci 3 e 12)~~: i 5 toni mancanti sono in `tones.py` e verificati, con `thought_provoking` già rivisto (voce 42).
4. **Catalogo** (voce 4): dopo il pull rigenerarlo completo, versione `50ace13fc9b2`.
5. **Differenze dal contratto trovate nel codice attuale**:
   - ~~**404 per un film inesistente**~~: `similar.py` ora alza `MovieNotFoundError`, a `main.py` resta da trasformarla in 404 (voce 41);
   - **422 per un genere che non esiste**: `schemas.py` non controlla i generi, e `quiz.py` scarta in silenzio quelli sconosciuti;
   - ~~`similar.py` riscrive la logica di `excluded_mask`~~: ora la usa (voce 41);
   - versioni: l'AI usa pandas 3.0.6, il Core 3.1.1. Conviene allinearle.
6. **Docker** (voce 10): il servizio `ai` ora è nel `docker-compose.yml` della cartella principale; quello in `ai-service/` è stato tolto.

Lato Core non serve altro per partire: quando `main.py` c'è, il Core lo trova su `http://localhost:8001` in locale e su `http://ai:8001` in Docker.

## 05/12/2026

### 1. Contratto (`docs/ai-contract.md`): quiz con film esatti e allentati

**Problema**: ordinando tutti i candidati insieme per tono, un film trovato solo dopo aver allentato i filtri poteva finire sopra un film che rispetta tutte le risposte dell'utente.

**Cosa cambia** (§4, "Come funziona"):
1. Si applicano i filtri e `exclude_ids`: restano i film **esatti**.
2. Se gli esatti sono 20 o più, non si allenta niente: si ordinano per tono e si restituiscono i primi `limit`.
3. Se sono meno di 20, si mettono da parte e si allenta un filtro alla volta, come prima, finché non si arriva a 20. I film in più sono gli **allentati**.
4. Esatti e allentati si ordinano **separatamente**: nella risposta vengono prima tutti gli esatti, poi gli allentati, fino a 20 in tutto. I due gruppi non si mescolano mai.

**Nuovo campo nella risposta**: `exact_count`, quanti tra i primi film di `results` sono esatti. Se non si è allentato niente vale quanto la lunghezza di `results`. In `similar` vale `null`.

**Da fare nell'AI**: `quiz.py` (tenere da parte gli esatti prima di allentare, ordinare i due gruppi separatamente), `schemas.py` (`exact_count` nella risposta), i test.

### 2. Contratto: "Load more" e `limit`

- In `similar` non cambia niente: `limit` da 1 a 100, il Core chiede 100 per il "Load more".
- In `quiz`, `limit` vale **solo se non si allenta niente** (passo 2). Se si allenta, la risposta ha al massimo 20 film, perché dopo i primi 20 si scenderebbe solo verso film sempre più lontani dalle risposte.
- Il Core chiede sempre `limit: 100` e mostra il "Load more" nel quiz solo se `relaxed_filters` è vuoto. Sotto i risultati del quiz c'è sempre "Try different answers", che riapre il form con le risposte già compilate.

**Da fare nell'AI**: in `quiz.py`, usare `limit` quando non si allenta niente e fermarsi a 20 quando si allenta.

### 3. Contratto: tre toni nuovi (§5)

Ai 7 toni del contratto (`light`, `tense`, `emotional`, `romantic`, `epic`, `mind_bending`, `scary`) se ne aggiungono 3, presi in parte dalla vostra proposta nel form:

| Chiave | Etichetta nel form |
|---|---|
| `dark` | Dark & gritty |
| `thought_provoking` | Thought-provoking |
| `inspiring` | Inspiring |

`adrenaline` e `feel_good` non sono stati aggiunti perché si sovrappongono a `tense` e `light`. Le frasi proposte sono nel §5 del contratto, con keywords verificate sul catalogo (ognuna compare in almeno 10 film).

**Da fare nell'AI**: aggiungere le 3 frasi in `tones.py` e verificarle come dice il contratto ("Come verificarle"): i primi 15 film per tono controllati a occhio e la similarità tra toni sotto 0.8. Attenzione in particolare a `thought_provoking`, che ha keywords meno frequenti e rischia di finire vicino a `emotional`.

### 4. Catalogo: tolte le keywords che non descrivono il film

**Problema**: keywords come `woman director` (321 film), `independent film` (314), `duringcreditsstinger` (307) e `based on novel` (197) finivano negli embedding di centinaia di film diversi e li avvicinavano senza motivo (era il §8 del contratto, "Miglioramenti possibili").

**Cosa cambia** in `scripts/build_catalog.py`:
- nuova costante `NOISE_KEYWORDS`, con le keywords che parlano di come è fatto il film (produzione, fonte) e non di cosa racconta: `woman director`, `independent film`, `duringcreditsstinger`, `aftercreditsstinger`, `3d`, `imax`, `cgi`, `sequel`, `prequel`, `remake`, `reboot`, `spin off`, `number in title`, `no opening credits`, `cult film` e tutte le `based on ...` sulla fonte (novel, comic book, tv series, play, video game, ecc.);
- nuova funzione `clean_keywords`, usata per la colonna `keywords` del CSV;
- tenute apposta perché descrivono il contenuto o lo stile: `based on true story`, `found footage`, `film noir`, `black and white`, `marvel comic`, `dc comics`.

Le keywords sono tolte dal CSV e non solo dal testo degli embedding, quindi la versione del catalogo è cambiata: da `1cbe923bdda3` a **`50ace13fc9b2`**. Film e ID sono gli stessi (4743), quindi le watchlist salvate non cambiano. Il §8 del contratto è aggiornato.

**Da fare**: dopo il pull, **rigenerare il catalogo completo** dalla cartella principale:
```
ai-service\.venv\Scripts\python scripts\build_catalog.py
```
(con l'ambiente creato in `ai-service/.venv` e `pip install -r requirements.txt`, come nel README dell'AI). Alla fine deve stampare `Catalogo: 4743 film, versione 50ace13fc9b2, dim embedding: 384`.

### 5. Core: messaggio "AI non disponibile" e test

- `core/app/routers/recommend.py`: il messaggio d'errore era in italiano, mentre il sito è in inglese. Ora usa il testo del contratto (§1): "Recommendations are unavailable right now. Please try again in a moment.".
- `core/tests/test_recommend.py`: i test del timeout e dell'errore controllano il nuovo testo. Il test del timeout prima falliva.
- `core/tests/test_movies.py`: tolto `test_feeling_lucky_placeholder`, che controllava il vecchio "Coming soon". La pagina del form è già coperta da `test_feeling_lucky_get_form_renders`.

Risultato: 115 test del Core, tutti verdi.

### 6. Core: pulizia del client verso l'AI

- `core/app/config.py`: nuova impostazione `AI_SERVICE_URL` (default `http://localhost:8001`, in Docker `http://ai:8001`), insieme alle altre impostazioni del Core. Prima era letta dentro il router.
- `core/app/routers/recommend.py`:
  - timeout scritti come nel contratto: 1 s per la connessione, 2 s per la risposta;
  - gli errori di rete si raccolgono con `httpx.HTTPError` (timeout, connessione fallita, risposta con errore), più `ValueError` per una risposta che non è JSON;
  - `_hydrate_recommendations` accetta solo il formato del contratto (`movie_id` + `score`) e salta gli id che il Core non conosce;
  - tolti `_movie_id` (`get_movie` restituisce sempre un dizionario con l'`id`), `import os` e `from __future__`;
  - `_get_watchlist_ids` resta un segnaposto: si completa insieme alla casella "Include movies in my watchlist".

Il client resta asincrono (`httpx.AsyncClient`), come previsto dal contratto. 115 test verdi.

### 7. Script: messaggio di `build_catalog.py`

Rimesso il messaggio originale quando manca il dataset, con il nome esatto: "Scarica il dataset da Kaggle (TMDB 5000 Movie Dataset) e mettilo in dataset/.". La versione precedente aveva un "/" di troppo e non diceva dove trovarlo.

### 8. Core: i consigli usano le schede del sito

Le due pagine avevano schede scritte da zero (`<article class="movie-card">`), con le locandine su `/poster/{id}`, che non esiste (la route è `/api/poster/{id}`), e senza cuore.

- Nuovo `core/app/templates/partials/recommendations.html`: la lista dei consigli, usata da `/similar` e `/feeling-lucky`. Ogni consiglio è la scheda della watchlist (`partials/movie_card.html`), con dettagli, locandina, link a TMDB e cuore.
- `movie_card.html`: nuova variabile facoltativa `score`. Se c'è, accanto alla durata compare la percentuale ("73% match"). Stile in `card.css` (`.meta.match`).
- Cuore solo da loggati. Da non loggati compare "Log in to save these movies to your watchlist", e il login riporta alla stessa pagina con gli stessi consigli (l'AI è deterministica, basta lo stesso indirizzo).
- In `/similar` la scheda del film scelto resta senza cuore.
- `recommend.py`: nuova funzione `_saved_ids` (id dei film salvati, o `None` senza login), passata alle due pagine.
- `feeling_lucky.css`: tolti gli stili delle vecchie schede (`.movies-grid`, `.movie-card`, `.movie-info`, ...), che avrebbero cambiato l'aspetto delle schede del sito in quella pagina.
- `test_recommend.py`: due test nuovi, con e senza login.

117 test verdi.

### 9. Core: casella "Include movies in my watchlist" ed `exclude_ids`

Prima `exclude_ids` era sempre vuoto (`_get_watchlist_ids` era un segnaposto con un TODO).

- `recommend.py`: nuova funzione `_exclude_ids`. Da loggati manda all'AI gli id della watchlist, a meno che l'utente non spunti la casella. Senza login manda sempre `[]`. Tolto anche l'id del film scelto da `exclude_ids` in `similar`: lo toglie già l'AI (contratto §4).
- Nuovo parametro `include_watchlist` (spento di default) in `/similar` e `/feeling-lucky`, così il valore resta nell'indirizzo e il login riporta agli stessi consigli.
- `similar.html`: casella sotto il film scelto, solo da loggati. Al clic la pagina si ricarica con i nuovi consigli (senza JavaScript c'è il pulsante "Apply").
- `feeling_lucky.html`: casella dentro il form, solo da loggati (andrà nel riepilogo finale del nuovo form).
- `forms.css`: stile `.include-watchlist`.
- `test_recommend.py`: due test nuovi (`exclude_ids` con e senza casella, e senza login).

119 test verdi.

### 10. Docker: un solo `docker-compose.yml`

`ai-service/docker-compose.yml` conteneva anche il Core, ma con percorsi che non funzionavano da quella cartella (`./ai-service`, `./core`) e impostazioni diverse da quelle del Core (`.env` invece di `core/.env`, catalogo su `/data/catalog`, volume del database "da verificare"). È stato **cancellato**, e il servizio `ai` è stato aggiunto al `docker-compose.yml` della cartella principale:

- `ai`: build da `./ai-service`, porta 8001 visibile solo dal PC (`127.0.0.1`, per provare `/health` e `/docs`), catalogo montato in sola lettura su `/data/catalog`, healthcheck su `/health` con `start_period: 60s` (all'avvio carica il modello);
- `core`: invariato, più `AI_SERVICE_URL: http://ai:8001`. Niente `depends_on` sull'AI, come da contratto;
- tolto `restart: unless-stopped`, per coerenza con il Core.

`docker compose config` lo accetta. L'avvio completo (`docker compose up --build`) si potrà provare quando ci saranno `ai-service/app/main.py` e il Registry.

### 11. Core: nuovo form del quiz ("Feeling lucky")

Il form precedente era provvisorio: toni diversi da quelli del contratto (4 su 6 rifiutati dall'AI con 422), generi e anni scritti a mano, messaggio sui filtri allentati con le chiavi grezze ("runtime, years"), titolo dell'header sparito.

**Come funziona ora**:
- **5 passi, uno alla volta**: 1) tono (obbligatorio, 10 schede con le etichette del contratto); 2) generi (due menu, "First genre" e "Second genre", quindi al massimo 2 per costruzione); 3) anni per decenni ("From" manda il primo anno del decennio, "To" l'ultimo: 1990s = 1990 / 1999); 4) durata (Any, fino a 95 min, 2 h, 2 h 30); 5) riepilogo con domande, risposte e "Edit", più la casella della watchlist (solo da loggati).
- **Domande a caso**: ogni passo pesca una domanda da un pool di 10 (in `core/app/quiz.py`). Quelle del tono parlano di emozioni, quelle dei generi del tipo di storia e di mondo, così non si sovrappongono. Cambiano solo il testo: all'AI arrivano sempre gli stessi campi del contratto.
- **Generi e decenni presi dal catalogo** (`catalog_options` in `catalog.py`), come chiede il contratto (§6).
- **Controlli prima di chiamare l'AI** (`clean_answers`): generi del catalogo senza doppioni e al massimo 2, decenni invertiti scambiati, durata positiva. Senza tono, o con un tono sconosciuto, si resta sul form con un messaggio, senza chiamare l'AI (prima l'utente avrebbe visto un falso "AI non disponibile").
- **Risultati in due sezioni** con `exact_count`: "Matches all your answers" e poi "Expanding your search a bit", con una frase costruita da `relaxed_filters` e `applied` (es. "Only 7 movies matched all your answers, so we allowed movies up to 150 min and widened the years to 1980 – 2019."). Finché l'AI non manda `exact_count`, tutti i risultati stanno in un'unica lista.
- **Suggerimento sulla watchlist**: se i filtri sono stati allentati e la watchlist era esclusa, compare "Some movies that match all your answers may already be in your watchlist: include them", con il link agli stessi risultati più la watchlist.
- **Sopra i risultati** le risposte in breve con "Change"; **sotto** "Try different answers". Entrambi riaprono il form già compilato, sul riepilogo (`edit=true`), senza chiamare l'AI.
- **Senza JavaScript** i passi si vedono tutti insieme e il form funziona lo stesso.

**File**:
- nuovi: `core/app/quiz.py` (toni, durate, domande, pulizia delle risposte, testi), `core/app/static/js/quiz.js`, `core/tests/test_quiz.py`;
- riscritti: `core/app/templates/feeling_lucky.html`, `core/app/static/css/feeling_lucky.css` (con le variabili del sito al posto dei colori `--fl-*`);
- modificati: `recommend.py` (route `/feeling-lucky`), `catalog.py`, `partials/recommendations.html` (invito al login una volta sola), `base.html` (CSS e script del quiz caricati con gli altri), `test_recommend.py`.

Provato anche nel browser (passi, tono obbligatorio, Edit, invio). 127 test verdi.

**Da fare nell'AI**: niente di nuovo rispetto alle voci 1-3. Il Core manda le risposte già pulite: non arrivano più toni sconosciuti, più di 2 generi o anni invertiti.

### 12. Contratto: altri due toni (12 in tutto)

Con 10 toni la griglia del form restava con un buco; 12 si dividono bene in 4, 3 e 2 colonne (anche sul telefono). Aggiunti nel §5, con keywords verificate sul catalogo:

| Chiave | Etichetta nel form | Keywords principali (film nel catalogo) |
|---|---|---|
| `musical` | Music & dance | musical (104), music (45), dancing (26), dance (21), singer (16), concert (13) |
| `coming_of_age` | Growing up | teenager (99), high school (80), coming of age (34), summer (21), school (17) |

Nel Core sono già in `TONES` (`core/app/quiz.py`).

**Da fare nell'AI**: aggiungere le 2 frasi in `tones.py` e verificarle insieme alle altre tre nuove.

### 13. Core: `.pill-button` anche come `<button>`

In `base.css`, `.pill-button` ha ora `background: transparent` e `font-family: inherit`, così funziona anche su un `<button>` (prima solo su link e label). Tolta da `feeling_lucky.css` la regola che azzerava lo sfondo del pulsante "Back": era più forte di quella del passaggio del mouse, e il testo spariva.

### 14. Core: interruttore "Show movies from my watchlist"

La casella "Include movies in my watchlist" è diventata un interruttore **nei risultati** (non più nel form del quiz): l'opzione non è una risposta su che film si vuole, ma un modo di guardare i consigli, e ha senso deciderla quando li si ha davanti.

- Nuovo `core/app/templates/partials/watchlist_toggle.html`: un link alla stessa pagina con o senza `include_watchlist`, disegnato come uno switch (`role="switch"`). Solo da loggati, spento di default. Stile in `forms.css` (`.watchlist-toggle`, `.switch`).
- Quiz: l'interruttore sta sotto le risposte in breve; se è acceso resta acceso anche cambiando le risposte (campo nascosto nel form).
- `/similar`: l'interruttore sta sotto il film scelto, insieme ai consigli.
- Ogni clic rifà la stessa `POST /recommend` con `exclude_ids` diverso: per l'AI non cambia niente.

### 15. Core: `/similar` in tre momenti

Prima i consigli partivano appena si sceglieva un film, e premendo la X l'interruttore restava sulla pagina.

1. **Ricerca** (`/similar`): solo la barra di ricerca.
2. **Conferma** (`/similar?movie=id`): la scheda del film scelto e il pulsante "Find similar movies". L'AI **non** viene chiamata. La X toglie scheda e pulsante (`data-with-selected` in `search.js`).
3. **Consigli** (`/similar?movie=id&find=true`): il film è bloccato ("Because you like *titolo*", niente barra di ricerca), con "Choose another movie" per ricominciare, l'interruttore della watchlist e i consigli.

Il login riporta al momento 3 con gli stessi consigli, perché l'indirizzo contiene tutto. Inoltre `feeling_lucky.css` è stato rinominato **`recommend.css`**: contiene le due pagine dei consigli, come il router `recommend.py`.

128 test verdi.

### 16. Core: benvenuto e passaggi animati nel quiz

- Il quiz si apre su una **scheda di benvenuto** ("Feeling lucky?", con il dado della home) e il pulsante "Let's start"; il contatore "Question 1 of 4" parte dalla prima domanda.
- **Passaggio tra le domande**: il passo nuovo entra sfumando e scorrendo un poco, da destra andando avanti e da sinistra tornando indietro. Niente animazione per chi ha attivato "riduci movimento" nel sistema operativo.
- **"Next" ha lo stesso stile di "Back"** (bordo arancio che si riempie al passaggio del mouse); solo "Get recommendations" resta pieno.
- **Tono mancante**: al posto del fumetto del browser compare un messaggio nello stile degli errori del sito, "Pick a mood to continue.", che sparisce appena si sceglie un tono (il form ha `noValidate` solo con JavaScript; senza, resta il controllo del browser e quello del server).
- In `/similar`, premendo la X, "Find similar movies" sfuma insieme alla scheda invece di sparire di colpo.

File: `quiz.js` (riscritto), `feeling_lucky.html`, `recommend.css`, `search.js`. 128 test verdi.

### 17. Core: schede di tono e durata

- **12 toni su 4 colonne** (3 righe piene), 3 colonne sugli schermi medi e 2 sul telefono; righe tutte alte uguali.
- **Al passaggio del mouse** la scheda si solleva con un'ombra, come le schede della home.
- **Scheda scelta più evidente**: bordo arancio più spesso, titolo arancio e ✓ nell'angolo.
- **Durate a due righe**, come i toni: "Any length / No time limit", "Short / Up to 95 min", "Standard / Up to 2 hours", "Long / Up to 2h 30m" (`RUNTIME_OPTIONS` in `quiz.py` ora ha titolo e riga sotto). Nel riepilogo e sopra i risultati si vede la riga col numero ("Up to 2 hours").
- **Correzione**: lo stile della scheda scelta usava `:has(input:checked)`, che il browser non sempre aggiorna (cambiando durata, quella iniziale restava colorata). Ora la scheda è `input` + `.choice-body` e lo stile segue direttamente il radio (`input:checked + .choice-body`).

128 test verdi.

### 18. Core: un solo "Try different answers"

"Change" (accanto alle risposte) e "Try different answers" (in fondo alla lista) facevano la stessa cosa. Ne resta uno, "Try different answers", **in cima ai risultati su una riga sua**: sotto le risposte in breve e sopra l'interruttore della watchlist. Così si vede subito, anche sul telefono e anche quando la lista sarà lunga (Load more), e segue lo stesso ordine di `/similar` (film scelto, "Choose another movie", interruttore).

### 19. Core: generi e decenni uno dopo l'altro

- **Generi**: all'inizio si vede solo "First genre"; scelto un genere compare "Second genre (optional)", senza il genere già scelto. Se il primo torna su "Any genre" ("non mi interessa il genere"), il secondo si azzera e sparisce: si torna allo stato iniziale.
- **Decenni**: all'inizio si vede solo "From"; scelto un decennio compare "To", con solo quel decennio e quelli dopo, più "Any (up to today)". Se "From" torna su "Any decade", "To" si azzera.
- Sotto le due domande una riga di aiuto: "Optional: pick up to two genres, or skip." e "Optional: pick where to start, then where to stop."
- **Niente salti**: i due menu stanno in due colonne fisse, quindi il primo resta largo uguale quando il secondo compare o sparisce; il secondo entra sfumando e, quando sparisce, sfuma verso destra prima di sparire. Sul telefono i menu stanno uno sotto l'altro.
- Senza JavaScript si vedono entrambi i menu come prima; il server continua a togliere doppioni e a scambiare decenni invertiti (`clean_answers`).

File: `feeling_lucky.html`, `quiz.js` (`filterOptions`, `linkSelects`), `recommend.css`. 128 test verdi.

### 20. Core: riepilogo del quiz con la matita e "Done"

- Accanto a ogni risposta del riepilogo, al posto della scritta "Edit", c'è una **matita in un cerchio arancio** che si riempie al passaggio del mouse (nuova icona `edit` in `partials/icons.html`; il JavaScript la copia da un `<template>` nel form). Per i lettori di schermo il pulsante si chiama "Edit: *domanda*".
- **Da una matita si torna subito al riepilogo**: la domanda si apre con il solo pulsante "Done" (niente "Back"), che riporta al riepilogo. Valgono le stesse regole di "Next" (il tono resta obbligatorio). Arrivando alle domande nel modo normale, i pulsanti restano "Back" e "Next".

File: `icons.html`, `feeling_lucky.html`, `quiz.js`, `recommend.css`. 128 test verdi.

### 21. Core: benvenuto del quiz e transizione dalla home

- **Benvenuto più "suo"**: il dado è su un cerchio già pieno d'arancio e, quando il benvenuto compare, fa un giro con un piccolo rimbalzo; sotto la frase c'è l'anteprima delle quattro domande con le icone (*Mood · Story · Era · Time*), in fila su computer e in 2 + 2 sul telefono.
- **Transizione dalla home**: la scheda "Feeling lucky" della home (classe `lucky-card` in `index.html`) e il riquadro del benvenuto hanno lo stesso `view-transition-name`, così aprendo il quiz la scheda si allarga fino a diventare il benvenuto e il dado vola al suo posto (e il contrario tornando alla home). Usa le transizioni tra pagine del browser già attive nel sito (`@view-transition` in `base.css`): Chrome, Edge, Safari recenti; negli altri browser resta la dissolvenza normale; niente animazioni con "riduci movimento".
- **Da verificare su un telefono vero**: nell'emulazione del telefono di Chrome la scheda si restringe tornando alla home ma non si allarga aprendo il quiz. Possibile causa: il browser fotografa il quiz prima che `quiz.js` abbia sistemato i passi. Correzione pronta se serve (benvenuto già visibile dal primo disegno, niente dissolvenza sul primo passo).

File: `index.html`, `feeling_lucky.html`, `recommend.css`. 128 test verdi.

### 22. Core: rifiniture del quiz

- **Domanda del tono**: sotto la domanda c'è "Required: pick one to continue." (nello stesso stile di "Optional: ..." delle altre) e **"Next" compare solo dopo aver scelto un tono**, con una dissolvenza (lo stesso per "Done" arrivando dalla matita). Tolto il messaggio rosso "Pick a mood to continue.", che non serve più.
- **Domande più corte**: tutte le 40 domande riscritte entro 40 caratteri, così sul telefono stanno in due righe; titolo della domanda un po' più piccolo sotto i 600 px. Nuovo test `test_questions_are_short`.
- **Transizione dalla home**: anche i pulsanti hanno un `view-transition-name` (`quiz-nav`), così compaiono insieme al riquadro e diventano pieni nello stesso momento; aprendo il quiz direttamente ci sono subito.
- **Home**: la scheda si chiama "Feeling lucky?", come il benvenuto in cui si trasforma.
- **Telefono**: l'anteprima *Mood · Story · Era · Time* del benvenuto sta in 2 + 2.

129 test verdi.

### 23. Altro: larghezza della pagina delle statistiche

`core/app/static/css/stats.css`: la griglia della pagina `/stats` passa da 900 a 1200 px di larghezza massima. Non riguarda l'AI.

### 24. Script: finto AI per provare le pagine dei consigli

Nuovo `scripts/fake_ai.py` (il "finto AI con lo stesso formato" del contratto, §7): un piccolo servizio FastAPI con `GET /health` e `POST /recommend`, per vedere le pagine dei consigli senza il modello.

- **similar**: prima i film con più generi in comune con quello scelto, poi i più votati, fino a `limit`;
- **quiz**: filtri e allentamento veri come nel contratto (durata, anni, generi), con `exact_count`, `relaxed_filters` e `applied`; al posto del tono ordina per voti;
- percentuali finte, che scendono con la posizione; 404 per un film inesistente, 422 per tono, generi o anni non validi.

Si avvia dalla cartella principale, con il Python del Core, sulla porta dove il Core cerca l'AI:
```
core\.venv\Scripts\python -m uvicorn --app-dir scripts fake_ai:app --port 8001
```
Non sostituisce l'AI vero: serve solo a provare il Core.

### 25. Core: rifiniture delle pagine dei consigli, login che riporta alla pagina

- **Percentuale di somiglianza**: un bollino con fondo arancio tenue accanto alla durata (`.meta.match` in `card.css`), diverso dalle pillole dei generi e da "Details", così non sembra cliccabile.
- **Filtri allentati come pillole**: al posto della frase lunga, "Only 6 movies matched all your answers. We widened:" e sotto i filtri allentati come pillole arancio (es. `1980s – 2000s`, `Any length`), nello stesso ordine e con le stesse parole delle risposte in cima. In `quiz.py` la nuova `runtime_text` è condivisa da `answers_summary` e `widened_pills` (che sostituisce `widened_text`).
- **Nota "show them"** sui film della watchlist: spostata in fondo, dopo i film trovati allentando i filtri.
- **Interruttore della watchlist**: ora dice **"Hide movies already in my watchlist"** ed è acceso di default (il parametro `include_watchlist=true` resta lo stesso, cambiano solo scritta e verso). Sta sotto il primo titolo dei risultati: in similar sotto "Movies like *x*", nel quiz sotto "Matches all your answers" / "Recommended for you" oppure, se non ci sono film esatti, sotto le pillole dei filtri allentati. A ogni clic i consigli si ricaricano, quindi spariscono anche i film salvati nel frattempo (scelta voluta: con il cuore la scheda resta, così un clic sbagliato si annulla).
- **"Try different answers" e "Choose another movie"**: pulsanti piccoli come "Details", centrati sotto le risposte o il film scelto (classe `.results-controls` in `recommend.css`, al posto di `.quiz-again` e `.similar-actions`).
- **Similar**: sopra il film scelto un piccolo "Your pick"; il titolo dei risultati diventa "Movies like *x*" (prima "Because you like *x*" e "Similar movies").
- **Invito al login** da non loggati: stessa frase di prima, ma con le misure dell'interruttore (classe `login-notice`), senza il grande spazio di `.notice`.
- **Log in e Register che riportano alla pagina**: anche i link dell'header (e "Register"/"Log in" sotto i form) passano `next_url`, così dopo l'accesso o la registrazione si torna ai consigli del quiz invece che alla home. La route `POST /register` accetta `next_url`, controllato con `safe_next` come il login. Dalla home, dal login e dalla registrazione i link restano senza `next_url`.

File: `quiz.py`, `routers/recommend.py`, `routers/auth.py`, `base.html`, `login.html`, `register.html`, `feeling_lucky.html`, `similar.html`, `partials/recommendations.html`, `partials/watchlist_toggle.html`, `card.css`, `forms.css`, `recommend.css`, test. 132 test verdi.

### 26. Core: login e registrazione centrati sul telefono

`core/app/static/css/auth.css`: sotto i 600 px il riquadro di login e registrazione sta a metà tra header e footer (`main:has(> .auth-box)` in colonna flex centrata, `box-sizing: border-box` perché non esca dallo schermo). Su computer non cambia niente. Non riguarda l'AI.

### 27. Core: "Load more" nei consigli

- Il Core chiede all'AI **`limit: 100`** sia in similar sia nel quiz, con una sola chiamata (costanti `AI_LIMIT` e `PAGE_SIZE` in `routers/recommend.py`).
- La pagina mostra **20 film alla volta**: sotto l'ultima scheda "Showing x of y" (y = film arrivati davvero), poi "Load more" e "Back to top". Finiti i film, "Load more" sparisce. Con 20 film o meno la riga non c'è.
- **Quiz con filtri allentati**: il Core tiene comunque al massimo 20 film e non mostra mai "Load more", anche se l'AI ne mandasse di più (come dice il contratto, §4).
- Nuovo `static/js/load_more.js`: nasconde i film dopo i primi 20, li mostra a gruppi con una dissolvenza, porta il focus sulla prima scheda nuova; "Back to top" scorre dolcemente fino al titolo della lista (`id="results"`). Senza JavaScript si vedono tutti i film e "Back to top" funziona lo stesso (è un'ancora).
- Nuova icona `arrow-up` in `icons.html`.

File: `routers/recommend.py`, `partials/recommendations.html`, `similar.html`, `feeling_lucky.html`, `icons.html`, `base.html`, `recommend.css`, `load_more.js`, test. 134 test verdi.

### 28. Core: pulizie (avviso di httpx, un solo helper per il login)

- **`httpx2==2.18.0`** in `core/requirements.txt`: Starlette 1.10 lo vuole per il `TestClient` dei test, e l'avviso di deprecazione sparisce. `httpx` resta: lo usa l'app (client dell'AI e locandine). Dopo il pull: `pip install -r requirements.txt` nel venv del Core.
- **`login_required(request, next_url)`** e **`current_url(request)`** in `templating.py`: un solo modo di mandare al login chi non è loggato (401 al JavaScript, altrimenti `/login?next_url=...`). La watchlist e le statistiche passano l'indirizzo completo, quindi dopo il login si ritrovano anche i filtri (es. `/watchlist?genre=Drama`); i POST della watchlist passano il loro `next_url`. `current_url` è usabile anche nei template e sostituisce le tre copie dell'espressione in `base.html`, `recommendations.html` e `movie_card.html`.

134 test verdi, senza avvisi.

### 29. Core: `watchlist_page` divisa in funzioni più piccole

Nessun cambiamento visibile: la pagina della watchlist si comporta come prima.

- **`clean_filters`** in `watchlist_filters.py`: i valori dei filtri arrivati nell'indirizzo che non sono validi o non esistono più (es. un genere di cui hai tolto l'ultimo film) diventano "", cioè nessun filtro. Restituisce un dizionario che la route passa così com'è ad `apply_filters` e al template.
- **`clear_filters_url`** in `watchlist_filters.py`: l'indirizzo di "Clear", che toglie i filtri ma tiene l'ordinamento e il film scelto con la ricerca.
- **`split_reliable`** in `stats.py` (accanto a `reliable`, e non in `watchlist_filters.py` perché `stats.py` importa già quel file): divide i film in affidabili e con pochi voti per "Highest/Lowest rated".
- La route passa da circa 90 a circa 65 righe e fa solo da regia; le tre funzioni hanno test unitari.

File: `routers/watchlist.py`, `watchlist_filters.py`, `stats.py`, `test_watchlist_filters.py`, `test_stats.py`. 138 test verdi.

### 30. Decisione: le locandine restano sincrone (nessuna modifica al codice)

Ci eravamo chiesti se rendere asincrone le richieste delle locandine a TMDB, come il client dell'AI (`httpx.AsyncClient` in `routers/recommend.py`). Abbiamo deciso di lasciarle come sono.

- **Contesto.** `/api/poster/{movie_id}` (`routers/movies.py`) è una route `def` normale che chiama `get_poster_url` in `posters.py`, cioè `httpx.get` sincrono. FastAPI esegue le route `def` nel threadpool, quindi l'attesa di TMDB occupa un thread ma non blocca il server né le altre richieste.
- **Perché basta così.** La cache in memoria fa sì che ogni film chieda la locandina a TMDB una sola volta. Il timeout è breve (1 s per collegarsi, 2 s in tutto) e il Circuit Breaker (3 errori, poi 30 s di pausa) smette subito di chiamare TMDB quando non risponde, mostrando il placeholder. Le locandine si caricano solo quando si apre una scheda (`loading="lazy"`), quindi le richieste sono poche.
- **Perché l'AI invece è asincrona.** La chiamata all'AI sta dentro la pagina dei consigli (`async def`), che non può rispondere finché l'AI non ha finito; la locandina è una richiesta separata del browser, già in parallelo al resto.
- **Quando rivederla.** Se con molti utenti insieme il threadpool (40 thread di default) si riempisse, si passa a `httpx.AsyncClient` con lo stesso schema del client dell'AI: cambiano solo `posters.py` e la route.

### 31. Core: CSS e JS si aggiornano da soli nel browser

- **`static_url(path)`** in `templating.py`, usabile nei template: `{{ static_url('css/base.css') }}` diventa `/static/css/base.css?v=<data di modifica>`. Quando un file cambia cambia anche l'indirizzo, quindi il browser scarica la versione nuova invece di tenere quella in cache: dopo un pull non serve più Ctrl+Shift+R. La data si legge a ogni pagina (pochi microsecondi), quindi va bene anche modificando i CSS a server acceso. Se il file non esiste l'indirizzo resta normale.
- `base.html` usa `static_url` per tutti i CSS e JS (la favicon resta com'è).
- Nuovo `tests/test_templating.py` (3 test).

141 test verdi.

### 32. Core: indirizzo pulito per i risultati del quiz

- In `quiz.js`, all'invio dal riepilogo l'indirizzo si costruisce solo con le risposte date: `/feeling-lucky?tone=musical` invece di `...&genres=&genres=&year_min=&year_max=&max_runtime=`. Per il server è uguale (un campo mancante vale come vuoto), quindi `routers/recommend.py` non cambia. I campi del form non vengono disattivati, così tornando indietro col browser il quiz funziona ancora.
- Senza JavaScript il form si invia come prima, con i campi vuoti. Gli altri indirizzi del sito (filtri e "Clear" della watchlist, interruttore dei consigli) erano già puliti.

141 test verdi.

### 33. AI Service: pandas allineato al Core

- `ai-service/requirements.txt`: `pandas==3.0.6` → `pandas==3.1.1`, la stessa versione del Core e di `scripts/build_catalog.py`, così il catalogo si legge allo stesso modo nei due servizi. Dopo il pull: `pip install -r requirements.txt` nel venv dell'AI Service.

### 34. Core: sezione "Themes you love" nelle statistiche

- **Catalogo** (`catalog.py`): `get_movie` restituisce anche `keywords` come lista (vuota se il catalogo non ha la colonna); `catalog_numbers()["keyword_counts"]` dice in quanti film del catalogo compare ogni keyword.
- **`stats.themes(movies, catalog_counts)`**: i temi che compaiono in almeno 2 film della watchlist (un tema conta una volta per film). Ordine: prima i temi presenti in più film; a parità, il più raro nel catalogo ("time travel" dice di più di "murder"); poi alfabetico. `HIDDEN_THEMES` esclude temi espliciti o delicati e quelli che ripetono un genere; `THEME_ACRONYMS` scrive le sigle in maiuscolo ("World war II", "DC comics", "NASA").
- **Pagina** (`stats.html`, `stats.css`): sezione a tutta larghezza dopo Generi e Decenni. Le prime 5 come barre **senza numeri** (sarebbero bassi: conta quanto pesano rispetto al primo); sotto, "Show N more themes" (`<details>`, senza JavaScript) apre fino a 15 temi come pillole, e una riga conta i temi minori rimasti. Una frase sul primo tema (per ora una frase di riserva uguale per tutti). Se nessun tema si ripete la sezione non c'è.
- Test in `test_stats.py`, `test_watchlist.py`, `test_movies.py`: 150 test verdi.

### 35. Core: statistiche rifinite (temi, gusto, registi)

- **Themes you love**:
  - frase in riquadro (come "Your taste") con una riga introduttiva sopra;
  - 151 frasi scritte apposta per i temi più diffusi, nel nuovo `app/theme_words.py`;
  - in `theme_words.py` anche tutte le liste: temi nascosti, sigle in maiuscolo, nomi propri ("New York", "Middle-earth (Tolkien)") e accorpamenti (`gay`, `lgbt` e `homosexuality` → un solo tema "LGBTQ+", contato una volta per film anche in `catalog.keyword_counts`);
  - "Show N more themes" è una pillola piccola come "Load more", che si riempie al passaggio del mouse solo con il mouse (`@media (hover: hover)`), e le pillole dei temi extra sono giustificate.
- **Your taste in 5 fasce uguali** (`stats.TASTE_LEVELS`): da "You love the big hits" a "You dig for hidden gems", passando per "Mostly big hits…", "A perfect mix…", "Mostly lesser-known…". La soglia della gemma nascosta ha un nome suo, `HIDDEN_GEM_MAX` (50).
- **Directors**:
  - ogni regista è una mini scheda con il numero centrato sul lato;
  - podio oro, argento e bronzo spenti, dal quarto in poi lilla;
  - da 3 registi in su le schede si allungano fino all'altezza di Ratings;
  - con 1 o 2 restano in alto e sotto compare l'invito "Add more movies".
- 153 test verdi.

### 36. Contratto allineato al Core

Solo testo in `docs/ai-contract.md`, nessun cambiamento a cosa deve fare l'AI:
- la casella "Include movies in my watchlist" (spenta di default) è diventata l'interruttore "Hide movies already in my watchlist" (acceso di default): il comportamento è lo stesso, di default i film salvati non vengono consigliati;
- "Try different answers" è sopra i risultati, non sotto;
- il Core non controlla `catalog_version` (il contratto diceva il contrario); versione di esempio aggiornata a `50ace13fc9b2`;
- nei test dell'AI aggiunti i casi nuovi: 422 per un genere che non esiste, `exact_count`, al massimo 20 film quando si allenta.

### 37. Core: controllo della versione del catalogo, contratto aggiornato

Come scritto nella relazione di design (ADR 2), il Core ora si accorge se lui e l'AI usano cataloghi diversi.

- **`catalog.py`**: all'avvio, insieme a `catalog.csv`, legge la versione da `meta.json` (`catalog_version()`, `None` se il file manca o non si legge).
- **`routers/recommend.py`**: alla prima risposta riuscita di `POST /recommend` il Core chiede `GET /health` e, se `catalog_version` è diversa dalla sua, scrive nella console, con l'etichetta `WARNING:` di uvicorn (gialla nel terminale): "Catalogo diverso tra Core (...) e AI (...): rigenera dataset/catalog e riavvia i servizi". Poi non lo rifà, a meno che una chiamata all'AI fallisca (l'AI potrebbe essere stata riavviata con un altro catalogo). Il controllo non blocca niente e l'utente non lo vede: se `/health` non risponde si riprova alla risposta successiva.
- **Contratto**: §2 aggiornato con questo controllo; nel §1 corretta la nota su sincrono e asincrono (verso l'AI il Core usa `httpx.AsyncClient`, le locandine di TMDB una route `def` con client sincrono, come deciso nella voce 30).
- Test in `test_movies.py` e `test_recommend.py`. 157 test verdi.

**Da fare nell'AI**: niente di nuovo. `GET /health` deve restituire `catalog_version`, come già dice il contratto.

### 38. Core: nel Circuit Breaker passa una sola richiesta di prova

Prima in half-open passavano tutte le richieste: se TMDB era ancora giù, ognuna aspettava il timeout (fino a 3 s) e a TMDB arrivava proprio la raffica di chiamate che il breaker deve evitare. Ora il comportamento è quello descritto nella relazione di design.

- **`circuit_breaker.py`**: in half-open passa solo la prima richiesta, che fa da prova; le altre ricevono subito il placeholder finché la prova non ha un esito. Un successo chiude il circuito, un errore lo riapre per altri 30 s. Un `threading.Lock` rende il controllo sicuro con le richieste in parallelo (le route `def` girano nel threadpool). Se una prova restasse senza esito, dopo altri 30 s se ne concede un'altra, così il circuito non resta bloccato.
- Closed e Open funzionano come prima e `posters.py` non cambia.
- **Effetto visibile**: solo nel momento esatto del passaggio a half-open, e in pratica nella pagina delle statistiche (sulla home le locandine si chiedono una alla volta aprendo le schede). Delle locandine chieste insieme, alcune mostrano il placeholder anche se TMDB è già tornato; il placeholder non entra in cache, quindi ricaricando compaiono. Abbiamo scartato un nuovo tentativo automatico dal browser: tre file in più per un caso raro.
- 2 test nuovi in `test_circuit_breaker.py`. 159 test verdi. Provato anche nel sito staccando e riattaccando la connessione.

### 39. Contratto: nomi del Registry e dell'endpoint (10/12/2026)

**Problema**: il diagramma delle classi dello Strategy, che va nella consegna sui design pattern del 13/12, mostra il Registry e l'endpoint dell'AI, ma nel repository questi file non ci sono ancora. Senza nomi fissati, il codice rischia di non corrispondere al diagramma consegnato.

**Cosa cambia** (§7, nuova parte "Struttura del codice: Strategy e Registry"):
- `REGISTRY` e `build_strategies(catalog, tone_scores)` in `app/strategies/__init__.py`;
- in `app/main.py` le strategie si creano una volta all'avvio, e la route `recommend` sceglie con `strategies[body.mode]`, senza `if` sul `mode`;
- `Recommendation` ha anche `exact_count`.

**Da fare nell'AI**: scrivere `main.py` e `strategies/__init__.py` con questi nomi. Se qualcosa non torna, ditelo prima di cambiare i nomi, così aggiorniamo il diagramma.

### 40. Contratto: `mode` controllato sulle chiavi del `REGISTRY` (10/12/2026)

**Problema**: con `mode` come `Literal["similar", "quiz"]`, aggiungere una strategia voleva dire cambiare anche lo schema della richiesta. La relazione di design dice invece che basta scriverla e registrarla, senza toccare l'endpoint, il Core o l'interfaccia tra i servizi.

**Cosa cambia** (§3 e §7):
- `mode` è una `str` controllata da un `field_validator` in `schemas.py`, che accetta solo le chiavi del `REGISTRY`; un valore diverso dà 422, come prima;
- aggiungere una strategia richiede solo la classe e la riga nel `REGISTRY`;
- nei test del contratto c'è anche il 422 per un `mode` sconosciuto.

**Già fatto** (per non farvi perdere tempo prima dell'esame):
- creato `app/strategies/__init__.py` con `REGISTRY` e `build_strategies`, con i nomi del §7;
- in `schemas.py` il `Literal` è sostituito dal validatore `_check_mode`, e `_check_mode_rules` applica le regole del quiz solo quando `mode` è `"quiz"`: prima ogni modalità diversa da `similar` veniva trattata come quiz, quindi una strategia nuova si sarebbe vista chiedere il `tone`.

Provato con il catalogo vero: le due strategie si creano dal Registry, `similar` e `quiz` rispondono come prima, `mode` sconosciuto, `tone` mancante e `movie_id` mancante danno 422.

**Da fare nell'AI**: in `main.py` usare `build_strategies` e `strategies[body.mode]` come dice il §7, più il test del 422 per un `mode` sconosciuto.

### 41. AI Service: piccoli fix allineati al contratto (10/12/2026)

- **`exact_count`**: aggiunto con default `None` in `Recommendation` (`strategies/base.py`) e in `RecommendResponse` (`schemas.py`), come nel §3 e nel diagramma consegnato. Lo deve ancora riempire `QuizStrategy` (voci 1 e 2); in `similar` resta `None`.
- **Core**: con `exact_count` a `null` la pagina del quiz andava in errore (`min(None, ...)`); ora `null` vuol dire "tutti esatti", come quando il campo manca. Il contratto non cambia: in `quiz` l'AI deve comunque mandare un numero.
- **404 per un film inesistente**: in `base.py` c'è `MovieNotFoundError`, che `similar.py` alza al posto del `KeyError` (prima un id sconosciuto dava 500).
- **`similar.py` usa `excluded_mask`** di `base.py` invece di riscriverne la logica con un ciclo su tutti i film. Provato su 50 film a caso con 30 esclusi ciascuno: risultati identici a prima.

**Da fare nell'AI**: in `main.py` trasformare `MovieNotFoundError` in 404, ad esempio con un `@app.exception_handler(MovieNotFoundError)` che risponde `JSONResponse(status_code=404, content={"detail": str(exc)})`; riempire `exact_count` in `quiz.py`.

### 42. AI Service: i 12 toni del contratto (10/12/2026)

**Problema**: `tones.py` aveva 7 toni, ma il Core ne propone 12 nel quiz. Con `dark`, `thought_provoking`, `inspiring`, `musical` e `coming_of_age` l'AI avrebbe risposto 422 e l'utente avrebbe visto "consigli non disponibili".

**Cosa cambia**: in `TONE_PHRASES` ci sono le 5 frasi del §5 del contratto, copiate così come sono. Provate con `tone_report` e il modello vero, come chiede il contratto ("Come verificarle"):
- nessuna coppia di toni supera 0.8 (la più vicina è `mind_bending` / `thought_provoking`, 0.444);
- `dark`, `inspiring`, `musical` e `coming_of_age` danno film coerenti;
- `thought_provoking` con la frase del contratto era debole (punteggi 0.35–0.45, film presi per parole singole come "lonely", es. *A Lonely Place to Die*). Provate 9 alternative, scelta quella con due frasi: una sull'essere umani ("A scientist creates a machine that thinks and feels...") e una sul mettere in dubbio il mondo in cui si vive ("An ordinary man discovers that his whole life is a lie..."), con keywords che compaiono in almeno 10 film. Primi film: *A.I.*, *The Man from Earth*, *Her*, *The Matrix*, *Gattaca*, *The Invention of Lying*; punteggi 0.42–0.55; con `emotional` la vicinanza scende da 0.567 a 0.387. Contratto (§5) aggiornato.

**Da fare nell'AI**: niente; se nella taratura dei toni volete cambiare una frase, aggiornate anche il §5.

## Appunti per aggiornare il documento di progetto

### Backend for Frontend (sezioni 1.2 e 2.2 del documento)

Il pattern è realizzato come descritto. Punti da riportare, con dove si trova nel codice:

- **Il frontend parla solo con il Core.** Il browser non chiama mai l'AI: i consigli li chiede il Core lato server (`core/app/routers/recommend.py`, client asincrono `httpx.AsyncClient` con timeout 1 s di connessione e 2 s di lettura). Nel compose il Core raggiunge l'AI sulla rete interna (`AI_SERVICE_URL=http://ai:8001`).
- **Orchestrazione verso l'AI e verso TMDB.** Le locandine passano da `/api/poster/{id}` (`core/app/routers/movies.py`): il token di TMDB resta sul server, con cache e Circuit Breaker (`posters.py`, `circuit_breaker.py`), e al browser arriva solo il redirect all'immagine (o al placeholder).
- **Rendering, autenticazione e persistenza.** Pagine Jinja2, sessioni e login (`routers/auth.py`), watchlist in SQLite (`database.py`).
- **Piccole API JSON per il JavaScript.** `/api/search` (suggerimenti di ricerca), `/api/poster/{id}` (locandine), POST della watchlist che rispondono in JSON quando arrivano da `fetch` (cuore e ✓ senza ricaricare; senza JavaScript funzionano come form classici).
- **Da aggiungere, è il cuore del pattern: il Core adatta la risposta dell'AI alla UI.** L'AI restituisce solo `movie_id` e `score`; il Core:
  - arricchisce ogni film con i dati del catalogo e la locandina;
  - aggiunge lo stato della watchlist (cuore);
  - trasforma lo score in "% match";
  - divide i risultati del quiz in esatti e allentati con `exact_count`;
  - scrive le pillole dei filtri allentati;
  - decide quando mostrare il "Load more".

  Il frontend riceve una pagina già pronta e non conosce il formato dell'AI: un backend su misura per una specifica interfaccia.
- **Precisazione sul compose.** L'AI è esposta anche su `127.0.0.1:8001`, solo per provare `/health` e `/docs` a mano durante lo sviluppo (il sito non la usa e da fuori non è raggiungibile). In produzione quella porta si toglie e l'AI è raggiungibile solo dal Core.

### Coerenza del catalogo (relazione di design, sfida 1.2 e ADR 2)

- **Frase da correggere nella sfida "Coerenza del catalogo".** "lo stesso identificativo potrebbe indicare un altro film" è eccessivo: gli ID sono quelli di TMDB, quindi uno stesso ID indica sempre lo stesso film. Con versioni diverse del catalogo un film consigliato potrebbe mancare o avere dati diversi. Da riformulare così nella nuova versione.
- **Il controllo della versione resta.** Come scritto nell'ADR 2, il Core legge `catalog_version` da `GET /health` e registra un avviso se non coincide con la propria: si fa alla prima risposta riuscita dell'AI e si ripete dopo una chiamata fallita (l'AI potrebbe essere stata riavviata con un altro catalogo).
