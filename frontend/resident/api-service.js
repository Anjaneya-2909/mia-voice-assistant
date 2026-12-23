window.MiaApiService = (() => {
  const deviceTokenKey = "mia-device-token";

  function hasDeviceToken() {
    return Boolean(window.localStorage.getItem(deviceTokenKey));
  }

  function saveDeviceToken(token) {
    window.localStorage.setItem(deviceTokenKey, token);
  }

  async function devicePreferences(token = window.localStorage.getItem(deviceTokenKey)) {
    if (!token) throw new Error("Dieses Gerät ist noch nicht eingerichtet.");
    const response = await fetch("/v1/device", {headers: {"X-MIA-Device-Token": token}, cache:"no-store"});
    const data = await response.json();
    if (!response.ok) {
      const error = new Error(typeof data.detail === "string" ? data.detail : "Gerät konnte nicht überprüft werden.");
      error.status = response.status;
      throw error;
    }
    return data;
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
      status: data.status,
      preferences: data.preferences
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

  async function reminderRequest(path, body) {
    const token = window.localStorage.getItem(deviceTokenKey);
    if (!token) throw Object.assign(new Error("Gerät nicht eingerichtet."), {status:401});
    const options = {headers: {"X-MIA-Device-Token": token}, cache:"no-store"};
    if(typeof AbortSignal.timeout==="function")options.signal=AbortSignal.timeout(8000);
    if (body) { options.method="POST";options.headers["Content-Type"]="application/json";options.body=JSON.stringify(body); }
    const response=await fetch(path,options);
    const data=await response.json();
    if(!response.ok)throw Object.assign(new Error(typeof data.detail==="string"?data.detail:"Erinnerung nicht verfügbar."),{status:response.status});
    return data;
  }
  async function reminders(){return reminderRequest("/v1/reminders");}
  function acknowledgeReminder(id,version){return reminderRequest("/v1/reminders/"+encodeURIComponent(id)+"/acknowledge",{version});}
  return { hasDeviceToken, saveDeviceToken, devicePreferences, turn, transcribe, synthesize, reminders, acknowledgeReminder };
})();
