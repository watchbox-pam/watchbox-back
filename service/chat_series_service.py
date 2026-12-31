"""Chat de recommandation, côté séries : critères -> 5 séries du catalogue, classées et expliquées.

Appelé par ChatRecommendationService quand la demande parle de séries (critère media_type « tv »).
Même principe que les films, en plus simple (pas de modèle SVD/ALS pour les séries) :
1. filtres stricts : genres, ambiance, époque, acteurs/créateurs, « comme … », thèmes, langue,
   disponibilité ; s'il reste moins de 3 séries, on assouplit dans l'ordre (thèmes, plateformes,
   époque, genres, ambiance) et on le dit ;
2. score = goûts (séries aimées) + adéquation à la demande + popularité, selon la nouveauté demandée ;
3. option : le LLM choisit les 5 parmi 20 en lisant les résumés (même service que les films).
"""
import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

from domain.models.chat import ChatCriteria, ChatMovie, ChatRecommendationResponse
from domain.models.emotion import Emotion
from domain.models.tv_item import TvItem
from service.chat_rerank_service import POOL_SIZE, ChatRerankService, RerankCandidate
from service.home_series_themes_service import EXCLUDED_GENRES, combine_tv_signals
from service.series_recommendation_service import SeriesRecommendationService, _taste_score, _tastes

RESULT_COUNT, MIN_RESULTS = 5, 3
RECENT_WIDEN_STEPS = (3, 7)
SHORT_SEASONS = 2              # « courte », « mini-série » : 2 saisons maximum
ANCHOR_MIN_SIMILARITY = 2.5
SIMILARITY = {"keyword": 1.0, "genre": 0.5, "actor": 1.5, "creator": 4.0}
ANIMATION, DOCUMENTARY = 16, 99
MAX_ANIMATION = 2

# Genres films demandés -> genres séries TMDB (ou None = pas d'équivalent, géré à part)
GENRE_TO_TV = {
    "action": {10759}, "aventure": {10759}, "animation": {16}, "comedie": {35}, "crime": {80},
    "documentaire": {99}, "drame": {18}, "familial": {10751, 10762}, "fantastique": {10765},
    "science-fiction": {10765}, "histoire": {10768, 18}, "guerre": {10768}, "western": {37},
    "mystere": {9648}, "thriller": {9648, 80}, "horreur": {9648, 10765}, "musique": {18, 35},
    "romance": None,
}
TV_GENRE_LABELS = {
    10759: "Série d'action", 16: "Série d'animation", 35: "Comédie", 80: "Série policière", 99: "Docusérie",
    18: "Drame", 10751: "Série familiale", 10762: "Série pour enfants", 9648: "Série à suspense",
    10765: "Série de SF / fantastique", 10768: "Série de guerre et politique", 37: "Western",
}
TV_GENRE_PRIORITY = [16, 37, 10768, 10765, 9648, 80, 99, 10759, 35, 10751, 10762, 18]
NOVELTY_WEIGHTS = {   # (goûts, demande, popularité)
    "familier": (0.45, 0.40, 0.15),
    "equilibre": (0.30, 0.45, 0.25),
    "surprise": (0.20, 0.50, 0.30),   # popularité inversée
}
POPULAR_WEIGHTS = (0.15, 0.30, 0.55)
EMOTION_WORDS = {
    Emotion.FRISSON: "pleines de suspense", Emotion.ADRENALINE: "pleines d'action",
    Emotion.EMERVEILLEMENT: "qui émerveillent", Emotion.RIRE: "pour bien rire", Emotion.ROMANTISME: "romantiques",
    Emotion.MELANCOLIE: "émouvantes", Emotion.REFLEXION: "qui font réfléchir",
    Emotion.NOSTALGIE: "cultes d'il y a quelques années",
}
LANGUAGE_ADJECTIVES = {"fr": "françaises", "en": "en anglais", "ja": "japonaises", "ko": "coréennes",
                       "es": "en espagnol", "it": "italiennes", "de": "allemandes", "hi": "indiennes", "zh": "chinoises"}


@dataclass
class _SeriesContext:
    criteria: ChatCriteria
    people: Dict[int, str] = field(default_factory=dict)
    anchors: List[TvItem] = field(default_factory=list)
    theme_ids: Set[int] = field(default_factory=set)
    availability: List[Tuple[str, Set[int]]] = field(default_factory=list)
    level: Optional[str] = None
    year_min: Optional[int] = None
    notes: List[str] = field(default_factory=list)
    relaxed: List[str] = field(default_factory=list)


class ChatSeriesService:
    def __init__(self, catalogue_repository, chat_repository, rerank_service: Optional[ChatRerankService] = None,
                 emotion_service: Optional[SeriesRecommendationService] = None):
        self.catalogue_repository = catalogue_repository
        self.chat_repository = chat_repository
        self.rerank_service = rerank_service
        self.emotions = emotion_service or SeriesRecommendationService(catalogue_repository)

    def recommend(self, user_id: str, message: str, criteria: ChatCriteria, include_adult: bool,
                  elapsed_ms: Callable[[], int]) -> ChatRecommendationResponse:
        catalogue = self.catalogue_repository.get_catalogue()
        signals = self.catalogue_repository.get_user_tv_signals(user_id)
        prefs = combine_tv_signals(signals)
        ctx = self._context(user_id, criteria, catalogue)
        if criteria.emotion:
            self.emotions.prepare(criteria.emotion, catalogue)

        seen = set(prefs) | set(signals.get("watching") or []) | {a.id for a in ctx.anchors}
        base = [s for s in catalogue.values()
                if s.id not in seen and s.poster_path and (include_adult or not s.adult)
                and not EXCLUDED_GENRES & set(s.genres)
                and (DOCUMENTARY not in s.genres or "documentaire" in criteria.genres)
                and not (criteria.no_animation and ANIMATION in s.genres)
                and self._language_ok(s, criteria)
                and (not ctx.people or ctx.people.keys() & (set(s.actor_ids) | set(s.creator_ids)))]
        candidates = self._filter(base, ctx)

        genre_taste, actor_taste = _tastes(prefs, catalogue)
        scores = self._score(candidates, ctx, genre_taste, actor_taste)
        ranked = sorted(candidates, key=lambda s: scores[s.id], reverse=True)

        llm_reasons: Dict[int, str] = {}
        chosen = self._limit_animation(ranked, criteria, RESULT_COUNT)
        if self.rerank_service and self.rerank_service.enabled:
            pool = self._limit_animation(ranked, criteria, POOL_SIZE)
            chosen, llm_reasons = self._rerank(message, pool, chosen)

        series = [ChatMovie(id=s.id, title=s.name or "", poster_path=s.poster_path, release_year=s.first_air_year,
                            seasons=s.number_of_seasons, media_type="tv",
                            reasons=self._reasons(s, ctx, genre_taste, actor_taste, llm_reasons.get(s.id)))
                  for s in chosen]
        return ChatRecommendationResponse(reply=self._reply(ctx, len(series)), movies=series, criteria=criteria,
                                          relaxed=ctx.relaxed, reranked=bool(llm_reasons), duration_ms=elapsed_ms())

    # ------------------------------------------------------------ contexte
    def _context(self, user_id: str, c: ChatCriteria, catalogue: Dict[int, TvItem]) -> _SeriesContext:
        ctx = _SeriesContext(criteria=c, year_min=c.year_min)
        resolved = self.chat_repository.resolve_people(c.people)
        ctx.people = {pid: name for pid, name in resolved.values()}
        ctx.notes += [f"Je n'ai pas trouvé {n} dans notre catalogue." for n in c.people if n not in resolved]

        titles = self.chat_repository.resolve_tv_titles(c.similar_to)
        ctx.anchors = [catalogue[i] for i, _ in titles.values() if i in catalogue]
        ctx.notes += [f"Je n'ai pas trouvé la série « {t} » dans notre catalogue." for t in c.similar_to if t not in titles]
        ctx.theme_ids = set(self.chat_repository.resolve_keywords(c.themes).values())

        streamable = self.chat_repository.get_streamable_tv_ids()
        if streamable:
            has_providers, mine = self.chat_repository.get_available_tv_ids(user_id)
            if has_providers:
                ctx.availability.append(("mine", mine))
            elif c.on_my_platforms:
                ctx.notes.append("Choisis tes plateformes dans ton profil pour que je filtre ce qui est dispo.")
            ctx.availability.append(("any", streamable))
        elif c.on_my_platforms:
            ctx.notes.append("Je ne peux pas encore vérifier la disponibilité sur les plateformes.")
        return ctx

    @staticmethod
    def _language_ok(s: TvItem, c: ChatCriteria) -> bool:
        if c.original_language and s.original_language != c.original_language:
            return False
        return not (c.exclude_language and s.original_language == c.exclude_language)

    # ------------------------------------------------------------ filtres
    def _filter(self, base: List[TvItem], ctx: _SeriesContext) -> List[TvItem]:
        c = ctx.criteria
        wanted = [GENRE_TO_TV.get(g, set()) for g in c.genres]
        wants_romance = "romance" in c.genres

        def genres_all(s):
            genres = set(s.genres)
            return all(g & genres for g in wanted if g) and (not wants_romance or s.romance)

        def genres_any(s):
            genres = set(s.genres)
            return any(g & genres for g in wanted if g) or (wants_romance and s.romance)

        def years(s, year_min):
            y = s.first_air_year
            return bool(y) and (not year_min or y >= year_min) and (not c.year_max or y <= c.year_max)

        def anchored(s):
            return any(similarity(a, s) >= ANCHOR_MIN_SIMILARITY for a in ctx.anchors)

        # Filtres assouplissables, du plus facile à lâcher au plus important ; les genres et l'ambiance à part
        soft: List[Tuple[str, Callable[[TvItem], bool]]] = []
        if ctx.theme_ids:
            soft.append(("thèmes", lambda s: bool(ctx.theme_ids & set(s.keyword_ids))))
        if c.max_runtime:
            soft.append(("courte", lambda s: (s.number_of_seasons or 1) <= SHORT_SEASONS))
        if ctx.anchors:
            soft.append(("ressemblance", anchored))
        emotion_on = bool(c.emotion)
        genre_mode = ("all" if c.genres else None)
        available = ctx.availability[:]
        year_min = ctx.year_min
        widen = list(RECENT_WIDEN_STEPS) if c.recent and year_min else []

        def keep(s: TvItem) -> bool:
            if (c.year_min or c.year_max) and not years(s, year_min):
                return False
            if available and s.id not in available[0][1]:
                return False
            if genre_mode == "all" and not genres_all(s) or genre_mode == "any" and not genres_any(s):
                return False
            if emotion_on and not self.emotions.matches(s, c.emotion):
                return False
            return all(f(s) for _, f in soft)

        while True:
            pool = [s for s in base if keep(s)]
            if len(pool) >= MIN_RESULTS:
                break
            if soft:
                ctx.relaxed.append(soft.pop(0)[0])
            elif available:
                ctx.relaxed.append("plateformes" if available.pop(0)[0] == "mine" else "streaming")
            elif widen:
                year_min = (c.year_min or year_min) - widen.pop(0)
                if "récent" not in ctx.relaxed:
                    ctx.relaxed.append("récent")
            elif genre_mode == "all" and len(wanted) > 1:
                genre_mode = "any"
                ctx.relaxed.append("genres")
            elif emotion_on:
                emotion_on = False
                ctx.relaxed.append("émotion")
            elif genre_mode:
                genre_mode = None
                if "genres" not in ctx.relaxed:
                    ctx.relaxed.append("genres")
            else:
                break
        ctx.year_min = year_min
        ctx.level = available[0][0] if available else None
        return pool

    # ------------------------------------------------------------ score
    def _score(self, series: List[TvItem], ctx: _SeriesContext, genre_taste, actor_taste) -> Dict[int, float]:
        c = ctx.criteria
        if not series:
            return {}
        w_taste, w_request, w_pop = POPULAR_WEIGHTS if c.popular else NOVELTY_WEIGHTS[c.novelty]
        max_pop = max(math.log1p(s.popularity) for s in series) or 1.0
        wanted = set().union(*[GENRE_TO_TV.get(g) or set() for g in c.genres]) if c.genres else set()
        scores = {}
        for s in series:
            popularity = math.log1p(s.popularity) / max_pop
            if c.novelty == "surprise" and not c.popular:
                popularity = 1 - popularity
            parts = []
            if c.emotion:
                parts.append(self.emotions.emotion_score(s, c.emotion))
            if wanted:
                parts.append(len(wanted & set(s.genres)) / len(wanted))
            if ctx.theme_ids:
                parts.append(min(1.0, len(ctx.theme_ids & set(s.keyword_ids)) / 2))
            if ctx.anchors:
                parts.append(min(1.0, max(similarity(a, s) for a in ctx.anchors) / 8))
            request = sum(parts) / len(parts) if parts else popularity
            scores[s.id] = (w_taste * _taste_score(s, genre_taste, actor_taste)
                            + w_request * request + w_pop * popularity)
        return scores

    @staticmethod
    def _limit_animation(ranked: List[TvItem], c: ChatCriteria, count: int) -> List[TvItem]:
        if "animation" in c.genres:
            return ranked[:count]
        picked, animated = [], 0
        for s in ranked:
            if ANIMATION in s.genres:
                if animated >= MAX_ANIMATION * count // RESULT_COUNT:
                    continue
                animated += 1
            picked.append(s)
            if len(picked) == count:
                break
        return picked

    def _rerank(self, message: str, pool: List[TvItem], fallback: List[TvItem]) -> Tuple[List[TvItem], Dict[int, str]]:
        overviews = self.chat_repository.get_tv_overviews([s.id for s in pool])
        candidates = [RerankCandidate(s.id, f"{s.name} (série)", s.first_air_year, _genre_labels(s)[:3], overviews[s.id])
                      for s in pool if overviews.get(s.id)]
        picked = self.rerank_service.rerank(message, candidates, RESULT_COUNT)
        if not picked:
            return fallback, {}
        by_id = {s.id: s for s in pool}
        chosen = [by_id[i] for i, _ in picked]
        chosen += [s for s in fallback if s not in chosen][:RESULT_COUNT - len(chosen)]
        return chosen, dict(picked)

    # ------------------------------------------------------------ textes
    def _reasons(self, s: TvItem, ctx: _SeriesContext, genre_taste, actor_taste, llm_reason: Optional[str]) -> List[str]:
        reasons: List[str] = []
        for pid, name in ctx.people.items():
            if pid in s.creator_ids:
                reasons.append(f"Créée par {name}")
            elif pid in s.actor_ids:
                reasons.append(f"Avec {name}")
        for a in ctx.anchors:
            if similarity(a, s) >= ANCHOR_MIN_SIMILARITY:
                reasons.append(f"Dans l'esprit de {a.name}")
                break
        labels = _genre_labels(s)
        if labels:
            seasons = s.number_of_seasons
            suffix = f", {seasons} saison{'s' if seasons > 1 else ''}" if seasons else ""
            reasons.append(f"{labels[0]}{f' lancée en {s.first_air_year}' if s.first_air_year else ''}{suffix}")
        if ctx.level == "mine":
            reasons.append("Dispo sur tes plateformes")
        if _taste_score(s, genre_taste, actor_taste) >= 0.6:
            reasons.append("Proche des séries que tu aimes")
        if llm_reason:
            reasons = [llm_reason] + reasons[:1]
        return reasons[:3]

    def _reply(self, ctx: _SeriesContext, count: int) -> str:
        c = ctx.criteria
        if count == 0:
            return " ".join(["Je n'ai trouvé aucune série qui corresponde à tout ça, ou tu les as déjà vues.",
                             "Essaie d'élargir un peu ta demande."] + ctx.notes)
        parts = []
        if c.emotion and "émotion" not in ctx.relaxed:
            parts.append(EMOTION_WORDS[c.emotion])
        if c.exclude_language == "fr":
            parts.append("étrangères")
        if c.original_language:
            parts.append(LANGUAGE_ADJECTIVES.get(c.original_language, f"en langue « {c.original_language} »"))
        if ctx.people:
            parts.append("autour de " + " et ".join(ctx.people.values()))
        if ctx.anchors and "ressemblance" not in ctx.relaxed:
            parts.append("dans l'esprit de " + " et ".join(a.name or "" for a in ctx.anchors))
        if c.max_runtime and "courte" not in ctx.relaxed:
            parts.append(f"courtes ({SHORT_SEASONS} saisons maximum)")
        if c.year_min and c.year_max:
            parts.append(f"lancées entre {c.year_min} et {c.year_max}")
        elif ctx.year_min:
            parts.append(f"lancées depuis {ctx.year_min}")
        elif c.year_max:
            parts.append(f"lancées avant {c.year_max}")
        if ctx.level == "mine":
            parts.append("dispos sur tes plateformes")
        elif ctx.level == "any":
            parts.append("disponibles en streaming")
        noun = "série" if count == 1 else "séries"
        start = "Pour te surprendre, voici" if c.novelty == "surprise" else "Voici"
        notes = list(ctx.notes)
        relaxed_notes = {
            "plateformes": "Je n'en ai pas trouvé assez sur tes plateformes : j'ai ajouté des séries dispos ailleurs.",
            "streaming": "J'ai dû ajouter des séries qui ne sont pas disponibles en streaming en France.",
            "thèmes": "Peu de séries collent exactement au thème, j'ai élargi un peu.",
            "ressemblance": "Peu de séries ressemblent vraiment à celle-là, j'ai élargi un peu.",
            "récent": "Il y a peu de séries récentes de ce genre dans notre catalogue, j'ai remonté un peu le temps.",
            "genres": "Peu de séries combinent tous ces genres : voici les plus proches.",
            "émotion": "Peu de séries combinent tout ça : voici les plus proches.",
            "courte": "Peu de séries courtes correspondent, j'en ai ajouté de plus longues.",
        }
        notes += [relaxed_notes[r] for r in dict.fromkeys(ctx.relaxed) if r in relaxed_notes]
        if count < MIN_RESULTS:
            notes.append("Je n'ai pas trouvé plus de séries qui correspondent et que tu n'as pas déjà vues.")
        return " ".join([f"{start} {count} {noun} " + (", ".join(parts) if parts else "choisies selon tes goûts") + "."]
                        + notes)


def similarity(anchor: TvItem, s: TvItem) -> float:
    return (SIMILARITY["keyword"] * len(set(anchor.keyword_ids) & set(s.keyword_ids))
            + SIMILARITY["genre"] * len(set(anchor.genres) & set(s.genres))
            + SIMILARITY["actor"] * len(set(anchor.actor_ids) & set(s.actor_ids))
            + SIMILARITY["creator"] * len(set(anchor.creator_ids) & set(s.creator_ids)))


def _genre_labels(s: TvItem) -> List[str]:
    return [TV_GENRE_LABELS[g] for g in TV_GENRE_PRIORITY if g in s.genres]
