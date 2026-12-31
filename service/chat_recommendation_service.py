"""Étape ② du chat : critères + profil de goûts -> 5 vrais films du catalogue, classés et expliqués.

Le LLM intervient à l'étape ① (extraction des critères). Ici les films viennent de la base,
le classement combine l'algorithme existant (SVD/ALS), le profil de goûts et la demande, et
l'explication est générée par des modèles de phrases.

Option (LLM_RERANK_ENABLED) : étape ② bis, le LLM choisit les 5 films parmi une présélection
de 20 en lisant leurs résumés (voir chat_rerank_service). Sans réponse exploitable, on garde ce classement.
"""
import math
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

from domain.interfaces.repositories.i_chat_repository import IChatRepository
from domain.interfaces.repositories.i_recommendation_repository import IRecommendationRepository
from domain.interfaces.repositories.i_taste_profile_repository import ITasteProfileRepository
from domain.interfaces.services.i_chat_criteria_service import IChatCriteriaService
from domain.interfaces.services.i_taste_profile_service import ITasteProfileService
from domain.models.chat import ChatCriteria, ChatMessage, ChatMovie, ChatRecommendationResponse
from domain.models.emotion import EMOTION_GENRES, Emotion
from domain.models.movie_recommendation import MovieRecommendation
from domain.models.taste_profile import TasteProfile
from service.chat_rerank_service import POOL_SIZE, ChatRerankService, RerankCandidate
from service.ml_state import get_ml

RESULT_COUNT = 5
MIN_RESULTS = 3
CATALOGUE_TTL_SECONDS = 600
ACTOR_JOB_ID, DIRECTOR_JOB_ID = 96, 537
HORROR, WAR, ACTION = 27, 10752, 28
DOCUMENTARY, TV_MOVIE = 99, 10770
EXCLUDED_BY_DEFAULT = {DOCUMENTARY, TV_MOVIE}   # proposés seulement si le genre est demandé
ANCHOR_MIN_SIMILARITY = 3.0   # ex. même réalisateur, ou 2 mots-clés + 2 genres en commun avec le film cité
RECENT_WIDEN_STEPS = (3, 7)   # « récent » sans assez de films : +3 ans, puis +7 ans (ex. depuis 2023 -> 2020 -> 2016)
SHORTER_MARGIN = 15           # « plus court » = au moins 15 min de moins que le film cité
MAX_SAME_REASON = 2           # une même raison de profil n'est répétée que sur 2 films
ANIMATION = 16
MAX_ANIMATION = 2             # sans demande explicite : au plus 2 films d'animation sur 5, pour varier

# Poids du score final selon la nouveauté demandée : (goûts appris, affinité profil, demande, popularité)
NOVELTY_WEIGHTS = {
    "familier": (0.35, 0.30, 0.30, 0.05),
    "equilibre": (0.30, 0.15, 0.40, 0.15),
    "surprise": (0.20, 0.05, 0.45, 0.30),   # popularité inversée : on favorise les films moins connus
}
POPULAR_WEIGHTS = (0.15, 0.10, 0.25, 0.50)   # « les plus connus » : la popularité d'abord
SIMILARITY = {"keyword": 1.0, "genre": 0.5, "actor": 2.0, "director": 4.0}

OFF_TOPIC_REPLY = ("Je suis là pour t'aider à choisir un film ou une série. Dis-moi par exemple l'ambiance que tu cherches, "
                   "un acteur, une époque ou un film que tu as aimé.")
# Phrases d'ambiance (dernier recours) : plusieurs formulations qui alternent
EMOTION_REASONS = {
    Emotion.FRISSON: ["L'ambiance frisson que tu cherches", "Du suspense comme tu veux", "De quoi frissonner"],
    Emotion.ADRENALINE: ["De l'action comme tu veux", "Ça ne s'arrête jamais", "Adrénaline garantie"],
    Emotion.EMERVEILLEMENT: ["De quoi s'émerveiller", "Un vrai spectacle", "Pour en prendre plein les yeux"],
    Emotion.RIRE: ["Pour bien rire", "Bonne humeur assurée", "De quoi se détendre"],
    Emotion.ROMANTISME: ["Une belle histoire d'amour", "Pour une soirée romantique", "Plein de tendresse"],
    Emotion.MELANCOLIE: ["Un film qui touche", "Prévois les mouchoirs", "Plein d'émotion"],
    Emotion.REFLEXION: ["Un film qui fait réfléchir", "De quoi en discuter après", "Un film qui marque"],
    Emotion.NOSTALGIE: ["Un parfum de nostalgie", "Un retour en arrière", "Comme un vieux souvenir"],
}

# Genre principal d'un film, pour le décrire : « Drame de John Carney »
GENRE_LABELS = {
    27: "Film d'horreur", 53: "Thriller", 9648: "Film à suspense", 80: "Polar", 28: "Film d'action",
    12: "Film d'aventure", 878: "Film de science-fiction", 14: "Film fantastique", 16: "Film d'animation",
    35: "Comédie", 10749: "Romance", 10402: "Film musical", 18: "Drame", 36: "Film historique",
    10752: "Film de guerre", 37: "Western", 10751: "Film familial", 99: "Documentaire",
}
FEMININE_LABELS = {"Comédie", "Romance"}
# Du plus spécifique au plus général : « Film musical » dit plus de choses que « Drame »
GENRE_PRIORITY = [27, 16, 37, 10752, 878, 10402, 9648, 80, 53, 14, 10749, 35, 36, 12, 28, 10751, 99, 18]
LANGUAGE_ADJECTIVES = {"fr": "français", "en": "en anglais", "ja": "japonais", "ko": "coréens", "es": "en espagnol",
                       "it": "italiens", "de": "allemands", "hi": "indiens", "zh": "chinois"}
EMOTION_PHRASES = {
    Emotion.FRISSON: {"douce": "qui font frissonner sans être trop effrayants", "normale": "qui donnent des frissons",
                      "forte": "vraiment flippants"},
    Emotion.ADRENALINE: "pleins d'adrénaline",
    Emotion.EMERVEILLEMENT: "qui émerveillent",
    Emotion.RIRE: "pour bien rire",
    Emotion.ROMANTISME: "romantiques",
    Emotion.MELANCOLIE: "émouvants",
    Emotion.REFLEXION: "qui font réfléchir",
    Emotion.NOSTALGIE: "qui rappellent des souvenirs",
}

_catalogue_cache: Dict[bool, Tuple[float, List[MovieRecommendation]]] = {}
_catalogue_lock = threading.Lock()


def de(text: str) -> str:
    """« de Interstellar » -> « d'Interstellar »."""
    return f"d'{text}" if text[:1].lower() in "aeiouyhâéèêîôû" else f"de {text}"


def franchise_key(title: str) -> str:
    """« Step Up 2: The Streets », « Step Up Revolution » -> « step up » : un film par saga."""
    base = re.split(r"[:\-–(]", title.lower())[0]
    words = [w for w in re.findall(r"[a-zà-ÿ']+", base) if w not in {"the", "le", "la", "les", "a", "an"}]
    return " ".join(words[:2])


def _people(movie: MovieRecommendation, job_id: int) -> Set[int]:
    return {c["person_id"] for c in movie.credits if c.get("job_id") == job_id}


def _normalize(scores: Dict[int, float]) -> Dict[int, float]:
    top = max(scores.values(), default=0)
    return {k: (v / top if top > 0 else 0.0) for k, v in scores.items()}


def similarity(anchor: MovieRecommendation, movie: MovieRecommendation) -> float:
    return (len(set(anchor.keywords) & set(movie.keywords)) * SIMILARITY["keyword"]
            + len(set(anchor.genres) & set(movie.genres)) * SIMILARITY["genre"]
            + len(_people(anchor, ACTOR_JOB_ID) & _people(movie, ACTOR_JOB_ID)) * SIMILARITY["actor"]
            + len(_people(anchor, DIRECTOR_JOB_ID) & _people(movie, DIRECTOR_JOB_ID)) * SIMILARITY["director"])


@dataclass
class _Context:
    criteria: ChatCriteria
    profile: TasteProfile
    people: Dict[int, str] = field(default_factory=dict)          # personnes demandées : id -> nom
    anchors: List[MovieRecommendation] = field(default_factory=list)
    theme_ids: Set[int] = field(default_factory=set)
    available: Optional[Set[int]] = None                           # films sur les plateformes de l'utilisateur
    # Niveaux de disponibilité, du plus strict au plus large : [("mine", …), ("any", …)] ; vide = pas de filtre
    availability: List[Tuple[str, Set[int]]] = field(default_factory=list)
    availability_level: int = 0
    runtimes: Dict[int, int] = field(default_factory=dict)
    max_runtime: Optional[int] = None                              # durée max effective (demandée ou calculée)
    year_min: Optional[int] = None                                 # année min effective (élargie pour « récent »)
    languages: Dict[int, str] = field(default_factory=dict)        # langue originale, si demandée
    person_names: Dict[int, str] = field(default_factory=dict)    # noms des réalisateurs des films choisis
    notes: List[str] = field(default_factory=list)
    relaxed: List[str] = field(default_factory=list)


class ChatRecommendationService:
    def __init__(
        self,
        criteria_service: IChatCriteriaService,
        taste_service: ITasteProfileService,
        taste_repository: ITasteProfileRepository,
        chat_repository: IChatRepository,
        recommendation_repository: IRecommendationRepository,
        ml_provider: Callable = get_ml,
        rerank_service: Optional[ChatRerankService] = None,
        series_service=None,
    ):
        self.criteria_service = criteria_service
        self.taste_service = taste_service
        self.taste_repository = taste_repository
        self.chat_repository = chat_repository
        self.recommendation_repository = recommendation_repository
        self.ml_provider = ml_provider
        self.rerank_service = rerank_service
        self.series_service = series_service   # ChatSeriesService : demandes de séries

    # ---------------------------------------------------------------- API
    def recommend(self, user_id: str, message: str, history: List[ChatMessage] | None = None,
                  include_adult: bool = False) -> ChatRecommendationResponse:
        started = time.perf_counter()
        criteria = self.criteria_service.extract(message, history)
        if criteria.off_topic:
            return ChatRecommendationResponse(reply=OFF_TOPIC_REPLY, criteria=criteria,
                                              duration_ms=int((time.perf_counter() - started) * 1000))
        if criteria.media_type == "tv" and self.series_service:
            return self.series_service.recommend(user_id, message, criteria, include_adult,
                                                 lambda: int((time.perf_counter() - started) * 1000))

        catalogue = self._catalogue(include_adult)
        by_id = {m.id: m for m in catalogue}
        ctx = self._context(user_id, criteria, by_id)

        seen = self._seen_ids(user_id) | {a.id for a in ctx.anchors}
        candidates = self._filter(catalogue, ctx, seen)
        scores = self._score(user_id, candidates, ctx)
        llm_reasons: Dict[int, str] = {}
        if self.rerank_service and self.rerank_service.enabled:
            pool = self._pick(candidates, scores, ctx, count=POOL_SIZE)
            chosen, llm_reasons = self._rerank(message, pool, ctx)
        else:
            chosen = self._pick(candidates, scores, ctx)

        runtimes = ctx.runtimes or self.chat_repository.get_runtimes([m.id for m in chosen])
        director_ids = list({p for m in chosen for p in _people(m, DIRECTOR_JOB_ID)})
        ctx.person_names = self.taste_repository.get_person_names(director_ids) if director_ids else {}
        used: Dict[str, int] = {}
        movies = [
            ChatMovie(id=m.id, title=m.title, poster_path=m.poster_path, release_year=m.release_year,
                      runtime=runtimes.get(m.id), reasons=self._final_reasons(m, ctx, scores.get(m.id), used, llm_reasons))
            for m in chosen
        ]
        return ChatRecommendationResponse(
            reply=self._reply(ctx, len(movies)), movies=movies, criteria=criteria, relaxed=ctx.relaxed,
            reranked=bool(llm_reasons), duration_ms=int((time.perf_counter() - started) * 1000),
        )

    # ------------------------------------------------------- étape ② bis
    def _rerank(self, message: str, pool: List[MovieRecommendation],
                ctx: _Context) -> Tuple[List[MovieRecommendation], Dict[int, str]]:
        """Le LLM choisit parmi la présélection ; sinon (ou en complément) l'ordre du back."""
        fallback = self._limit_animation(pool, ctx)
        overviews = self.chat_repository.get_overviews([m.id for m in pool])
        candidates = [
            RerankCandidate(m.id, m.title or "", m.release_year,
                            [GENRE_LABELS[g] for g in GENRE_PRIORITY if g in m.genres][:3], overviews[m.id])
            for m in pool if overviews.get(m.id)
        ]
        picked = self.rerank_service.rerank(message, candidates, RESULT_COUNT)
        if not picked:
            return fallback, {}
        by_id = {m.id: m for m in pool}
        chosen = [by_id[movie_id] for movie_id, _ in picked]
        for m in fallback:   # le LLM en a rendu moins de 5 : on complète avec le classement du back
            if len(chosen) == RESULT_COUNT:
                break
            if m not in chosen:
                chosen.append(m)
        return chosen, dict(picked)

    @staticmethod
    def _limit_animation(pool: List[MovieRecommendation], ctx: _Context) -> List[MovieRecommendation]:
        """Les 5 premiers de la présélection, avec la même limite d'animation que _pick."""
        if ANIMATION in ctx.criteria.genre_ids:
            return pool[:RESULT_COUNT]
        live = [m for m in pool if ANIMATION not in m.genres]
        animated = [m for m in pool if ANIMATION in m.genres]
        kept = set(m.id for m in (live + animated[:MAX_ANIMATION])[:RESULT_COUNT])
        if len(kept) < RESULT_COUNT:
            kept |= {m.id for m in animated[MAX_ANIMATION:MAX_ANIMATION + RESULT_COUNT - len(kept)]}
        return [m for m in pool if m.id in kept]

    def _final_reasons(self, m: MovieRecommendation, ctx: _Context, score: Optional[Dict[str, float]],
                       used: Dict[str, int], llm_reasons: Dict[int, str]) -> List[str]:
        reasons = self._reasons(m, ctx, score, used)
        llm_reason = llm_reasons.get(m.id)
        if not llm_reason:
            return reasons
        # La raison du LLM (tirée du résumé) d'abord, puis le lien avec la demande ou les goûts
        return [llm_reason] + [r for r in reasons[:1] if r.lower() != llm_reason.lower()]

    # ---------------------------------------------------------- données
    def _catalogue(self, include_adult: bool) -> List[MovieRecommendation]:
        with _catalogue_lock:
            cached = _catalogue_cache.get(include_adult)
            if cached and time.monotonic() - cached[0] < CATALOGUE_TTL_SECONDS:
                return cached[1]
        movie_ids = list(self.recommendation_repository.get_movie_genres())
        movies = self.recommendation_repository.find_candidates(movie_ids, include_adult)
        with _catalogue_lock:
            _catalogue_cache[include_adult] = (time.monotonic(), movies)
        return movies

    def _seen_ids(self, user_id: str) -> Set[int]:
        signals = self.taste_repository.get_user_signals(user_id)
        seen = set(signals.get("ratings") or {})
        for key in ("favorites", "history", "likes", "dislikes"):
            seen.update(signals.get(key) or [])
        return seen

    def _context(self, user_id: str, criteria: ChatCriteria, by_id: Dict[int, MovieRecommendation]) -> _Context:
        ctx = _Context(criteria=criteria, profile=self.taste_service.build_profile(user_id),
                       max_runtime=criteria.max_runtime, year_min=criteria.year_min)

        resolved_people = self.chat_repository.resolve_people(criteria.people)
        ctx.people = {person_id: name for person_id, name in resolved_people.values()}
        for name in criteria.people:
            if name not in resolved_people:
                ctx.notes.append(f"Je n'ai pas trouvé {name} dans notre catalogue.")

        resolved_titles = self.chat_repository.resolve_titles(criteria.similar_to)
        ctx.anchors = [by_id[movie_id] for movie_id, _ in resolved_titles.values() if movie_id in by_id]
        for title in criteria.similar_to:
            if title not in resolved_titles:
                ctx.notes.append(f"Je n'ai pas trouvé « {title} » dans notre catalogue.")

        ctx.theme_ids = set(self.chat_repository.resolve_keywords(criteria.themes).values())

        # Par défaut, seulement des films qu'on peut regarder : sur ses plateformes, sinon en streaming.
        # Sans données de disponibilité en base (table media_media_provider vide), pas de filtre.
        if not criteria.in_cinema:
            streamable = self.chat_repository.get_streamable_movie_ids()
            if not streamable:
                if criteria.on_my_platforms:
                    ctx.notes.append("Je ne peux pas encore vérifier la disponibilité sur les plateformes.")
            else:
                has_providers, available = self.chat_repository.get_available_movie_ids(user_id)
                if has_providers:
                    ctx.available = available
                    ctx.availability.append(("mine", available))
                elif criteria.on_my_platforms:
                    ctx.notes.append("Choisis tes plateformes dans ton profil pour que je filtre ce qui est dispo.")
                ctx.availability.append(("any", streamable))

        if criteria.original_language or criteria.exclude_language:
            ctx.languages = self.chat_repository.get_original_languages()
        if criteria.max_runtime or (criteria.shorter and ctx.anchors):
            ctx.runtimes = self.chat_repository.get_runtimes(list(by_id))
        if criteria.shorter and ctx.anchors and not criteria.max_runtime:
            anchor_runtimes = [ctx.runtimes[a.id] for a in ctx.anchors if a.id in ctx.runtimes]
            if anchor_runtimes:
                ctx.max_runtime = min(anchor_runtimes) - SHORTER_MARGIN
        return ctx

    # ---------------------------------------------------------- filtres
    def _filter(self, catalogue: List[MovieRecommendation], ctx: _Context, seen: Set[int]) -> List[MovieRecommendation]:
        c = ctx.criteria
        genre_ids = set(c.genre_ids)
        people_ids = set(ctx.people)
        emotion_rule = EMOTION_GENRES.get(c.emotion) if c.emotion else None

        def strict(m: MovieRecommendation, check_emotion: bool = True) -> bool:
            if m.id in seen:
                return False
            genres = set(m.genres)
            if genres & EXCLUDED_BY_DEFAULT and not genres & genre_ids:
                return False
            # Genres principaux de l'émotion exigés (pas le « filet de sécurité » de l'algorithme d'accueil)
            if check_emotion and emotion_rule and not emotion_rule.matches(genres):
                return False
            if (ctx.year_min or c.year_max) and m.release_year is None:
                return False
            if ctx.year_min and m.release_year < ctx.year_min:
                return False
            if c.year_max and m.release_year > c.year_max:
                return False
            if ctx.max_runtime and not (0 < ctx.runtimes.get(m.id, 0) <= ctx.max_runtime):
                return False
            if genre_ids and not genres & genre_ids:
                return False
            if c.original_language and ctx.languages.get(m.id) != c.original_language:
                return False
            if c.exclude_language and ctx.languages.get(m.id) == c.exclude_language:
                return False
            if c.no_animation and ANIMATION in genres:
                return False
            if people_ids and not people_ids & {cr["person_id"] for cr in m.credits}:
                return False
            return True

        base = [m for m in catalogue if strict(m)]

        def with_anchors(movies):
            if not ctx.anchors:
                return movies
            return [m for m in movies if max(similarity(a, m) for a in ctx.anchors) >= ANCHOR_MIN_SIMILARITY]

        def with_themes(movies):
            return [m for m in movies if set(m.keywords) & ctx.theme_ids] if ctx.theme_ids else movies

        def with_platforms(movies):
            if ctx.availability_level >= len(ctx.availability):
                return movies
            allowed = ctx.availability[ctx.availability_level][1]
            return [m for m in movies if m.id in allowed]

        # Du plus important au moins important : on élargit d'abord la disponibilité (ses plateformes,
        # puis tout le streaming, puis tout le catalogue), puis le thème, puis la ressemblance
        result = with_platforms(with_themes(with_anchors(base)))
        while len(result) < MIN_RESULTS and ctx.availability_level < len(ctx.availability):
            level_name = ctx.availability[ctx.availability_level][0]
            ctx.relaxed.append("plateformes" if level_name == "mine" else "streaming")
            ctx.availability_level += 1
            result = with_platforms(with_themes(with_anchors(base)))
        if len(result) < MIN_RESULTS and ctx.theme_ids:
            result = with_platforms(with_anchors(base))
            ctx.relaxed.append("thèmes")
        if len(result) < MIN_RESULTS and ctx.anchors:
            result = with_platforms(base)
            ctx.relaxed.append("ressemblance")
        if len(result) < MIN_RESULTS and c.recent and c.year_min:
            # « Nouveauté », « récent » : le catalogue a peu de films très récents, on remonte un peu le temps
            for step in RECENT_WIDEN_STEPS:
                ctx.year_min = c.year_min - step
                base = [m for m in catalogue if strict(m)]
                result = with_platforms(with_themes(with_anchors(base)))
                if len(result) >= MIN_RESULTS:
                    break
            ctx.relaxed.append("récent")
        if len(result) < MIN_RESULTS and emotion_rule:
            # Demande combinée (ex. dinosaures + histoire d'amour, dessin animé des années 80 + rire) :
            # on garde les autres critères et on classe en priorité les films qui correspondent le mieux
            # à l'émotion, au lieu de ne proposer qu'un ou deux films
            loose = [m for m in catalogue if strict(m, check_emotion=False)]
            subject = with_platforms(with_themes(with_anchors(loose)))
            if len(subject) > len(result):
                result = subject
                ctx.relaxed.append("émotion")
        return result

    # ---------------------------------------------------------- score
    def _score(self, user_id: str, movies: List[MovieRecommendation], ctx: _Context) -> Dict[int, Dict[str, float]]:
        if not movies:
            return {}
        ids = [m.id for m in movies]
        c = ctx.criteria

        taste: Dict[int, float] = {i: 0.0 for i in ids}
        ml = self.ml_provider()
        if ml and getattr(ml, "is_trained", False):
            svd, als = ml.predict_svd_batch(user_id, ids), ml.predict_als(user_id, ids)
            taste = {i: (svd.get(i, 0.0) + als.get(i, 0.0)) / 2 for i in ids}
        taste = _normalize(taste)

        actor_w = {a.id: a.weight for a in ctx.profile.actors}
        director_w = {d.id: d.weight for d in ctx.profile.directors}
        keyword_w = {k.id: k.weight for k in ctx.profile.keywords}
        affinity = _normalize({
            m.id: (sum(actor_w.get(p, 0) for p in _people(m, ACTOR_JOB_ID))
                   + 1.5 * sum(director_w.get(p, 0) for p in _people(m, DIRECTOR_JOB_ID))
                   + 0.5 * sum(keyword_w.get(k, 0) for k in m.keywords))
            for m in movies
        })

        anchor_sim = _normalize({m.id: max((similarity(a, m) for a in ctx.anchors), default=0.0) for m in movies})
        popularity = _normalize({m.id: math.log1p(m.popularity or 0) for m in movies})
        emotion_fit: Dict[int, float] = {}
        if c.emotion:
            rule = EMOTION_GENRES[c.emotion]
            emotion_fit = _normalize({m.id: float(rule.affinity(set(m.genres))[0]) for m in movies})

        w_taste, w_affinity, w_match, w_pop = POPULAR_WEIGHTS if c.popular else NOVELTY_WEIGHTS[c.novelty]
        scores: Dict[int, Dict[str, float]] = {}
        for m in movies:
            parts = []
            if ctx.theme_ids:
                parts.append(len(set(m.keywords) & ctx.theme_ids) / len(ctx.theme_ids))
            if ctx.anchors:
                parts.append(anchor_sim[m.id])
            if c.emotion:
                parts.append(emotion_fit[m.id])
            match = sum(parts) / len(parts) if parts else 0.0
            match += self._intensity_bonus(m, c)
            pop = 1 - popularity[m.id] if c.novelty == "surprise" and not c.popular else popularity[m.id]
            total = w_taste * taste[m.id] + w_affinity * affinity[m.id] + w_match * match + w_pop * pop
            scores[m.id] = {"total": total, "taste": taste[m.id], "affinity": affinity[m.id], "anchor": anchor_sim[m.id]}
        return scores

    @staticmethod
    def _intensity_bonus(movie: MovieRecommendation, c: ChatCriteria) -> float:
        genres = set(movie.genres)
        if c.intensity == "douce":
            return -0.5 if genres & {HORROR, WAR} else 0.0
        if c.intensity == "forte":
            strong = {HORROR} if c.emotion == Emotion.FRISSON else {ACTION, WAR} if c.emotion == Emotion.ADRENALINE else set()
            return 0.3 if genres & strong else 0.0
        return 0.0

    def _pick(self, movies: List[MovieRecommendation], scores: Dict[int, Dict[str, float]], ctx: _Context,
              count: int = RESULT_COUNT) -> List[MovieRecommendation]:
        ranked = sorted(movies, key=lambda m: (scores[m.id]["total"], m.popularity or 0), reverse=True)
        # Diversité : un film par réalisateur (sauf personne demandée) et par saga ; sans demande
        # explicite d'animation, au plus MAX_ANIMATION dessins animés, le reste en prises de vue réelles
        diversify = not ctx.people
        limit_animation = ANIMATION not in ctx.criteria.genre_ids

        def select(allow_extra_animation: bool, chosen: List[MovieRecommendation]) -> List[MovieRecommendation]:
            directors = {d for m in chosen for d in _people(m, DIRECTOR_JOB_ID)}
            franchises = {franchise_key(m.title or "") for m in chosen}
            animated = sum(ANIMATION in m.genres for m in chosen)
            for m in ranked:
                if len(chosen) == count:
                    break
                if m in chosen:
                    continue
                movie_directors = _people(m, DIRECTOR_JOB_ID)
                franchise = franchise_key(m.title or "")
                if diversify and movie_directors & directors:
                    continue
                if franchise and franchise in franchises:
                    continue
                is_animated = ANIMATION in m.genres
                if limit_animation and is_animated and animated >= MAX_ANIMATION and not allow_extra_animation:
                    continue
                chosen.append(m)
                directors |= movie_directors
                franchises.add(franchise)
                animated += is_animated
            return chosen

        # Présélection pour le LLM : pas de limite d'animation ici, elle s'applique au choix final
        chosen = select(count > RESULT_COUNT, [])
        if len(chosen) < count:
            chosen = select(True, chosen)   # pas assez de films en prises de vue réelles : on complète
        # Garder l'ordre du classement
        order = {m.id: i for i, m in enumerate(ranked)}
        return sorted(chosen, key=lambda m: order[m.id])

    # ---------------------------------------------------------- textes
    def _reasons(self, m: MovieRecommendation, ctx: _Context, score: Optional[Dict[str, float]],
                 used: Optional[Dict[str, int]] = None) -> List[str]:
        """1 à 3 raisons, de la plus spécifique à la plus générale.

        1. ce qui répond à la demande (personne, film cité, thème, plateformes) ;
        2. le lien avec les goûts (une même personne au plus sur MAX_SAME_REASON films, formulation variée) ;
        3. la description du film (genre principal + réalisateur), propre à chaque film ;
        4. en dernier recours, une phrase d'ambiance (formulations qui alternent).
        """
        used = used if used is not None else {}
        reasons: List[str] = []
        actors, directors = _people(m, ACTOR_JOB_ID), _people(m, DIRECTOR_JOB_ID)
        c = ctx.criteria

        # 1. La demande
        for person_id, name in ctx.people.items():
            if person_id in directors:
                reasons.append(f"Réalisé par {name}")
            elif person_id in actors:
                reasons.append(f"Avec {name}")
        for anchor in ctx.anchors:
            if similarity(anchor, m) > 0 and score and score["anchor"] >= 0.5:
                reasons.append(f"Dans l'esprit {de(anchor.title)}")
                break
        if ctx.theme_ids and set(m.keywords) & ctx.theme_ids:
            reasons.append("En plein dans le thème demandé")
        if ctx.available is not None and m.id in ctx.available:
            reasons.append("Disponible sur tes plateformes")

        # 2. Les goûts
        taste_reason = None
        for d in ctx.profile.directors:
            if d.id in directors and d.id not in ctx.people:
                taste_reason = self._taste_phrase(f"director:{d.id}", d.name, d.count, used, director=True)
                if taste_reason:
                    break
        if not taste_reason:
            for a in ctx.profile.actors:
                if a.id in actors and a.id not in ctx.people:
                    taste_reason = self._taste_phrase(f"actor:{a.id}", a.name, a.count, used)
                    if taste_reason:
                        break
        if taste_reason:
            reasons.append(taste_reason)
        elif score and score["taste"] >= 0.75 and used.get("taste", 0) < MAX_SAME_REASON:
            used["taste"] = used.get("taste", 0) + 1
            reasons.append("Très proche de tes goûts")

        # 3. La description du film (toujours différente d'un film à l'autre)
        if len(reasons) < 2:
            already_named = {d for d in directors if any(ctx.person_names.get(d, "\0") in r for r in reasons)}
            description = self._describe(m, ctx, directors - already_named, used)
            if description:
                reasons.append(description)

        # 4. L'ambiance, en dernier recours
        if not reasons and c.emotion:
            phrases = EMOTION_REASONS[c.emotion]
            index = used.get("emotion", 0)
            used["emotion"] = index + 1
            reasons.append(phrases[index % len(phrases)])
        if not reasons:
            reasons.append("Correspond à ta demande")
        return reasons[:3]

    @staticmethod
    def _taste_phrase(key: str, name: str, count: int, used: Dict[str, int], director: bool = False) -> Optional[str]:
        times = used.get(key, 0)
        if times >= MAX_SAME_REASON:
            return None
        used[key] = times + 1
        if times == 0:
            return f"{'De' if director else 'Avec'} {name} ({count} de tes films aimés)"
        return f"Encore {name}, une valeur sûre pour toi"

    @staticmethod
    def _describe(m: MovieRecommendation, ctx: _Context, directors: Set[int], used: Dict[str, int]) -> Optional[str]:
        """Genre secondaire + réalisateur. Le genre déjà demandé (ex. suspense pour un frisson) n'apporte rien :
        on décrit le film par ce qui le distingue (« Film de science-fiction de Vincenzo Natali »)."""
        c = ctx.criteria
        requested = set(c.genre_ids) | (set(EMOTION_GENRES[c.emotion].core) if c.emotion else set())
        genres = set(m.genres)
        secondary = [g for g in GENRE_PRIORITY if g in genres and g not in requested]
        label = GENRE_LABELS.get(secondary[0]) if secondary else None
        director = next((ctx.person_names[d] for d in sorted(directors) if d in ctx.person_names), None)

        # Tournures qui alternent quand un même genre revient
        key = f"describe:{label}"
        variant = used.get(key, 0)
        used[key] = variant + 1
        if label and director:
            noun = label[0].lower() + label[1:]
            feminine = label in FEMININE_LABELS
            article, signed = ("Une", "signée") if feminine else ("Un", "signé")
            templates = [f"{label} {de(director)}", f"{article} {noun} {signed} {director}", f"Réalisé par {director}"]
            return templates[variant % len(templates)]
        if director:
            return f"Un film {de(director)}"
        if label and m.release_year:
            return f"{label} sorti en {m.release_year}"
        if m.release_year:
            return f"Sorti en {m.release_year}"
        return label

    @staticmethod
    def _has_criteria(ctx: _Context) -> bool:
        c = ctx.criteria
        return bool(c.emotion or c.genres or c.year_min or c.year_max or ctx.max_runtime or ctx.people
                    or ctx.anchors or ctx.theme_ids or c.original_language or c.exclude_language
                    or c.popular or c.no_animation
                    or c.novelty != "equilibre")

    def _reply(self, ctx: _Context, count: int) -> str:
        c = ctx.criteria
        if count == 0:
            return " ".join(["Je n'ai trouvé aucun film qui corresponde à tout ça, ou tu les as déjà vus.",
                             "Essaie d'élargir un peu ta demande."] + ctx.notes)
        parts = []
        if c.emotion and "émotion" not in ctx.relaxed:
            phrase = EMOTION_PHRASES[c.emotion]
            parts.append(phrase[c.intensity] if isinstance(phrase, dict) else phrase)
        if c.exclude_language == "fr":
            parts.append("étrangers")
        if c.original_language:
            parts.append(LANGUAGE_ADJECTIVES.get(c.original_language, f"en langue « {c.original_language} »"))
        if ctx.people:
            parts.append("autour de " + " et ".join(ctx.people.values()))
        if ctx.anchors:
            parts.append("dans l'esprit " + de(" et ".join(a.title for a in ctx.anchors)))
        if ctx.theme_ids and "thèmes" not in ctx.relaxed:
            parts.append("sur le thème demandé")
        if c.year_min and c.year_max:
            if c.year_min % 10 == 0 and c.year_max == c.year_min + 9:
                parts.append(f"des années {c.year_min % 100:02d}" if c.year_min < 2000 else f"des années {c.year_min}")
            else:
                parts.append(f"sortis entre {c.year_min} et {c.year_max}")
        elif ctx.year_min:
            parts.append(f"sortis depuis {ctx.year_min}")
        elif c.year_max:
            parts.append(f"sortis avant {c.year_max}")
        if ctx.max_runtime:
            parts.append(f"de moins de {ctx.max_runtime // 60} h {ctx.max_runtime % 60:02d}")
        level = ctx.availability[ctx.availability_level][0] if ctx.availability_level < len(ctx.availability) else None
        if level == "mine":
            parts.append("dispos sur tes plateformes")
        elif level == "any":
            parts.append("disponibles en streaming")

        noun = "film" if count == 1 else "films"
        start = "Pour te surprendre, voici" if c.novelty == "surprise" else "Voici"
        sentence = f"{start} {count} {noun} " + (", ".join(parts) if parts else "choisis selon tes goûts") + "."
        notes = list(ctx.notes)
        if not self._has_criteria(ctx):
            notes.insert(0, "Je n'ai pas reconnu de critère précis dans ta demande. Essaie avec une ambiance, "
                            "un genre, une époque, un acteur ou un film que tu as aimé.")
        if "plateformes" in ctx.relaxed:
            notes.append("Je n'en ai pas trouvé assez sur tes plateformes : j'ai ajouté des films dispos ailleurs en streaming.")
        if "streaming" in ctx.relaxed:
            notes.append("J'ai dû ajouter des films qui ne sont pas encore disponibles en streaming.")
        if "thèmes" in ctx.relaxed:
            notes.append("Peu de films collent exactement au thème, j'ai élargi un peu.")
        if "ressemblance" in ctx.relaxed:
            notes.append("Peu de films ressemblent vraiment à celui-là, j'ai élargi un peu.")
        if "récent" in ctx.relaxed:
            notes.append("Il y a peu de nouveautés de ce genre dans notre catalogue, j'ai remonté un peu le temps.")
        if "émotion" in ctx.relaxed:
            notes.append("Peu de films combinent tout ça : voici les plus proches, les plus correspondants en premier.")
        if count < MIN_RESULTS:
            notes.append("Je n'ai pas trouvé plus de films qui correspondent et que tu n'as pas déjà vus.")
        return " ".join([sentence] + notes)
