from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class WeightedItem:
    id: int
    name: str
    weight: float   # somme des préférences des films où il apparaît (normalisée 0..1 au sein de la catégorie)
    count: int      # nombre de films aimés où il apparaît


@dataclass
class TasteProfile:
    """Goûts d'un utilisateur, calculés à partir de son historique (notes, favoris, vus, swipes)."""
    signal_count: int = 0
    actors: List[WeightedItem] = field(default_factory=list)
    directors: List[WeightedItem] = field(default_factory=list)
    keywords: List[WeightedItem] = field(default_factory=list)
    decades: Dict[int, float] = field(default_factory=dict)
