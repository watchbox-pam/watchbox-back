"""Étape ② bis du chat (optionnelle) : le LLM choisit les 5 films parmi une présélection.

Le back présélectionne ~20 films déjà filtrés et classés selon les goûts de l'utilisateur,
avec leur résumé. Le LLM lit les résumés, garde les 5 qui collent le mieux à la demande
(« qui se passe hors de France », « qui fait pleurer »…) et écrit une raison courte pour chacun.

Garde-fous : il ne peut choisir que des id de la liste (vérifiés ici), les raisons sont
tronquées, et en cas d'erreur ou de réponse inutilisable on garde le classement du back.
Le LLM ne reçoit aucun identifiant utilisateur : seulement la demande et les films.
"""
import os
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from utils.llm_client import LlmClient, LlmError

POOL_SIZE = 20
OVERVIEW_MAX_CHARS = 220   # assez pour le lieu et le ton, sans trop de tokens (limites des offres gratuites)
REASON_MAX_CHARS = 140
MIN_VALID = 3   # en dessous, la réponse du LLM est jugée inutilisable

SYSTEM_PROMPT = """Tu es l'assistant cinéma de WatchBox. On te donne la demande d'un utilisateur et une liste
de films ou de séries candidats (id, titre, année, genres, résumé), déjà classés selon ses goûts.

Choisis les 5 titres qui correspondent le mieux à la demande, en t'appuyant sur les résumés.
- Choisis uniquement des id présents dans la liste, sans doublon.
- À pertinence égale, préfère les films placés en haut de la liste.
- Pour chaque film, écris une raison en français, tutoiement, 15 mots maximum, qui relie le film
  à la demande. Appuie-toi uniquement sur le résumé : n'invente rien, ne révèle pas la fin.
- Classe tes 5 choix du plus pertinent au moins pertinent."""

RERANK_SCHEMA = {
    "type": "object",
    "properties": {
        "choix": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "raison": {"type": "string"}},
                "required": ["id", "raison"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["choix"],
    "additionalProperties": False,
}


@dataclass
class RerankCandidate:
    id: int
    title: str
    year: Optional[int]
    genres: List[str]
    overview: str


def _env_bool(name: str) -> bool:
    return (os.getenv(name) or "").strip().lower() in ("1", "true", "yes", "on")


def _short(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "…"


def build_prompt(message: str, candidates: List[RerankCandidate]) -> str:
    lines = [f"Demande : {message.strip()}", "", "Candidats :"]
    for c in candidates:
        genres = ", ".join(c.genres) or "?"
        year = c.year or "?"
        lines.append(f"- id {c.id} | {c.title} ({year}) | {genres} | {_short(c.overview, OVERVIEW_MAX_CHARS)}")
    return "\n".join(lines)


def validate(raw: Dict, candidate_ids: List[int], count: int) -> List[Tuple[int, str]]:
    """Ne garde que des id de la liste, sans doublon, avec une raison non vide."""
    allowed, picked, seen = set(candidate_ids), [], set()
    for item in (raw or {}).get("choix") or []:
        if not isinstance(item, dict):
            continue
        movie_id, reason = item.get("id"), _short(str(item.get("raison") or ""), REASON_MAX_CHARS)
        if not isinstance(movie_id, int) or movie_id not in allowed or movie_id in seen or not reason:
            continue
        seen.add(movie_id)
        picked.append((movie_id, reason[0].upper() + reason[1:]))
        if len(picked) == count:
            break
    return picked


class ChatRerankService:
    def __init__(self, llm: LlmClient, enabled: bool = True):
        self.llm = llm
        self.enabled = enabled and llm.enabled

    @classmethod
    def from_env(cls, llm: LlmClient) -> "ChatRerankService":
        return cls(llm, enabled=_env_bool("LLM_RERANK_ENABLED"))

    def rerank(self, message: str, candidates: List[RerankCandidate], count: int) -> Optional[List[Tuple[int, str]]]:
        """(id, raison) des films choisis, ou None pour garder le classement du back."""
        if not self.enabled or len(candidates) <= count:
            return None
        try:
            raw = self.llm.chat_json(SYSTEM_PROMPT, build_prompt(message, candidates), RERANK_SCHEMA,
                                     schema_name="choix_films", max_tokens=450)
        except LlmError:
            return None
        picked = validate(raw, [c.id for c in candidates], count)
        return picked if len(picked) >= MIN_VALID else None
