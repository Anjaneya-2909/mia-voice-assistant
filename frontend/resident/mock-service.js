window.MiaMockService = (() => {
  const delay = (milliseconds) =>
    new Promise((resolve) => window.setTimeout(resolve, milliseconds));

  async function turn({ residentId, text }) {
    await delay(350);
    return {
      sessionResidentId: residentId,
      intent: "mock",
      responseText:
        text.trim()
          ? "Die Verbindung zum persönlichen Informationsdienst ist noch nicht aktiv."
          : "Wie kann ich Ihnen helfen?",
      status: "mock"
    };
  }

  return { turn };
})();
