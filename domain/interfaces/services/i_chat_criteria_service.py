from typing import List, Protocol

from domain.models.chat import ChatCriteria, ChatMessage


class IChatCriteriaService(Protocol):
    def extract(self, message: str, history: List[ChatMessage] | None = None) -> ChatCriteria:
        """Transforme une demande en langage naturel en critères structurés.
        Lève LlmError si le LLM est désactivé ou injoignable."""
        ...
