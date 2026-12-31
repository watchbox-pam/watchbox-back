"""Chat de recommandation (branche ia-test) — étape 1 : routes de test, à essayer dans Swagger."""
from dataclasses import asdict

from fastapi import APIRouter, Depends, HTTPException

from api.auth.verify_auth_token import check_jwt_token, get_adult_content
from domain.models.chat import ChatCriteriaRequest, ChatRecommendationResponse
from repository.chat_repository import ChatRepository
from repository.recommendation_repository import RecommendationRepository
from repository.taste_profile_repository import TasteProfileRepository
from service.chat_criteria_service import ChatCriteriaService
from service.chat_quota import ChatQuota, chat_quota
from service.chat_recommendation_service import ChatRecommendationService
from service.chat_rerank_service import ChatRerankService
from service.chat_series_service import ChatSeriesService
from repository.tv_catalogue_repository import TvCatalogueRepository
from service.taste_profile_service import TasteProfileService
from utils.llm_client import LlmClient, LlmError

chat_router = APIRouter(prefix="/chat", tags=["Chat (essai IA)"])

# Handlers en "def" : client HTTP et SQLAlchemy synchrones, exécutés dans le threadpool de FastAPI.


def get_llm_client() -> LlmClient:
    return LlmClient.from_env()


def get_taste_profile_service() -> TasteProfileService:
    return TasteProfileService(TasteProfileRepository(), RecommendationRepository())


def get_chat_recommendation_service(llm: LlmClient = Depends(get_llm_client)) -> ChatRecommendationService:
    taste_repository, recommendation_repository = TasteProfileRepository(), RecommendationRepository()
    chat_repository, rerank_service = ChatRepository(), ChatRerankService.from_env(llm)
    return ChatRecommendationService(
        ChatCriteriaService(llm),
        TasteProfileService(taste_repository, recommendation_repository),
        taste_repository,
        chat_repository,
        recommendation_repository,
        rerank_service=rerank_service,
        series_service=ChatSeriesService(TvCatalogueRepository(), chat_repository, rerank_service),
    )


def get_chat_quota() -> ChatQuota:
    return chat_quota


@chat_router.post("/recommendations", response_model=ChatRecommendationResponse)
def chat_recommendations(
    body: ChatCriteriaRequest,
    user_id: str = Depends(check_jwt_token),
    include_adult: bool = Depends(get_adult_content),
    llm: LlmClient = Depends(get_llm_client),
    service: ChatRecommendationService = Depends(get_chat_recommendation_service),
    quota: ChatQuota = Depends(get_chat_quota),
):
    """Le chat : une demande en langage naturel -> 5 films du catalogue, classés et expliqués."""
    if not llm.enabled:
        raise HTTPException(status_code=503, detail="L'assistant n'est pas activé.")
    if not quota.consume(user_id):
        raise HTTPException(status_code=429, detail="Tu as atteint la limite de messages pour aujourd'hui. Reviens demain !")
    try:
        return service.recommend(user_id, body.message, body.history, include_adult)
    except LlmError:
        raise HTTPException(status_code=503, detail="L'assistant est momentanément indisponible, réessaie dans un instant.")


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
