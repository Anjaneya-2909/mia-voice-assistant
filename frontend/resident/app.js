const pushToTalkButton = document.querySelector("#pushToTalkButton");
const volumeUpButton = document.querySelector("#volumeUpButton");
const volumeDownButton = document.querySelector("#volumeDownButton");
const speechRateButton = document.querySelector("#speechRateButton");
const deviceSetupForm = document.querySelector("#deviceSetupForm");
const deviceSetup = document.querySelector(".device-setup");
const deviceTokenInput = document.querySelector("#deviceTokenInput");
const deviceSetupMessage = document.querySelector("#deviceSetupMessage");
const volumeValue = document.querySelector("#volumeValue");
const stateIndicator = document.querySelector("#stateIndicator");
const stateLabel = document.querySelector("#stateLabel");
const answerText = document.querySelector("#answerText");

const SpeechRecognition =
  window.SpeechRecognition || window.webkitSpeechRecognition;

let recognition = null;
let currentUtterance = null;
let isProcessing = false;
let isSlowSpeech = false;
let volume = readVolume();

function getSessionId() {
  let sessionId = window.localStorage.getItem("mia-session-id");
  if (!sessionId) {
    sessionId = window.crypto && typeof window.crypto.randomUUID === "function"
      ? window.crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    window.localStorage.setItem("mia-session-id", sessionId);
  }
  return sessionId;
}

const sessionId = getSessionId();

function focusDeviceSetup() {
  deviceSetup.open = true;
  deviceTokenInput.focus();
}

function readVolume() {
  const savedVolume = window.localStorage.getItem("mia-volume");
  if (savedVolume === null) return 70;

  const stored = Number(savedVolume);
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

function speak(message, onFinished) {
  if (
    !window.speechSynthesis ||
    typeof window.SpeechSynthesisUtterance !== "function"
  ) {
    setState("error", "Sprachausgabe nicht verfügbar", message);
    pushToTalkButton.disabled = false;
    if (typeof onFinished === "function") onFinished();
    return;
  }

  currentUtterance = null;
  window.speechSynthesis.cancel();
  setState("speaking", "Spricht", message);

  const utterance = new SpeechSynthesisUtterance(message);
  currentUtterance = utterance;
  utterance.lang = "de-DE";
  utterance.volume = volume / 100;
  utterance.rate = isSlowSpeech ? 0.75 : 1;
  pushToTalkButton.disabled = false;
  utterance.onend = () => {
    if (currentUtterance !== utterance) return;
    currentUtterance = null;
    setState("active", "Bereit", "Drücken Sie „Sprechen“, um eine Frage zu stellen.");
    if (typeof onFinished === "function") onFinished();
  };
  utterance.onerror = () => {
    if (currentUtterance !== utterance) return;
    currentUtterance = null;
    setState("error", "Sprachausgabe nicht verfügbar", message);
    pushToTalkButton.disabled = false;
    if (typeof onFinished === "function") onFinished();
  };
  window.speechSynthesis.speak(utterance);
}

function startListening() {
  if (isProcessing || recognition) return;

  if (!window.MiaApiService.hasDeviceToken()) {
    setState(
      "error",
      "Gerät nicht eingerichtet",
      "Bitte bitten Sie das Pflegepersonal, dieses Gerät einzurichten."
    );
    focusDeviceSetup();
    return;
  }

  if (currentUtterance) {
    currentUtterance = null;
    window.speechSynthesis.cancel();
  }

  if (!SpeechRecognition) {
    setState(
      "error",
      "Spracherkennung nicht verfügbar",
      "Bitte aktivieren Sie MIA in einem Browser mit deutscher Spracherkennung."
    );
    return;
  }

  const currentRecognition = new SpeechRecognition();
  recognition = currentRecognition;
  currentRecognition.lang = "de-DE";
  currentRecognition.interimResults = false;
  currentRecognition.continuous = false;
  pushToTalkButton.disabled = true;

  currentRecognition.onstart = () => {
    setState("listening", "Hört zu", "Bitte sprechen Sie jetzt.");
  };

  currentRecognition.onresult = async (event) => {
    isProcessing = true;
    const transcript = event.results[0][0].transcript;
    stopRecognition();
    setState("processing", "Verarbeitet", transcript);

    const normalized = transcript.toLowerCase();
    if (normalized.includes("stopp")) {
      setState("active", "Bereit", "Die Wiedergabe wurde gestoppt.");
      isProcessing = false;
      pushToTalkButton.disabled = false;
      return;
    }

    try {
      const result = await window.MiaApiService.turn({
        sessionId,
        text: transcript
      });
      speak(result.responseText, () => {
        pushToTalkButton.disabled = false;
      });
    } catch (error) {
      console.error("MIA dialogue request failed:", error);
      if (error.status === 401) {
        setState(
          "error",
          "Gerätezuordnung ungültig",
          "Bitte bitten Sie das Pflegepersonal, dieses Gerät neu einzurichten."
        );
        focusDeviceSetup();
        pushToTalkButton.disabled = false;
        return;
      }
      speak("Die Antwort ist gerade nicht verfügbar. Bitte wenden Sie sich an das Pflegepersonal.", () => {
        pushToTalkButton.disabled = false;
      });
    } finally {
      isProcessing = false;
    }
  };

  currentRecognition.onerror = (event) => {
    const permissionDenied =
      event.error === "not-allowed" || event.error === "service-not-allowed";
    setState(
      "error",
      permissionDenied ? "Mikrofon nicht verfügbar" : "Nichts verstanden",
      permissionDenied
        ? "Bitte erlauben Sie den Mikrofonzugriff in Ihrem Browser."
        : "Bitte drücken Sie „Sprechen“ und versuchen Sie es erneut."
    );
    pushToTalkButton.disabled = false;
  };

  currentRecognition.onend = () => {
    if (recognition === currentRecognition) recognition = null;
    if (!isProcessing) pushToTalkButton.disabled = false;
  };

  try {
    currentRecognition.start();
  } catch (_) {
    recognition = null;
    pushToTalkButton.disabled = false;
    setState("error", "Fehler", "Die Spracherkennung konnte nicht gestartet werden.");
  }
}

pushToTalkButton.addEventListener("click", startListening);

deviceSetupForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const token = deviceTokenInput.value.trim();
  if (!token) {
    deviceSetupMessage.textContent = "Bitte geben Sie den Gerätezugangscode ein.";
    deviceTokenInput.focus();
    return;
  }
  window.MiaApiService.saveDeviceToken(token);
  deviceTokenInput.value = "";
  deviceSetupMessage.textContent = "Dieses Gerät wurde eingerichtet.";
  setState("active", "Bereit", "Drücken Sie „Sprechen“, um eine Frage zu stellen.");
});

volumeUpButton.addEventListener("click", () => {
  const nextVolume = setVolume(volume + 10);
  if (window.speechSynthesis && window.speechSynthesis.speaking) {
    speak(`Lautstärke ${nextVolume}.`);
  }
});

volumeDownButton.addEventListener("click", () => {
  const nextVolume = setVolume(volume - 10);
  if (window.speechSynthesis && window.speechSynthesis.speaking) {
    speak(`Lautstärke ${nextVolume}.`);
  }
});

speechRateButton.addEventListener("click", () => {
  isSlowSpeech = !isSlowSpeech;
  speechRateButton.setAttribute("aria-pressed", String(isSlowSpeech));
  speechRateButton.textContent = isSlowSpeech
    ? "Normales Sprechtempo"
    : "Langsamer sprechen";
  if (window.speechSynthesis && window.speechSynthesis.speaking) {
    speak(isSlowSpeech ? "Ich spreche jetzt langsamer." : "Ich spreche jetzt im normalen Tempo.");
  }
});

setVolume(volume);
