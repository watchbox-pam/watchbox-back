"""Essai du chat en local, sans passer par l'API (pas besoin de compte ni de token).

Usage (depuis la racine du back, avec Ollama lancé et LLM_ENABLED="true" dans .env) :
    python scripts/chat_try.py                         -> profil + 4 demandes d'exemple
    python scripts/chat_try.py "un film pour rire"     -> profil + ta demande
    python scripts/chat_try.py --email moi@exemple.fr "..."   -> choisir l'utilisateur
Lecture seule : rien n'est écrit en base.
"""
import json
import os
import sys
import time
from dataclasses import asdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from sqlalchemy import text  # noqa: E402

from database.db import engine  # noqa: E402
from repository.chat_repository import ChatRepository  # noqa: E402
from repository.recommendation_repository import RecommendationRepository  # noqa: E402
from repository.taste_profile_repository import TasteProfileRepository  # noqa: E402
from service.chat_criteria_service import ChatCriteriaService  # noqa: E402
from service.chat_recommendation_service import ChatRecommendationService  # noqa: E402
from service.chat_rerank_service import ChatRerankService  # noqa: E402
from service.taste_profile_service import TasteProfileService  # noqa: E402
from utils.llm_client import LlmClient, LlmError  # noqa: E402

EXAMPLES = [
    "un film qui fait peur mais pas trop, années 90, dispo ce soir",
    "surprends-moi avec un film de Scorsese",
    "comme Interstellar mais plus court",
    "quelle est la capitale de l'Italie ?",
]

# Utilisateur avec le plus de signaux (notes + films en playlists + swipes)
MOST_ACTIVE = """
SELECT u.id, u.email, (
    (SELECT count(*) FROM review r WHERE r.user_id = u.id AND r.rating IS NOT NULL AND r.movie_id IS NOT NULL)
  + (SELECT count(*) FROM playlist p JOIN playlist_media pm ON pm.playlist_id = p.id
       WHERE p.user_id = u.id AND p.title IN ('Favoris', 'Historique') AND pm.movie_id IS NOT NULL)
  + (SELECT count(*) FROM swipe s WHERE s.user_id = u.id AND s.direction IN ('like', 'dislike'))
) AS signals
FROM "user" u {where}
ORDER BY signals DESC LIMIT 1
"""


def pick_user(email):
    with engine.connect() as conn:
        if email:
            return conn.execute(text(MOST_ACTIVE.format(where="WHERE lower(u.email) = lower(:email)")), {"email": email}).first()
        return conn.execute(text(MOST_ACTIVE.format(where=""))).first()


def main():
    args = sys.argv[1:]
    email = None
    if args[:1] == ["--email"]:
        email, args = args[1], args[2:]
    messages = args or EXAMPLES

    user = pick_user(email)
    if not user:
        sys.exit("Aucun utilisateur trouvé.")
    print(f"Utilisateur : {user.email} ({user.signals} signaux)\n")

    started = time.perf_counter()
    profile = TasteProfileService(TasteProfileRepository(), RecommendationRepository()).build_profile(str(user.id))
    print(f"=== Profil de goûts ({int((time.perf_counter() - started) * 1000)} ms)")
    print(json.dumps(asdict(profile), ensure_ascii=False, indent=2))

    llm = LlmClient.from_env()
    taste_repo, reco_repo = TasteProfileRepository(), RecommendationRepository()
    service = ChatRecommendationService(ChatCriteriaService(llm), TasteProfileService(taste_repo, reco_repo),
                                        taste_repo, ChatRepository(), reco_repo, rerank_service=ChatRerankService.from_env(llm))
    for message in messages:
        print(f"\n=== « {message} »")
        try:
            response = service.recommend(str(user.id), message)
        except LlmError as error:
            print(f"ERREUR LLM : {error}")
            continue
        print(f"{llm.model} — LLM {llm.last_duration_ms} ms — total {response.duration_ms} ms")
        print("Critères :", json.dumps(response.criteria.model_dump(mode="json", exclude_defaults=True), ensure_ascii=False))
        print("Réponse  :", response.reply + ("  [choix du LLM]" if response.reranked else ""))
        for m in response.movies:
            infos = ", ".join(str(x) for x in (m.release_year, f"{m.runtime} min" if m.runtime else None) if x)
            print(f"  - {m.title} ({infos})" + (f" — {' / '.join(m.reasons)}" if m.reasons else ""))


if __name__ == "__main__":
    main()
