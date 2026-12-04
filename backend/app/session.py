
class SessionManager:
    def __init__(self):
        self.sessions = {}

    def get_session(self, session_id: str):
        if session_id not in self.sessions:
            self.sessions[session_id] = {
                "last_response": None
            }

        return self.sessions[session_id]

    def save_response(self, session_id: str, response: str):
        session = self.get_session(session_id)
        session["last_response"] = response

    def get_last_response(self, session_id: str):
        session = self.get_session(session_id)
        return session["last_response"]

    def clear_session(self, session_id: str):
        self.sessions.pop(session_id, None)


session_manager = SessionManager()
