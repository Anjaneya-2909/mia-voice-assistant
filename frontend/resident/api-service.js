window.MiaApiService = (() => {
  const deviceTokenKey = "mia-device-token";

  function hasDeviceToken() {
    return Boolean(window.localStorage.getItem(deviceTokenKey));
  }

  function saveDeviceToken(token) {
    window.localStorage.setItem(deviceTokenKey, token);
  }

  async function turn({ sessionId, text }) {
    const deviceToken = window.localStorage.getItem(deviceTokenKey);
    if (!deviceToken) {
      throw new Error("Dieses Gerät ist noch nicht eingerichtet.");
    }

    const response = await window.fetch("/v1/dialogue/turn", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-MIA-Device-Token": deviceToken
      },
      body: JSON.stringify({ text, session_id: sessionId })
    });
    const data = await response.json();

    if (!response.ok) {
      const error = new Error(data.detail || "Die Anfrage ist fehlgeschlagen.");
      error.status = response.status;
      throw error;
    }
    if (typeof data.response_text !== "string") {
      throw new Error("Die Antwort des Informationsdienstes ist ungültig.");
    }

    return {
      intent: data.intent,
      responseText: data.response_text,
      status: data.status
    };
  }

  async function transcribe(audio) {
    const deviceToken = window.localStorage.getItem(deviceTokenKey);
    if (!deviceToken) throw new Error("Dieses Gerät ist noch nicht eingerichtet.");
    const form = new FormData();
    form.append("audio", audio, "recording.webm");
    const response = await window.fetch("/v1/speech/transcribe", {
      method: "POST",
      headers: { "X-MIA-Device-Token": deviceToken },
      body: form
    });
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(typeof data.detail === "string" ? data.detail : "Spracherkennung fehlgeschlagen.");
      error.status = response.status;
      throw error;
    }
    if (typeof data.text !== "string") throw new Error("Ungültige Spracherkennung.");
    return data.text.trim();
  }

  async function synthesize(text, signal) {
    const deviceToken = window.localStorage.getItem(deviceTokenKey);
    if (!deviceToken) throw new Error("Dieses Gerät ist noch nicht eingerichtet.");
    const response = await window.fetch("/v1/speech/synthesize", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-MIA-Device-Token": deviceToken },
      body: JSON.stringify({ text }), signal
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      const error = new Error(typeof data.detail === "string" ? data.detail : "Sprachausgabe fehlgeschlagen.");
      error.status = response.status;
      throw error;
    }
    return response.blob();
  }

  return { hasDeviceToken, saveDeviceToken, turn, transcribe, synthesize };
})();
