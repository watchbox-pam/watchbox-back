"""Chat de recommandation (branche ia-test) — étape 1 : routes de test, à essayer dans Swagger."""
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException

from api.auth.verify_auth_token import check_jwt_token
from domain.models.chat import ChatCriteriaRequest
from repository.recommendation_repository import RecommendationRepository
from repository.taste_profile_repository import TasteProfileRepository
from service.chat_criteria_service import ChatCriteriaService
from service.taste_profile_service import TasteProfileService
from utils.llm_client import LlmClient, LlmError

chat_router = APIRouter(prefix="/chat", tags=["Chat (essai IA)"])

# Handlers en "def" : client HTTP et SQLAlchemy synchrones, exécutés dans le threadpool de FastAPI.


def get_llm_client() -> LlmClient:
    return LlmClient.from_env()


def get_taste_profile_service() -> TasteProfileService:
    return TasteProfileService(TasteProfileRepository(), RecommendationRepository())


@chat_router.post("/criteria")
def extract_criteria(
    body: ChatCriteriaRequest,
    user_id: str = Depends(check_jwt_token),
    llm: LlmClient = Depends(get_llm_client),
):
    """Test de l'étape ① : la demande est transformée en critères structurés."""
    try:
        criteria = ChatCriteriaService(llm).extract(body.message, body.history)
    except LlmError as error:
        raise HTTPException(status_code=503, detail=f"Assistant indisponible : {error}")
    return {"criteria": criteria, "model": llm.model, "duration_ms": llm.last_duration_ms}


@chat_router.get("/profile")
def get_taste_profile(
    user_id: str = Depends(check_jwt_token),
    service: TasteProfileService = Depends(get_taste_profile_service),
):
    """Profil de goûts de l'utilisateur connecté (acteurs, réalisateurs, thèmes, décennies)."""
    return asdict(service.build_profile(user_id))
