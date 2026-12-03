from collections import defaultdict
from threading import RLock


class ConversationMemory:
    def __init__(self):
        self._sessions: dict[str, list[dict]] = defaultdict(list)
        self._lock = RLock()

    def add(self, session_id: str, record: dict) -> None:
        with self._lock:
            self._sessions[session_id].append(record)
            if len(self._sessions[session_id]) > 30:
                self._sessions[session_id].pop(0)

    def get(self, session_id: str) -> list[dict]:
        with self._lock:
            return list(self._sessions[session_id])
