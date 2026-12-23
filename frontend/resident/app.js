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
let volume = 70;
let profilePreferences = null;
let baseRate = 1;
let lastAnswer = "";
let deviceVerified = false;
let activeReminderKey = null;
let reminderGeneration = 0;
let reminderPoll = false;
let dueReminders = [];
let reminderSignature = "";
let attemptedReminders = new Set();
let acknowledgedReminders = new Set();
let pendingAcknowledgements = new Set();
let automaticReminders = localStorage.getItem("mia-reminder-sound") !== "off";
const reminderPanel = document.querySelector("#reminderPanel");
const reminderList = document.querySelector("#reminderList");
const reminderStatus = document.querySelector("#reminderStatus");
const reminderSound = document.querySelector("#reminderSound");
const talkLabel = document.querySelector("#talkLabel");
const stopAudio = document.querySelector("#stopAudio");
const repeatAnswer = document.querySelector("#repeatAnswer");
const quickQuestions = [...document.querySelectorAll("[data-question]")];
function updateDate(){
  document.querySelector("#todayText").textContent = new Intl.DateTimeFormat("de-DE",{timeZone:"Europe/Berlin",weekday:"long",day:"numeric",month:"long",year:"numeric"}).format(new Date());
}
updateDate();setInterval(updateDate,60000);
function rate(){return Math.max(.5,Math.min(2,baseRate * (isSlowSpeech ? 0.75 : 1)));}
function setQuestionsDisabled(disabled){quickQuestions.forEach(b=>b.disabled=disabled);repeatAnswer.disabled=disabled||!lastAnswer;}
function updateRateControl(){
  speechRateButton.setAttribute("aria-pressed",String(isSlowSpeech));
  speechRateButton.disabled=baseRate<=0.5&&!isSlowSpeech;
  speechRateButton.textContent=baseRate<=0.5&&!isSlowSpeech ? "Langsamstes Sprechtempo" : isSlowSpeech ? "Zum eingestellten Sprechtempo" : "Langsamer sprechen";
  document.querySelector("#speechRateValue").textContent="Sprechtempo: "+new Intl.NumberFormat("de-DE",{maximumFractionDigits:2}).format(rate())+"×";
  if(currentAudio)currentAudio.playbackRate=rate();
}
function applyPreferences(prefs, reset=false){
  if(!prefs)return;
  const previous=profilePreferences;
  const newRate=Number(prefs.voice_rate),newVolume=Number(prefs.voice_volume);
  // Staff defaults are authoritative on startup, new device setup, or a changed profile.
  // Local +/- and slower speech changes are temporary; unchanged polls do not override them.
  if(reset||!previous||previous.voice_rate!==prefs.voice_rate){
    baseRate=Number.isFinite(newRate)&&newRate>=0.5&&newRate<=2?newRate:1;isSlowSpeech=false;
  }
  if(reset||!previous||previous.voice_volume!==prefs.voice_volume){
    setVolume(Number.isFinite(newVolume)&&newVolume>=0&&newVolume<=100?newVolume:70);
  }
  profilePreferences={...prefs};
  document.querySelector("#languageNotice").hidden=prefs.language_supported!==false;
  updateRateControl();
  // Refresh only the idle welcome; never replace the resident's current answer.
  if(previous&&previous.preferred_name!==prefs.preferred_name&&!lastAnswer&&!speechRequest&&!isProcessing&&!recorder){
    setState("active","Bereit",welcome(prefs));
  }
}
function welcome(prefs, setup=false){
  return (prefs.preferred_name?"Hallo "+prefs.preferred_name+". ":"")+
    (setup?"Gerät eingerichtet. Stellen Sie MIA eine Frage.":"Stellen Sie MIA eine Frage oder wählen Sie eine Frage unten aus.");
}
function resetPreferences(){
  profilePreferences=null;baseRate=1;isSlowSpeech=false;setVolume(70);updateRateControl();
  document.querySelector("#languageNotice").hidden=true;
}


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

function setVolume(nextVolume) {
  volume = Math.max(0, Math.min(100, nextVolume));
  volumeValue.textContent = volume + " %";
  if (currentAudio) currentAudio.volume = volume / 100;
  return volume;
}

function setState(state, label, answer = "") {
  stateIndicator.className = `state-indicator state-${state}`;
  stateLabel.textContent = label;
  talkLabel.textContent = state === "listening" ? "Aufnahme beenden" : "Sprechen";
  stopAudio.hidden = state !== "speaking" && !speechRequest;
  setQuestionsDisabled(isProcessing || state==="listening");
  if (answer) {
    // Keep natural punctuation for speech, but display long schedule answers in readable lines.
    const multiline = /;\s/.test(answer);
    answerText.textContent = multiline ? answer.replace(/;\s+/g, ";\n") : answer;
    answerText.classList.toggle("multiline", multiline);
  }
}

function stopSpeech() {
  if(activeReminderKey)reminderStatus.textContent="Sie können die Erinnerung erneut vorlesen lassen oder bestätigen.";
  activeReminderKey = null;
  updateReminderReadButtons();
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
  stopAudio.hidden = true;
}

async function speak(message, onFinished, options = {}) {
  stopSpeech();
  activeReminderKey = options.reminderKey || null;
  updateReminderReadButtons();
  const displayMessage = options.reminderKey ? "" : message;
  if (!options.reminderKey) lastAnswer = message;
  setQuestionsDisabled(false);
  const request = new AbortController();
  speechRequest = request;
  setState("processing", "Sprachausgabe wird vorbereitet", displayMessage);
  pushToTalkButton.disabled = false;
  try {
    const blob = await window.MiaApiService.synthesize(message, request.signal);
    if (speechRequest !== request) return;
    audioUrl = URL.createObjectURL(blob);
    const audio = new Audio(audioUrl);
    currentAudio = audio;
    audio.volume = volume / 100;
    audio.playbackRate = rate();
    audio.onended = () => {
      if (currentAudio !== audio) return;
      stopSpeech();
      setState("active", "Bereit", displayMessage);
      if (typeof onFinished === "function") onFinished(true);
    };
    audio.onerror = () => {
      if (currentAudio !== audio) return;
      stopSpeech();
      setState("error", "Sprachausgabe nicht verfügbar", displayMessage);
      if (typeof onFinished === "function") onFinished(false);
    };
    setState("speaking", "Spricht", displayMessage);
    await audio.play();
  } catch (error) {
    if (speechRequest !== request) return;
    stopSpeech();
    if (error.status === 401 || error.status === 403) { deviceVerified=false; lastAnswer=""; resetPreferences(); resetReminders(); focusDeviceSetup(); }
    setState("error", "Sprachausgabe nicht verfügbar", displayMessage);
    if (typeof onFinished === "function") onFinished(false);
  }
}

async function startListening() {
  if (recorder && recorder.state === "recording") {
    pushToTalkButton.disabled = true;
    recorder.stop();
    return;
  }
  if (isProcessing || recorder) return;
  if (!deviceVerified) {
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
        applyPreferences(result.preferences);
        speak(result.responseText);
      } catch (error) {
        if (error.status === 401 || error.status === 403) {
          deviceVerified = false; lastAnswer = ""; resetPreferences(); resetReminders();
          setState("error", "Gerätezuordnung ungültig", "Bitte bitten Sie das Pflegepersonal, dieses Gerät neu einzurichten.");
          focusDeviceSetup();
        } else {
          setState("error", "Fehler", error.message || "Bitte versuchen Sie es erneut.");
        }
      } finally {
        isProcessing = false;
        pushToTalkButton.disabled = false;
        setQuestionsDisabled(false);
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

async function askQuestion(text){
  if(isProcessing || recorder)return;
  if(!deviceVerified){setState("error","Gerät nicht eingerichtet","Bitte bitten Sie das Pflegepersonal, dieses Gerät einzurichten.");focusDeviceSetup();return;}
  stopSpeech();isProcessing=true;pushToTalkButton.disabled=true;
  setState("processing","Ihre Frage wird verarbeitet",text);
  try{
    const result=await window.MiaApiService.turn({sessionId,text});
    isProcessing=false;
    applyPreferences(result.preferences);
    speak(result.responseText);
  }catch(error){
    if(error.status===401 || error.status===403){deviceVerified=false;lastAnswer="";resetPreferences();resetReminders();focusDeviceSetup();}
    setState("error","Frage nicht verfügbar",error.message);
  }finally{isProcessing=false;pushToTalkButton.disabled=false;setQuestionsDisabled(false);}
}
quickQuestions.forEach(button=>button.onclick=()=>askQuestion(button.dataset.question));
repeatAnswer.onclick=()=>askQuestion("Bitte wiederholen");
stopAudio.onclick=()=>{stopSpeech();setState("active","Wiedergabe gestoppt");};
deviceSetupForm.addEventListener("submit", async event => {
  event.preventDefault();
  const token=deviceTokenInput.value.trim();
  if(!token){deviceSetupMessage.textContent="Bitte geben Sie den Gerätezugangscode ein.";return;}
  const button=deviceSetupForm.querySelector("button");
  if(isProcessing || recorder){deviceSetupMessage.textContent="Bitte warten Sie, bis die Aufnahme abgeschlossen ist.";return;}
  button.disabled=true;deviceSetupMessage.textContent="Code wird überprüft …";isProcessing=true;pushToTalkButton.disabled=true;setQuestionsDisabled(true);
  try{
    const prefs=await window.MiaApiService.devicePreferences(token);
    stopSpeech();lastAnswer="";resetReminders();
    window.MiaApiService.saveDeviceToken(token);deviceVerified=true;applyPreferences(prefs,true);
    deviceTokenInput.value="";deviceSetupMessage.textContent="Dieses Gerät wurde erfolgreich eingerichtet.";
    deviceSetup.open=false;
    setState("active","Bereit",welcome(prefs,true));
  }catch(e){deviceSetupMessage.textContent=e.message;}
  finally{button.disabled=false;isProcessing=false;pushToTalkButton.disabled=false;setQuestionsDisabled(false);pollReminders();}
});
async function checkDevice(){
  if(!window.MiaApiService.hasDeviceToken()){setState("idle","Gerät nicht eingerichtet","Bitte lassen Sie das Gerät durch das Pflegepersonal einrichten.");return;}
  isProcessing=true;pushToTalkButton.disabled=true;setQuestionsDisabled(true);
  try{const p=await window.MiaApiService.devicePreferences();deviceVerified=true;applyPreferences(p);setState("active","Bereit",welcome(p));}
  catch(e){deviceVerified=false;resetPreferences();setState("error","Gerät nicht verfügbar","Bitte bitten Sie das Pflegepersonal, die Geräteeinrichtung zu überprüfen.");}
  finally{isProcessing=false;pushToTalkButton.disabled=false;setQuestionsDisabled(false);}
}

volumeUpButton.addEventListener("click", () => setVolume(volume + 10));
volumeDownButton.addEventListener("click", () => setVolume(volume - 10));

speechRateButton.addEventListener("click", () => {
  isSlowSpeech = !isSlowSpeech;
  updateRateControl();
});

function reminderKey(r){return r.activity_id+":"+r.version;}
function updateReminderSound(){
  reminderSound.textContent="Automatisches Vorlesen: "+(automaticReminders?"An":"Aus");
  reminderSound.setAttribute("aria-pressed",String(automaticReminders));
}
function resetReminders(){
  reminderGeneration++;
  if(activeReminderKey){stopSpeech();setState("active","Bereit");}
  dueReminders=[];attemptedReminders.clear();acknowledgedReminders.clear();pendingAcknowledgements.clear();
  reminderSignature="";reminderList.replaceChildren();reminderPanel.hidden=true;reminderStatus.textContent="";
}
function updateReminderReadButtons(){
  for(const button of reminderList.querySelectorAll("[data-reminder-read]")){
    const playing=button.dataset.reminderRead===activeReminderKey;
    button.textContent=playing?"Vorlesen stoppen":"Vorlesen";
    button.setAttribute("aria-label",(playing?"Erinnerung stoppen: ":"Erinnerung vorlesen: ")+button.dataset.reminderTitle);
  }
}
function renderReminders(){
  const signature=JSON.stringify(dueReminders);
  if(signature===reminderSignature)return;
  reminderSignature=signature;
  reminderList.replaceChildren();
  reminderPanel.hidden=!dueReminders.length;
  if(!dueReminders.length){reminderStatus.textContent="";return;}
  if(!reminderStatus.textContent)reminderStatus.textContent="Ihre anstehenden Aktivitäten.";
  for(const r of dueReminders){
    const card=document.createElement("article");
    card.className="reminder-card"+(r.priority==="high"?" important":"");
    const text=document.createElement("p");text.textContent=r.text;
    const actions=document.createElement("div");actions.className="reminder-actions";
    const read=document.createElement("button");read.type="button";read.textContent="Vorlesen";
    read.dataset.reminderRead=reminderKey(r);read.dataset.reminderTitle=r.title;read.onclick=()=>{
      if(activeReminderKey===reminderKey(r)){stopSpeech();setState("active","Wiedergabe gestoppt");return;}
      readReminder(r,true);
    };
    const dismiss=document.createElement("button");dismiss.type="button";dismiss.className="dismiss-reminder";dismiss.textContent="Verstanden";
    dismiss.setAttribute("aria-label","Erinnerung bestätigen: "+r.title);
    dismiss.disabled=pendingAcknowledgements.has(reminderKey(r));
    dismiss.onclick=()=>dismissReminder(r,dismiss);
    actions.append(read,dismiss);card.append(text,actions);reminderList.append(card);
  }
  updateReminderReadButtons();
}
function readReminder(r,manual=false){
  if(!deviceVerified||!dueReminders.some(item=>reminderKey(item)===reminderKey(r)))return;
  if(isProcessing||recorder||speechRequest||currentAudio){
    if(manual)reminderStatus.textContent="Bitte warten Sie, bis MIA fertig ist, oder stoppen Sie die Wiedergabe.";
    return;
  }
  if(!manual&&(!automaticReminders||document.hidden))return;
  const key=reminderKey(r),generation=reminderGeneration;
  attemptedReminders.add(key);
  reminderStatus.textContent="MIA liest die Erinnerung vor.";
  speak(r.text,ok=>{
    if(generation!==reminderGeneration||!dueReminders.some(item=>reminderKey(item)===key))return;
    reminderStatus.textContent=ok?"Tippen Sie auf Verstanden, um die Erinnerung zu schließen.":"Ton nicht verfügbar. Tippen Sie auf Vorlesen, um es erneut zu versuchen.";
  },{reminderKey:key});
}
async function dismissReminder(r,button){
  const key=reminderKey(r),generation=reminderGeneration;
  if(pendingAcknowledgements.has(key))return;
  pendingAcknowledgements.add(key);button.disabled=true;
  try{
    await window.MiaApiService.acknowledgeReminder(r.activity_id,r.version);
    if(generation!==reminderGeneration)return;
    acknowledgedReminders.add(key);
    dueReminders=dueReminders.filter(item=>reminderKey(item)!==key);
    if(activeReminderKey===key){stopSpeech();setState("active","Bereit");}
    reminderStatus.textContent="Erinnerung bestätigt.";renderReminders();
  }catch(e){
    if(generation!==reminderGeneration)return;
    if(e.status===401||e.status===403){deviceVerified=false;lastAnswer="";resetPreferences();resetReminders();stopSpeech();setState("error","Gerät nicht verfügbar","Bitte bitten Sie das Pflegepersonal, die Geräteeinrichtung zu überprüfen.");return;}
    reminderStatus.textContent=e.message||"Bestätigung fehlgeschlagen. Bitte erneut versuchen.";
  }finally{
    if(generation===reminderGeneration){pendingAcknowledgements.delete(key);button.disabled=false;pollReminders();}
  }
}
async function pollReminders(){
  if(!deviceVerified||reminderPoll)return;
  const generation=reminderGeneration;
  reminderPoll=true;
  try{
    const data=await window.MiaApiService.reminders();
    if(generation!==reminderGeneration||!deviceVerified)return;
    applyPreferences(data.preferences);
    dueReminders=data.reminders.filter(r=>!acknowledgedReminders.has(reminderKey(r)));
    if(activeReminderKey&&!dueReminders.some(r=>reminderKey(r)===activeReminderKey)){
      stopSpeech();setState("active","Bereit");
    }
    renderReminders();
    const next=dueReminders.find(r=>!attemptedReminders.has(reminderKey(r))&&!pendingAcknowledgements.has(reminderKey(r)));
    if(next)readReminder(next);
  }catch(e){
    if(generation!==reminderGeneration)return;
    if(activeReminderKey){stopSpeech();setState("active","Bereit");}
    dueReminders=[];renderReminders();
    if(e.status===401||e.status===403){
      deviceVerified=false;lastAnswer="";resetPreferences();resetReminders();stopSpeech();
      setState("error","Gerät nicht verfügbar","Bitte bitten Sie das Pflegepersonal, die Geräteeinrichtung zu überprüfen.");
    }
  }finally{reminderPoll=false;}
}
reminderSound.onclick=()=>{
  automaticReminders=!automaticReminders;
  localStorage.setItem("mia-reminder-sound",automaticReminders?"on":"off");
  updateReminderSound();
  if(!automaticReminders&&activeReminderKey){stopSpeech();setState("active","Bereit");}
  if(!automaticReminders)reminderStatus.textContent="Automatisches Vorlesen ist ausgeschaltet. Sie können Vorlesen weiterhin antippen.";
  else{reminderStatus.textContent="Automatisches Vorlesen ist eingeschaltet.";pollReminders();}
};
updateReminderSound();
document.addEventListener("visibilitychange",()=>{if(!document.hidden)pollReminders();});
window.addEventListener("storage",event=>{if(event.key==="mia-device-token")location.reload();});
setInterval(pollReminders,10000);

setVolume(volume);updateRateControl();
checkDevice().then(pollReminders);
