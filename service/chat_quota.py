"""Quota de messages par utilisateur et par jour (en mémoire : suffisant pour l'essai, remis à zéro au redémarrage)."""
import datetime
import os
import threading
from typing import Callable, Dict, Tuple

DEFAULT_DAILY_LIMIT = 30


class ChatQuota:
    def __init__(self, daily_limit: int | None = None, today: Callable[[], datetime.date] = datetime.date.today):
        self.daily_limit = daily_limit if daily_limit is not None else int(os.getenv("LLM_DAILY_LIMIT", DEFAULT_DAILY_LIMIT))
        self._today = today
        self._counts: Dict[Tuple[str, datetime.date], int] = {}
        self._lock = threading.Lock()

    def consume(self, user_id: str) -> bool:
        """Compte un message. Renvoie False si le quota du jour est atteint."""
        today = self._today()
        with self._lock:
            # On ne garde que le jour courant
            self._counts = {k: v for k, v in self._counts.items() if k[1] == today}
            key = (user_id, today)
            if self._counts.get(key, 0) >= self.daily_limit:
                return False
            self._counts[key] = self._counts.get(key, 0) + 1
            return True

    def remaining(self, user_id: str) -> int:
        with self._lock:
            return max(0, self.daily_limit - self._counts.get((user_id, self._today()), 0))


chat_quota = ChatQuota()
