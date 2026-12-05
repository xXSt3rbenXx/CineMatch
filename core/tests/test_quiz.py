import random

from app.catalog import load_catalog
from app.quiz import QUESTIONS, answers_summary, clean_answers, pick_questions, widened_text

load_catalog()  # clean_answers controlla i generi sul catalogo

# Le domande sono testo di contorno: corte
def test_questions_are_short():
    assert all(len(q) <= 40 for pool in QUESTIONS.values() for q in pool)

# Una domanda per passo, sempre presa dal suo pool
def test_pick_questions():
    questions = pick_questions(random.Random(1))
    assert set(questions) == {"tone", "genres", "years", "runtime"}
    assert all(questions[step] in QUESTIONS[step] for step in questions)


# Generi del catalogo, senza doppioni e al massimo 2; tono sconosciuto = None; "Any" = None
def test_clean_answers():
    answers = clean_answers("nope", ["Drama", "Drama", "Pirates", "", "War", "Crime"], "", "abc", "0")
    assert answers == {"tone": None, "genres": ["Drama", "War"], "year_min": None, "year_max": None, "max_runtime": None}


# Decenni invertiti (From 2000s, To 1990s): si scambiano i decenni, non gli anni
def test_clean_answers_swaps_decades():
    answers = clean_answers("tense", [], "2000", "1999", "120")
    assert (answers["year_min"], answers["year_max"], answers["max_runtime"]) == (1990, 2009, 120)


def test_answers_summary():
    answers = clean_answers("dark", ["Crime", "Thriller"], "1990", "2009", "120")
    assert answers_summary(clean_answers("dark", [], "1990", "1999", "")) == ["Dark & gritty", "Any genre", "1990s", "Any length"]
    assert answers_summary(answers) == ["Dark & gritty", "Crime & Thriller", "1990s – 2000s", "Up to 2 hours"]


# La frase sui filtri allentati usa i valori realmente usati dall'AI
def test_widened_text():
    applied = {"genres": [], "year_min": 1980, "year_max": None, "max_runtime": 150}
    assert widened_text(["runtime"], applied) == "allowed movies up to 150 min"
    assert widened_text(["runtime", "years", "genres"], applied) == (
        "allowed movies up to 150 min, included movies from 1980 onwards and included all genres"
    )