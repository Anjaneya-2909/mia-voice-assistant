from dataclasses import dataclass
from datetime import date
from threading import RLock
from time import monotonic

@dataclass
class Session:
    response: str = ''
    intent: str = ''
    selected_date: date | None = None
    meal_type: str | None = None
    activity_id: int | None = None
    updated: float = 0

class SessionStore:
    def __init__(self, ttl=1800, capacity=1000):
        self.ttl = ttl
        self.capacity = capacity
        self.items = {}
        self.lock = RLock()

    def get(self, key):
        now = monotonic()
        for k in list(self.items):
            if now - self.items[k].updated >= self.ttl:
                del self.items[k]
        if not key:
            return Session()
        if key not in self.items:
            if len(self.items) >= self.capacity:
                del self.items[min(self.items, key=lambda k: self.items[k].updated)]
            self.items[key] = Session()
        state = self.items[key]
        state.updated = now
        return state

sessions = SessionStore()
