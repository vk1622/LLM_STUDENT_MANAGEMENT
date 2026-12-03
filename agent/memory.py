from collections import defaultdict


class ConversationMemory:
    def __init__(self):
        self._sessions: dict[str, list[dict]] = defaultdict(list)

    def add(self, session_id: str, record: dict) -> None:
        self._sessions[session_id].append(record)
        if len(self._sessions[session_id]) > 30:
            self._sessions[session_id].pop(0)

    def get(self, session_id: str) -> list[dict]:
        return list(self._sessions[session_id])
