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

let recorder = null;
let recordingTimer = null;
let currentAudio = null;
let speechRequest = null;
let audioUrl = null;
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
  if (currentAudio) currentAudio.volume = volume / 100;
  return volume;
}

function setState(state, label, answer = "") {
  stateIndicator.className = `state-indicator state-${state}`;
  stateLabel.textContent = label;
  if (answer) answerText.textContent = answer;
}

function stopSpeech() {
  if (speechRequest) speechRequest.abort();
  speechRequest = null;
  if (currentAudio) {
    currentAudio.pause();
    currentAudio.removeAttribute("src");
    currentAudio.load();
    currentAudio = null;
  }
  if (audioUrl) URL.revokeObjectURL(audioUrl);
  audioUrl = null;
}

async function speak(message, onFinished) {
  stopSpeech();
  const request = new AbortController();
  speechRequest = request;
  setState("processing", "Sprachausgabe wird vorbereitet", message);
  pushToTalkButton.disabled = false;
  try {
    const blob = await window.MiaApiService.synthesize(message, request.signal);
    if (speechRequest !== request) return;
    audioUrl = URL.createObjectURL(blob);
    const audio = new Audio(audioUrl);
    currentAudio = audio;
    audio.volume = volume / 100;
    audio.playbackRate = isSlowSpeech ? 0.75 : 1;
    audio.onended = () => {
      if (currentAudio !== audio) return;
      stopSpeech();
      setState("active", "Bereit", "Drücken Sie „Sprechen“, um eine Frage zu stellen.");
      if (typeof onFinished === "function") onFinished();
    };
    audio.onerror = () => {
      if (currentAudio !== audio) return;
      stopSpeech();
      setState("error", "Sprachausgabe nicht verfügbar", message);
    };
    setState("speaking", "Spricht", message);
    await audio.play();
  } catch (error) {
    if (speechRequest !== request) return;
    stopSpeech();
    if (error.status === 401 || error.status === 403) focusDeviceSetup();
    setState("error", "Sprachausgabe nicht verfügbar", message);
    if (typeof onFinished === "function") onFinished();
  }
}

async function startListening() {
  if (recorder && recorder.state === "recording") {
    pushToTalkButton.disabled = true;
    recorder.stop();
    return;
  }
  if (isProcessing || recorder) return;
  if (!window.MiaApiService.hasDeviceToken()) {
    setState("error", "Gerät nicht eingerichtet", "Bitte bitten Sie das Pflegepersonal, dieses Gerät einzurichten.");
    focusDeviceSetup();
    return;
  }
  stopSpeech();
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    setState("error", "Mikrofon nicht verfügbar", "Bitte verwenden Sie einen unterstützten Browser.");
    return;
  }
  isProcessing = true;
  pushToTalkButton.disabled = true;
  let stream;
  let audioContext;
  let silenceTimer;
  const chunks = [];
  let failed = false;
  function cleanup() {
    clearInterval(silenceTimer);
    if (audioContext) audioContext.close().catch(() => {});
    clearTimeout(recordingTimer);
    recordingTimer = null;
    if (stream) stream.getTracks().forEach(track => track.stop());
    recorder = null;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const options = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
      ? { mimeType: "audio/webm;codecs=opus" } : undefined;
    const current = new MediaRecorder(stream, options);
    recorder = current;
    current.ondataavailable = event => {
      if (event.data.size) chunks.push(event.data);
    };
    current.onerror = () => {
      failed = true;
      cleanup();
      isProcessing = false;
      pushToTalkButton.disabled = false;
      setState("error", "Aufnahme fehlgeschlagen", "Bitte versuchen Sie es erneut.");
    };
    current.onstop = async () => {
      if (failed) return;
      cleanup();
      pushToTalkButton.disabled = true;
      setState("processing", "Verarbeitet", "Ihre Frage wird erkannt.");
      try {
        const audio = new Blob(chunks, { type: current.mimeType || "audio/webm" });
        if (!audio.size) throw new Error("Keine Audiodaten vorhanden.");
        const transcript = await window.MiaApiService.transcribe(audio);
        if (!transcript) {
          setState("error", "Nichts verstanden", "Bitte versuchen Sie es erneut.");
          return;
        }
        setState("processing", "Verarbeitet", transcript);
        if (transcript.toLowerCase().includes("stopp")) {
          setState("active", "Bereit", "Die Wiedergabe wurde gestoppt.");
          return;
        }
        const result = await window.MiaApiService.turn({ sessionId, text: transcript });
        speak(result.responseText);
      } catch (error) {
        if (error.status === 401 || error.status === 403) {
          setState("error", "Gerätezuordnung ungültig", "Bitte bitten Sie das Pflegepersonal, dieses Gerät neu einzurichten.");
          focusDeviceSetup();
        } else {
          setState("error", "Fehler", error.message || "Bitte versuchen Sie es erneut.");
        }
      } finally {
        isProcessing = false;
        pushToTalkButton.disabled = false;
      }
    };
    current.start();
    setState("listening", "Hört zu", "Bitte sprechen Sie jetzt. MIA erkennt automatisch, wenn Sie fertig sind.");
    pushToTalkButton.disabled = false;
    recordingTimer = setTimeout(() => {
      if (current.state === "recording") {
        pushToTalkButton.disabled = true;
        current.stop();
      }
    }, 30000);
    // Detect speech followed by silence; never stop on initial silence alone.
    try {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      if (AudioContext) {
        audioContext = new AudioContext();
        const analyser = audioContext.createAnalyser();
        analyser.fftSize = 1024;
        audioContext.createMediaStreamSource(stream).connect(analyser);
        const samples = new Float32Array(analyser.fftSize);
        let heardSpeech = false;
        let lastVoice = performance.now();
        let voicedFrames = 0;
        audioContext.resume().catch(() => {});
        silenceTimer = setInterval(() => {
          if (current.state !== "recording" || audioContext.state !== "running") return;
          analyser.getFloatTimeDomainData(samples);
          let energy = 0;
          for (const sample of samples) energy += sample * sample;
          const rms = Math.sqrt(energy / samples.length);
          const now = performance.now();
          if (rms >= 0.015) {
            voicedFrames++;
            if (voicedFrames >= 2) heardSpeech = true;
            lastVoice = now;
          } else {
            voicedFrames = 0;
            if (heardSpeech && now - lastVoice >= 1500) {
              pushToTalkButton.disabled = true;
              current.stop();
            }
          }
        }, 50);
      }
    } catch (error) {
      console.warn("Automatic silence detection unavailable", error);
      // Manual stop and maximum recording timeout remain available.
    }
  } catch (error) {
    cleanup();
    isProcessing = false;
    pushToTalkButton.disabled = false;
    setState("error", "Mikrofon nicht verfügbar", "Bitte erlauben Sie den Mikrofonzugriff und versuchen Sie es erneut.");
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

volumeUpButton.addEventListener("click", () => setVolume(volume + 10));
volumeDownButton.addEventListener("click", () => setVolume(volume - 10));

speechRateButton.addEventListener("click", () => {
  isSlowSpeech = !isSlowSpeech;
  speechRateButton.setAttribute("aria-pressed", String(isSlowSpeech));
  speechRateButton.textContent = isSlowSpeech
    ? "Normales Sprechtempo"
    : "Langsamer sprechen";
  if (currentAudio) currentAudio.playbackRate = isSlowSpeech ? 0.75 : 1;
});

setVolume(volume);
