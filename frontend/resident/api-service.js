window.MiaApiService = (() => {
  async function turn({ sessionId, text }) {
    const response = await window.fetch("/v1/dialogue/turn", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, session_id: sessionId })
    });
    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || "Die Anfrage ist fehlgeschlagen.");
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

  return { turn };
})();
