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

  return { hasDeviceToken, saveDeviceToken, turn };
})();
