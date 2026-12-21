from typing import Dict, List, Protocol, Tuple


class ITasteProfileRepository(Protocol):
    def get_user_signals(self, user_id: str) -> Dict[str, object]:
        """Signaux de goût d'un utilisateur (films uniquement) :
        {"ratings": {movie_id: note_moyenne_sur_10}, "favorites": [ids], "history": [ids],
         "likes": [ids], "dislikes": [ids]}"""
        ...

    def get_person_names(self, person_ids: List[int]) -> Dict[int, str]:
        ...

    def get_keyword_names(self, keyword_ids: List[int]) -> Dict[int, str]:
        ...

    def get_document_frequencies(self, person_ids: List[int], keyword_ids: List[int]) -> Tuple[int, Dict[int, int], Dict[int, int]]:
        """(nombre de films du catalogue, nb de films par personne, nb de films par mot-clé).
        Sert à pondérer par la rareté : une tête d'affiche présente partout compte moins."""
        ...
