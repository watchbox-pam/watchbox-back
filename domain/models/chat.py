"""Modèles du chat de recommandation (branche ia-test)."""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field

from domain.models.emotion import Emotion

# Genres TMDB (identifiants stables) avec le libellé que le LLM doit choisir.
GENRE_IDS = {
    "action": 28,
    "aventure": 12,
    "animation": 16,
    "comedie": 35,
    "crime": 80,
    "documentaire": 99,
    "drame": 18,
    "familial": 10751,
    "fantastique": 14,
    "histoire": 36,
    "horreur": 27,
    "musique": 10402,
    "mystere": 9648,
    "romance": 10749,
    "science-fiction": 878,
    "thriller": 53,
    "guerre": 10752,
    "western": 37,
}

Intensity = Literal["douce", "normale", "forte"]
Novelty = Literal["familier", "equilibre", "surprise"]


class ChatCriteria(BaseModel):
    """Critères extraits d'une demande en langage naturel.

    Tous les champs sont optionnels : un champ vide = pas de contrainte.
    """
    off_topic: bool = False
    emotion: Optional[Emotion] = None
    intensity: Intensity = "normale"
    genres: List[str] = Field(default_factory=list)
    year_min: Optional[int] = None
    year_max: Optional[int] = None
    max_runtime: Optional[int] = None
    people: List[str] = Field(default_factory=list)       # acteurs / réalisateurs cités
    similar_to: List[str] = Field(default_factory=list)   # titres de référence (« comme Se7en »)
    themes: List[str] = Field(default_factory=list)       # thèmes cités, en mots-clés anglais TMDB (« cheerleader »), 4 max
    on_my_platforms: bool = False
    novelty: Novelty = "equilibre"
    shorter: bool = False   # « plus court » que le film cité : calculé par règle, pas par le LLM
    original_language: Optional[str] = None   # « un film français » -> "fr" (règle fixe, pas le LLM)
    recent: bool = False                      # « récent », « nouveauté » : époque élargie si trop peu de films
    exclude_language: Optional[str] = None    # « hors de France », « pas français » -> exclut "fr"
    no_animation: bool = False                # « pas un dessin animé », « un vrai film » (règle fixe)
    in_cinema: bool = False                   # « au cinéma » : pas de filtre de disponibilité en streaming
    popular: bool = False                     # « les plus connus », « cultes » : la popularité passe en premier
    media_type: Literal["movie", "tv"] = "movie"   # « une série », « des saisons » -> "tv" (règle fixe)

    @property
    def genre_ids(self) -> List[int]:
        return [GENRE_IDS[g] for g in self.genres if g in GENRE_IDS]


def _nullable(schema: dict) -> dict:
    return {"anyOf": [schema, {"type": "null"}]}


# Schéma imposé au LLM (sortie structurée) : il ne peut produire que ces champs et ces valeurs.
CRITERIA_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "off_topic": {"type": "boolean"},
        "emotion": _nullable({"type": "string", "enum": [e.value for e in Emotion]}),
        "intensity": {"type": "string", "enum": ["douce", "normale", "forte"]},
        "genres": {"type": "array", "items": {"type": "string", "enum": list(GENRE_IDS)}, "maxItems": 3},
        "year_min": _nullable({"type": "integer"}),
        "year_max": _nullable({"type": "integer"}),
        "max_runtime": _nullable({"type": "integer"}),
        "people": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "similar_to": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "themes": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "on_my_platforms": {"type": "boolean"},
        "novelty": {"type": "string", "enum": ["familier", "equilibre", "surprise"]},
    },
    "required": [
        "off_topic", "emotion", "intensity", "genres", "year_min", "year_max",
        "max_runtime", "people", "similar_to", "themes", "on_my_platforms", "novelty",
    ],
}


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1000)


class ChatCriteriaRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    history: List[ChatMessage] = Field(default_factory=list, max_length=6)


class ChatMovie(BaseModel):
    id: int
    title: str
    poster_path: Optional[str] = None
    release_year: Optional[int] = None
    runtime: Optional[int] = None
    reasons: List[str] = Field(default_factory=list)
    media_type: Literal["movie", "tv"] = "movie"
    seasons: Optional[int] = None   # séries : nombre de saisons


class ChatRecommendationResponse(BaseModel):
    reply: str
    movies: List[ChatMovie] = Field(default_factory=list)
    criteria: ChatCriteria
    relaxed: List[str] = Field(default_factory=list)   # critères assouplis faute de résultats
    reranked: bool = False   # les 5 films ont été choisis par le LLM parmi la présélection (étape ② bis)
    duration_ms: Optional[int] = None
