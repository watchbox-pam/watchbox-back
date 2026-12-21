from domain.models.chat import ChatMessage
from domain.models.emotion import Emotion
from service.chat_criteria_service import ChatCriteriaService, parse_runtime, parse_years, sanitize

BASE = {
    "off_topic": False, "emotion": None, "intensity": "normale", "genres": [], "year_min": None,
    "year_max": None, "max_runtime": None, "people": [], "similar_to": [], "themes": [], "on_my_platforms": False,
    "novelty": "equilibre",
}
YEAR = 2026


class FakeLlm:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def chat_json(self, system, user, schema, schema_name="result", max_tokens=200):
        self.calls.append({"system": system, "user": user})
        return self.result


def test_extract_combines_llm_and_rules():
    llm = FakeLlm({**BASE, "emotion": "frisson", "intensity": "douce", "genres": ["horreur"],
                   "year_min": 1990, "year_max": None, "max_runtime": 100, "on_my_platforms": True,
                   "novelty": "familier"})
    criteria = ChatCriteriaService(llm).extract("un film qui fait peur mais pas trop, années 90, dispo ce soir")
    assert criteria.emotion == Emotion.FRISSON
    assert criteria.intensity == "douce"
    assert (criteria.year_min, criteria.year_max) == (1990, 1999)   # complété par la règle des décennies
    assert criteria.genres == []              # « horreur » n'est pas écrit : genre déduit, retiré
    assert criteria.max_runtime is None       # aucune durée demandée
    assert criteria.on_my_platforms is True   # « dispo ce soir »
    assert criteria.novelty == "equilibre"


def test_values_invented_by_the_model_are_reset():
    criteria = sanitize({**BASE, "intensity": "douce", "genres": ["drame", "crime", "thriller"],
                         "people": ["Martin Scorsese"], "on_my_platforms": True, "novelty": "surprise"},
                        YEAR, "surprends-moi avec un film de Scorsese")
    assert criteria.people == ["Martin Scorsese"]       # « scorsese » est dans la demande
    assert criteria.genres == [] and criteria.intensity == "normale"
    assert criteria.on_my_platforms is False and criteria.novelty == "surprise"


def test_similar_title_is_kept_and_invented_one_dropped():
    criteria = sanitize({**BASE, "genres": ["science-fiction"], "similar_to": ["Interstellar", "Inception"]},
                        YEAR, "comme Interstellar mais plus court")
    assert criteria.similar_to == ["Interstellar"]      # Inception n'a pas été cité
    assert criteria.genres == []


def test_explicit_genre_is_kept():
    criteria = sanitize({**BASE, "genres": ["animation", "comedie"]}, YEAR, "un dessin animé pour les enfants")
    assert criteria.genres == ["animation"]


def test_previous_user_messages_are_used_as_context():
    llm = FakeLlm({**BASE, "people": ["Brad Pitt"], "emotion": "rire"})
    history = [ChatMessage(role="user", content="un film qui fait rire"),
               ChatMessage(role="assistant", content="Voici..."),
               ChatMessage(role="user", content="plutôt des années 2000")]
    criteria = ChatCriteriaService(llm).extract("et avec Brad Pitt", history)
    prompt = llm.calls[0]["user"]
    assert "un film qui fait rire" in prompt and "Voici..." not in prompt
    assert (criteria.year_min, criteria.year_max) == (2000, 2009)   # précision d'un message précédent
    assert criteria.people == ["Brad Pitt"]


def test_parse_years():
    assert parse_years("annees 90", YEAR)[:2] == (1990, 1999)
    assert parse_years("les annees 2010", YEAR)[:2] == (2010, 2019)
    assert parse_years("annees 20", YEAR)[:2] == (2020, 2029)
    assert parse_years("entre 2005 et 1998", YEAR)[:2] == (1998, 2005)
    assert parse_years("apres 2015", YEAR)[:2] == (2015, None)
    assert parse_years("un film recent", YEAR)[:2] == (2023, None)
    assert parse_years("un film drole", YEAR) == (None, None, False)


def test_parse_runtime():
    assert parse_runtime("moins d'1h30") == (90, True)
    assert parse_runtime("max 2h") == (120, True)
    assert parse_runtime("environ 95 min") == (95, True)
    assert parse_runtime("un film court") == (100, True)
    assert parse_runtime("plus court qu'inception") == (None, False)


def test_sanitize_drops_out_of_range_values_and_unknown_emotion():
    criteria = sanitize({**BASE, "year_min": 1800, "year_max": 3000, "emotion": "colere"}, YEAR, "un vieux film")
    assert criteria.year_min is None and criteria.year_max is None
    assert criteria.emotion is None


def test_film_request_is_never_off_topic():
    criteria = sanitize({**BASE, "off_topic": True, "people": ["Martin Scorsese"], "novelty": "surprise"},
                        YEAR, "surprends-moi avec un film de Scorsese")
    assert criteria.off_topic is False


def test_unrelated_request_stays_off_topic():
    criteria = sanitize({**BASE, "off_topic": True}, YEAR, "quelle est la capitale de l'Italie ?")
    assert criteria.off_topic is True


def test_glossary_wins_over_llm_translation():
    criteria = sanitize({**BASE, "themes": ["sports", "team", "women_in_sports"]},
                        YEAR, "trouve moi un film avec des pom-pom girls")
    assert criteria.themes == ["cheerleader"]


def test_llm_themes_are_cleaned_when_glossary_has_nothing():
    criteria = sanitize({**BASE, "themes": ["Time_Travel", "time travel", "a very long theme description here"]},
                        YEAR, "un film sur les paradoxes temporels")
    assert criteria.themes == ["time travel"]


def test_short_length_is_not_a_soft_intensity():
    criteria = sanitize({**BASE, "intensity": "douce", "themes": ["time_travel"]},
                        YEAR, "une histoire de voyage dans le temps pas trop longue")
    assert criteria.intensity == "normale"
    assert criteria.themes == ["time travel", "time loop"]


def test_shorter_is_detected_by_rule():
    criteria = sanitize({**BASE, "similar_to": ["Interstellar"], "max_runtime": 90}, YEAR,
                        "comme Interstellar mais plus court")
    assert criteria.shorter is True and criteria.max_runtime is None
