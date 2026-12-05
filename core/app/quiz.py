import random

from app.catalog import catalog_options

# Toni del quiz: le chiavi sono quelle del contratto con l'AI (docs/ai-contract.md, §5),
# l'etichetta e la descrizione sono quelle che l'utente vede nel form
TONES = {
    "light": ("Light & fun", "Laughs, friends and good vibes"),
    "tense": ("Tense", "Suspense, danger and a race against time"),
    "emotional": ("Emotional", "Stories that touch the heart"),
    "romantic": ("Romantic", "Love stories of every kind"),
    "epic": ("Epic adventure", "Quests, battles and vast worlds"),
    "mind_bending": ("Mind-bending", "Puzzles about time, dreams and reality"),
    "scary": ("Scary", "Ghosts, demons and haunted houses"),
    "dark": ("Dark & gritty", "Crime, corruption and revenge"),
    "thought_provoking": ("Thought-provoking", "Big questions about life and identity"),
    "inspiring": ("Inspiring", "Underdogs, true stories and big dreams"),
    "musical": ("Music & dance", "Singers, bands and dance floors"),
    "coming_of_age": ("Growing up", "School, first crushes and finding yourself"),
}

# Durata massima in minuti (None = qualsiasi durata): titolo della scheda e riga sotto
RUNTIME_OPTIONS = {
    None: ("Any length", "No time limit"),
    95: ("Short", "Up to 95 min"),
    120: ("Standard", "Up to 2 hours"),
    150: ("Long", "Up to 2h 30m"),
}

MAX_GENRES = 2  # come nel contratto: l'AI risponde 422 con più di 2 generi

# Domande dei passi: a ogni caricamento della pagina se ne pesca una per passo.
# Sono solo testo di contorno: al massimo circa 40 caratteri, così sul telefono stanno in due righe.
# Le domande sul tono parlano di emozioni, quelle sui generi del tipo di storia e di mondo,
# così le due non si sovrappongono
QUESTIONS = {
    "tone": [
        "What mood are you in tonight?",
        "How should the movie make you feel?",
        "Pick the vibe for tonight.",
        "What's your movie mood?",
        "What emotions are you up for?",
        "How do you want to feel at the end?",
        "What atmosphere are you craving?",
        "Popcorn ready: what kind of night?",
        "What feeling should it leave you with?",
        "Set the mood for tonight.",
    ],
    "genres": [
        "What kind of story do you want?",
        "Which shelf would you head to first?",
        "Which world should we step into?",
        "What's on tonight's poster?",
        "Which characters do you want to follow?",
        "Pick the ingredients of your story.",
        "Which section would you browse?",
        "What should the trailer show?",
        "Which genres never let you down?",
        "What label goes on the box?",
    ],
    "years": [
        "A classic or something recent?",
        "Which decades are you up for?",
        "From which era should it come?",
        "Old-school charm or something fresh?",
        "Where should the time machine go?",
        "When should it have hit theaters?",
        "Which years of cinema to explore?",
        "Vintage or brand new?",
        "Which movie era do you love most?",
        "How far back should we go?",
    ],
    "runtime": [
        "How much time do you have?",
        "How long can you stay awake?",
        "A quick watch or a long journey?",
        "How long should the movie be?",
        "How much popcorn did you make?",
        "Early night or a late one?",
        "Time for an epic, or a short one?",
        "When do you need to be in bed?",
        "How long can you sit still?",
        "Short and sweet, or long and deep?",
    ],
}

# Una domanda a caso per ogni passo
def pick_questions(rng=random) -> dict[str, str]:
    return {step: rng.choice(pool) for step, pool in QUESTIONS.items()}


# Numero da un campo del form; vuoto ("Any") o non valido = None
def to_int(value: str) -> int | None:
    try:
        return int(value)
    except ValueError:
        return None


# Risposte pulite prima di chiamare l'AI, che altrimenti risponderebbe 422 e l'utente vedrebbe
# "AI non disponibile": tono conosciuto (o None), generi del catalogo senza doppioni e al massimo 2,
# anni nell'ordine giusto, durata positiva
def clean_answers(tone: str, genres: list[str], year_min: str, year_max: str, max_runtime: str) -> dict:
    valid_genres, _ = catalog_options()
    clean_genres = list(dict.fromkeys(g for g in genres if g in valid_genres))[:MAX_GENRES]

    first, last = to_int(year_min), to_int(year_max)
    if first is not None and last is not None and first > last:
        # Nel form gli anni sono decenni (From 2000s = 2000, To 1990s = 1999):
        # si scambiano i decenni, quindi 1990-2009 e non 1999-2000
        first, last = last // 10 * 10, first // 10 * 10 + 9

    runtime = to_int(max_runtime)
    if runtime is not None and runtime <= 0:
        runtime = None

    return {
        "tone": tone if tone in TONES else None,
        "genres": clean_genres,
        "year_min": first,
        "year_max": last,
        "max_runtime": runtime,
    }


# Intervallo di anni da leggere: "1990s – 2000s", "1990 – 2005", "From 1990", "Up to 2009", "Any era"
def years_text(year_min: int | None, year_max: int | None) -> str:
    # Anni presi dai menu del form (1990 / 2009): si mostrano come decenni, come nel riepilogo
    if year_min is not None and year_max is not None and year_min % 10 == 0 and year_max % 10 == 9:
        last_decade = year_max - 9
        return f"{year_min}s" if last_decade == year_min else f"{year_min}s – {last_decade}s"
    if year_min is None and year_max is None:
        return "Any era"
    if year_max is None:
        return f"From {year_min}"
    if year_min is None:
        return f"Up to {year_max}"
    return f"{year_min} – {year_max}"


# Le risposte in breve, per ricordarle sopra i risultati
def answers_summary(answers: dict) -> list[str]:
    runtime = answers["max_runtime"]
    return [
        TONES[answers["tone"]][0],
        " & ".join(answers["genres"]) or "Any genre",
        years_text(answers["year_min"], answers["year_max"]),
        "Any length" if runtime is None else RUNTIME_OPTIONS.get(runtime, ("", f"Up to {runtime} min"))[1],
    ]


# Cosa ha allentato l'AI, con i valori realmente usati (applied), es.
# "allowed movies up to 150 min and widened the years to 1980 – 2019"
def widened_text(relaxed_filters: list[str], applied: dict) -> str:
    parts = []
    for name in relaxed_filters:
        if name == "runtime":
            runtime = applied.get("max_runtime")
            parts.append(f"allowed movies up to {runtime} min" if runtime else "allowed movies of any length")
        elif name == "years":
            first, last = applied.get("year_min"), applied.get("year_max")
            if first is not None and last is not None:
                parts.append(f"widened the years to {first} – {last}")
            elif first is not None:
                parts.append(f"included movies from {first} onwards")
            elif last is not None:
                parts.append(f"included movies up to {last}")
            else:
                parts.append("included movies from any era")
        elif name == "genres":
            parts.append("included all genres")
    if len(parts) < 2:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]