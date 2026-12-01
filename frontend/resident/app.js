const app = document.querySelector(".resident-app");
const residentId = app.dataset.residentId;
const sessionTimeoutMs = Number(app.dataset.sessionTimeoutMs);

const powerButton = document.querySelector("#powerButton");
const powerLabel = document.querySelector("#powerLabel");
const volumeUpButton = document.querySelector("#volumeUpButton");
const volumeDownButton = document.querySelector("#volumeDownButton");
const volumeValue = document.querySelector("#volumeValue");
const stateIndicator = document.querySelector("#stateIndicator");
const stateLabel = document.querySelector("#stateLabel");
const answerText = document.querySelector("#answerText");

const SpeechRecognition =
  window.SpeechRecognition || window.webkitSpeechRecognition;

let isPoweredOn = false;
let recognition = null;
let sessionTimer = null;
let volume = readVolume();

function readVolume() {
  const stored = Number(window.localStorage.getItem("mia-volume"));
  return Number.isFinite(stored) && stored >= 0 && stored <= 100 ? stored : 70;
}

function setVolume(nextVolume) {
  volume = Math.max(0, Math.min(100, nextVolume));
  window.localStorage.setItem("mia-volume", String(volume));
  volumeValue.textContent = String(volume);
  return volume;
}

function setState(state, label, answer = "") {
  stateIndicator.className = `state-indicator state-${state}`;
  stateLabel.textContent = label;
  if (answer) answerText.textContent = answer;
}

function resetSessionTimer() {
  window.clearTimeout(sessionTimer);
  if (isPoweredOn) {
    sessionTimer = window.setTimeout(() => {
      powerOff();
    }, sessionTimeoutMs);
  }
}

function stopRecognition() {
  if (!recognition) return;
  recognition.onresult = null;
  recognition.onerror = null;
  recognition.onend = null;
  try {
    recognition.abort();
  } catch (_) {
    // The browser may already have stopped recognition.
  }
  recognition = null;
}

function stopSpeech() {
  window.speechSynthesis.cancel();
}

function powerOff() {
  isPoweredOn = false;
  window.clearTimeout(sessionTimer);
  stopRecognition();
  stopSpeech();
  powerButton.setAttribute("aria-pressed", "false");
  powerLabel.textContent = "Einschalten";
  setState("idle", "Bereit", "MIA ist ausgeschaltet.");
}

function speak(message, onFinished) {
  if (!isPoweredOn) return;
  stopSpeech();
  setState("speaking", "Spricht", message);

  const utterance = new SpeechSynthesisUtterance(message);
  utterance.lang = "de-DE";
  utterance.volume = volume / 100;
  utterance.rate = 0.95;
  utterance.onend = () => {
    if (typeof onFinished === "function") onFinished();
  };
  utterance.onerror = () => {
    if (!isPoweredOn) return;
    setState("error", "Fehler", "Die Ausgabe ist nicht verfügbar.");
  };
  window.speechSynthesis.speak(utterance);
}

function startListening() {
  if (!isPoweredOn) return;
  resetSessionTimer();
  setState("active", "Bereit zum Zuhören");

  if (!SpeechRecognition) {
    setState(
      "error",
      "Spracherkennung nicht verfügbar",
      "Bitte aktivieren Sie MIA in einem Browser mit deutscher Spracherkennung."
    );
    return;
  }

  stopRecognition();
  recognition = new SpeechRecognition();
  recognition.lang = "de-DE";
  recognition.interimResults = false;
  recognition.continuous = false;

  recognition.onstart = () => {
    if (!isPoweredOn) return;
    setState("listening", "Hört zu", "Bitte sprechen Sie jetzt.");
  };

  recognition.onresult = async (event) => {
    if (!isPoweredOn) return;
    resetSessionTimer();
    const transcript = event.results[0][0].transcript;
    stopRecognition();
    setState("processing", "Verarbeitet", transcript);

    const normalized = transcript.toLowerCase();
    if (
      normalized.includes("nein") ||
      normalized.includes("auf wiedersehen") ||
      normalized.includes("sitzung beenden")
    ) {
      speak("Alles klar. Auf Wiedersehen!", () => powerOff());
      return;
    }

    if (
      normalized.includes("ausmachen") ||
      normalized.includes("ausschalten") ||
      normalized.includes("stopp")
    ) {
      speak("MIA wird ausgeschaltet.", () => powerOff());
      return;
    }

    try {
      const result = await window.MiaMockService.turn({
        residentId,
        text: transcript
      });

      if (!isPoweredOn) return;
      if (result.sessionResidentId !== residentId) {
        throw new Error("Resident mismatch");
      }

      speak(result.responseText, () => {
        if (!isPoweredOn) return;
        speak(
          "Kann ich Ihnen noch bei etwas helfen?",
          () => startListening()
        );
      });
    } catch (_) {
      if (!isPoweredOn) return;
      speak(
        "Die Antwort ist gerade nicht verfügbar. Bitte wenden Sie sich an das Pflegepersonal.",
        () => startListening()
      );
    }
  };

  recognition.onerror = () => {
    if (!isPoweredOn) return;
    setState(
      "error",
      "Nichts verstanden",
      "Bitte drücken Sie Einschalten, wenn MIA die Sitzung wiederholen soll."
    );
  };

  recognition.onend = () => {
    recognition = null;
  };

  try {
    recognition.start();
  } catch (_) {
    setState("error", "Fehler", "Die Spracherkennung konnte nicht gestartet werden.");
  }
}

function powerOn() {
  if (isPoweredOn) return;
  isPoweredOn = true;
  powerButton.setAttribute("aria-pressed", "true");
  powerLabel.textContent = "Ausschalten";
  resetSessionTimer();
  speak("Guten Tag! Wie kann ich Ihnen helfen?", () => startListening());
}

powerButton.addEventListener("click", () => {
  if (isPoweredOn) powerOff();
  else powerOn();
});

volumeUpButton.addEventListener("click", () => {
  const nextVolume = setVolume(volume + 10);
  if (isPoweredOn) {
    stopSpeech();
    speak(`Lautstärke ${nextVolume}.`, () => startListening());
  }
});

volumeDownButton.addEventListener("click", () => {
  const nextVolume = setVolume(volume - 10);
  if (isPoweredOn) {
    stopSpeech();
    speak(`Lautstärke ${nextVolume}.`, () => startListening());
  }
});

setVolume(volume);
