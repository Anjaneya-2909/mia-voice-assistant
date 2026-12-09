const adminKey = document.querySelector("#adminKey");
const message = document.querySelector("#message");
const residentForm = document.querySelector("#residentForm");
const residentIdInput = document.querySelector("#residentId");
const residentList = document.querySelector("#residentList");
const residentSearch = document.querySelector("#residentSearch");
const residentMessage = document.querySelector("#residentMessage");
const deviceMessage = document.querySelector("#deviceMessage");
const activityResidentId = document.querySelector("#activityResidentId");

function headers() {
  return {
    "Content-Type": "application/json",
    "X-Admin-Key": adminKey.value.trim()
  };
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    method: options.method || "GET",
    headers: headers(),
    body: options.body ? JSON.stringify(options.body) : undefined
  });
  const data = await response.json();
  if (!response.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((item) => item.msg).join(". ")
      : data.detail;
    throw new Error(detail || "Die Anfrage ist fehlgeschlagen.");
  }
  return data;
}

function residentFormData() {
  const values = Object.fromEntries(new FormData(residentForm));
  return {
    full_name: values.full_name,
    age: values.age ? Number(values.age) : null,
    date_of_birth: values.date_of_birth || null,
    room_number: values.room_number || null,
    preferred_name: values.preferred_name || null,
    preferred_language: values.preferred_language,
    voice_rate: Number(values.voice_rate),
    voice_volume: Number(values.voice_volume),
    general_notes: values.general_notes || null,
    emergency_contact: values.emergency_contact || null,
    emergency_contact_authorized: values.emergency_contact_authorized === "on"
  };
}

function resetResidentForm() {
  residentForm.reset();
  residentIdInput.value = "";
  document.querySelector("#residentFormHeading").textContent = "Bewohner hinzufügen";
  document.querySelector("#saveResidentButton").textContent = "Bewohner speichern";
  document.querySelector("#cancelResidentEditButton").hidden = true;
}

async function editResident(id) {
  const resident = await requestJson(`/v1/admin/residents/${id}`);
  residentIdInput.value = resident.id;
  for (const field of [
    "full_name",
    "age",
    "date_of_birth",
    "room_number",
    "preferred_name",
    "preferred_language",
    "voice_rate",
    "voice_volume",
    "general_notes",
    "emergency_contact",
    "emergency_contact_authorized"
  ]) {
    const input = residentForm.elements.namedItem(field);
    if (input.type === "checkbox") {
      input.checked = Boolean(resident[field]);
    } else {
      input.value = resident[field] ?? "";
    }
  }
  document.querySelector("#residentFormHeading").textContent =
    `Bewohner ${resident.id} bearbeiten`;
  document.querySelector("#saveResidentButton").textContent = "Änderungen speichern";
  document.querySelector("#cancelResidentEditButton").hidden = false;
  residentForm.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function assignDevice(resident) {
  const device = await requestJson(
    `/v1/admin/residents/${resident.id}/devices`,
    {
      method: "POST",
      body: { label: `MIA-Gerät für Bewohner ${resident.id}` }
    }
  );
  deviceMessage.textContent = `Gerät ${device.device_id} wurde zugewiesen.`;
  showFeedback("Gerät erfolgreich zugewiesen", `${resident.full_name} · Geräte-ID ${device.device_id}`);
  const code = document.createElement("input"); code.readOnly = true; code.value = device.device_token; code.setAttribute("aria-label", "Gerätezugangscode");
  const guidance = document.createElement("p"); guidance.textContent = "Öffnen Sie die Bewohneroberfläche, fügen Sie den Code unter Geräteeinrichtung ein und klicken Sie auf Gerät speichern. Der Code wird nur einmal angezeigt.";
  feedbackExtra.append(code, guidance);
  addAction("Code kopieren", async () => { try { await navigator.clipboard.writeText(code.value); feedbackText.textContent = "Code kopiert."; } catch { code.select(); feedbackText.textContent = "Bitte kopieren Sie den markierten Code manuell."; } });
}

function createResidentAction(label, action, callback) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", async () => {
    try {
      await busy(button, () => callback(action));
    } catch (error) {
      residentMessage.textContent = error.message;
      showFeedback("Fehler", error.message);
    }
  });
  return button;
}

function renderResidents(residents) {
  residentList.replaceChildren();


  for (const resident of residents) {
    const item = document.createElement("li");
    const summary = document.createElement("div");
    const name = document.createElement("strong");
    const details = document.createElement("p");
    const actions = document.createElement("div");
    name.textContent = `${resident.full_name} (ID ${resident.id})`;
    details.textContent =
      `Zimmer: ${resident.room_number || "—"} · ` +
      `${resident.is_active ? "Aktiv" : "Inaktiv"}`;
    actions.className = "resident-actions";
    summary.append(name, details);
    actions.append(
      createResidentAction("Bearbeiten", resident.id, editResident)
    );
    if (resident.is_active) {
      actions.append(
        createResidentAction("Gerät zuweisen", resident, assignDevice),
        createResidentAction("Deaktivieren", resident.id, async (id) => {
          if (!window.confirm("Bewohner und zugeordnete Geräte deaktivieren?")) return;
          await requestJson(`/v1/admin/residents/${id}/deactivate`, {
            method: "POST"
          });
          residentMessage.textContent = "Bewohner wurde deaktiviert.";
          showFeedback("Bewohner deaktiviert", `Bewohner-ID ${id}. Zugeordnete Geräte wurden deaktiviert.`);
          await loadResidents();
        })
      );
    }
    item.append(summary, actions);
    residentList.append(item);
  }
  if (residents.length === 0) {
    const empty = document.createElement("li");
    empty.textContent = "Keine Bewohner gefunden.";
    residentList.append(empty);
  }
}

let residentRequest=0;
async function loadResidents() {
  const seq=++residentRequest;
  const params = new URLSearchParams({ include_inactive: "true" });
  if (residentSearch.value.trim()) params.set("q", residentSearch.value.trim());
  try {
    if (!adminKey.value.trim()) throw new Error("Bitte Administrator-Schlüssel eingeben.");
    const result = await requestJson(`/v1/admin/residents?${params}`);
    if(seq!==residentRequest) return;
    renderResidents(result.residents);
    const all = residentSearch.value.trim() ? await requestJson("/v1/admin/residents") : result;
    if(seq!==residentRequest) return;
    const selected = activityResidentId.value;
    activityResidentId.replaceChildren(new Option("Bewohner auswählen", ""), new Option("Alle Bewohner", "shared"));
    for (const r of all.residents.filter(r => r.is_active)) activityResidentId.add(new Option(`${r.full_name} (ID ${r.id})`, String(r.id)));
    activityResidentId.value = selected;
    residentMessage.textContent = "";
  } catch (error) {
    if(seq!==residentRequest) return;
    residentList.replaceChildren();
    activityResidentId.replaceChildren(new Option("Bewohner auswählen", ""));
    residentMessage.textContent = error.message;
  }
}

residentForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = Number(residentIdInput.value);
  const button = document.querySelector("#saveResidentButton");
  if (button.disabled) return;
  try {
    await busy(button, async () => {
    const result = await requestJson(
      id ? `/v1/admin/residents/${id}` : "/v1/admin/residents",
      {
        method: id ? "PUT" : "POST",
        body: residentFormData()
      }
    );
    residentMessage.textContent = id
      ? `Bewohner ${result.id} wurde aktualisiert.`
      : `Bewohner ${result.id} wurde angelegt.`;
    showFeedback(id ? "Änderungen gespeichert" : "Bewohner erfolgreich angelegt", `${result.full_name} · Bewohner-ID ${result.id}`);
    await loadResidents();
    });
    resetResidentForm();
  } catch (error) {
    residentMessage.textContent = error.message;
    showFeedback("Speichern fehlgeschlagen", error.message);
  }
});

document.querySelector("#cancelResidentEditButton").addEventListener("click", resetResidentForm);
document.querySelector("#searchResidentsButton").addEventListener("click", () => busy(document.querySelector("#searchResidentsButton"), loadResidents));
adminKey.addEventListener("change", loadResidents);

const dialog = document.querySelector("#feedbackDialog");
const feedbackText = document.querySelector("#feedbackText");
const feedbackExtra = document.querySelector("#feedbackExtra");
const feedbackActions = document.querySelector("#feedbackActions");
function showFeedback(title, text) {
  document.querySelector("#feedbackTitle").textContent = title;
  feedbackText.textContent = text;
  feedbackExtra.replaceChildren(); feedbackActions.replaceChildren();
  if (!dialog.open) dialog.showModal();
}
document.querySelector("#closeFeedback").onclick = () => dialog.close();
dialog.addEventListener("close", () => { if (!dialog.open) { feedbackExtra.replaceChildren(); feedbackActions.replaceChildren(); feedbackText.textContent = ""; } });
function addAction(label, fn) {
  const button = document.createElement("button"); button.type = "button"; button.textContent = label;
  button.onclick = async () => { try { await busy(button, fn); } catch (e) { feedbackText.textContent = e.message; } };
  feedbackActions.append(button);
}
async function busy(button, fn) {
  if (button.disabled) return;
  const label = button.textContent; button.disabled = true; button.textContent = "Bitte warten …"; button.setAttribute("aria-busy", "true");
  try { return await fn(); } finally { button.disabled = false; button.textContent = label; button.removeAttribute("aria-busy"); }
}
async function publishEntry(kind, id) {
  await requestJson("/v1/admin/publish", {method:"POST", body:{kind,id}});
  message.textContent = `Eintrag ${id} veröffentlicht.`;
  showFeedback("Erfolgreich veröffentlicht", message.textContent);
  await loadSchedule(); await loadContent();
}
for (const [formId, kind, endpoint] of [["activityForm","activity","activities"],["mealForm","meal","menus"]]) {
  const form = document.getElementById(formId);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    try { await busy(form.querySelector("button[type=submit]"), async () => {
      const data = Object.fromEntries(new FormData(form));
      if (kind === "activity") data.resident_id = data.resident_id === "shared" ? null : Number(data.resident_id);
       const editId = form.dataset.editId;
      const result = await requestJson(`/v1/admin/${endpoint}${editId ? "/" + editId : ""}`, {method:editId ? "PUT" : "POST",body:data});
      message.textContent = `Entwurf gespeichert. ID ${result.id}.`;
      form.reset();
      showFeedback("Entwurf erfolgreich gespeichert", `${data.title || data.option_description} · ID ${result.id} · Noch nicht veröffentlicht.`);
      addAction("Jetzt veröffentlichen", () => publishEntry(kind,result.id));
      await loadSchedule(); await loadContent();
    }); } catch(e) { showFeedback("Speichern fehlgeschlagen",e.message); }
  });
}
const publishForm = document.querySelector("#publishForm");
publishForm.addEventListener("submit", async event => {
  event.preventDefault(); const data = Object.fromEntries(new FormData(publishForm));
  try { await busy(publishForm.querySelector("button"), async () => { await publishEntry(data.kind,Number(data.id)); publishForm.reset(); }); }
  catch(e) { showFeedback("Veröffentlichung fehlgeschlagen",e.message); }
});
let content = {activities:[],meals:[]}; let contentRequest = 0;
function renderContent() {
  const status = document.querySelector("#statusFilter").value;
  const search = document.querySelector("#contentSearch").value.toLocaleLowerCase("de").trim();
  for (const [key,kind,target] of [["activities","activity","activityList"],["meals","meal","mealList"]]) {
    const list = document.getElementById(target); list.replaceChildren();
    for (const r of content[key]) {
      const title = r.title || `${r.meal_type}: ${r.option_description}`;
      const detail = `ID ${r.id} · ${r.date} ${r.start_time || ""} · ${r.resident_name || (kind === "activity" ? "Alle Bewohner" : "Alle Bewohner")} ${r.location || ""}`;
      if ((status && r.status !== status) || (search && !`${title} ${detail}`.toLocaleLowerCase("de").includes(search))) continue;
      const row = document.createElement("article"); const name = document.createElement("strong"); name.textContent = title;
      const info = document.createElement("p"); info.textContent = detail;
      const tag = document.createElement("span"); tag.className = `status-tag ${r.status === "published" ? "published" : "draft"}`; tag.textContent = r.status === "published" ? "Veröffentlicht" : r.status === "draft" ? "Entwurf" : r.status;
      row.append(name,info,tag);
      if (r.status === "draft") { const btn = document.createElement("button"); btn.textContent = "Veröffentlichen"; btn.onclick = () => { showFeedback("Entwurf veröffentlichen?", `${title} · ID ${r.id}`); addAction("Jetzt veröffentlichen", () => publishEntry(kind,r.id)); }; row.append(btn); }
      const actions = document.createElement("div"); actions.className = "resident-actions";
      const edit = element("button", "Bearbeiten"); edit.type = "button";
      edit.onclick = () => editScheduleEntry(kind, r);
      const del = element("button", "Löschen", "danger-action"); del.type = "button";
      del.onclick = () => { showFeedback("Eintrag endgültig löschen?", `${title} · ID ${r.id}`); addAction("Endgültig löschen", async () => { await requestJson(`/v1/admin/${kind === "activity" ? "activities" : "menus"}/${r.id}`, {method:"DELETE"}); showFeedback("Eintrag gelöscht", title); await loadSchedule(); await loadContent(); }); };
      actions.append(edit, del); row.append(actions);
      list.append(row);
    }
    if (!list.children.length) list.textContent = "Keine Einträge gefunden.";
  }
}
async function loadContent() {
  const seq = ++contentRequest; const status = document.querySelector("#contentStatus"); status.textContent = "Einträge werden geladen …";
  try { if (!adminKey.value.trim()) throw new Error("Bitte Administrator-Schlüssel eingeben."); const start = weekStart(scheduleDate.value); const params = new URLSearchParams({start_date:localISO(start),end_date:localISO(addDays(start,6))}); const a = await requestJson(`/v1/admin/schedule?${params}`); const m = a; if(seq !== contentRequest) return; content = {activities:a.activities,meals:m.meals}; renderContent(); status.textContent = "Übersicht aktuell."; }
  catch(e) { if(seq !== contentRequest) return; content = {activities:[],meals:[]}; renderContent(); status.textContent = e.message; }
}
document.querySelector("#statusFilter").onchange = renderContent;
document.querySelector("#contentSearch").oninput = renderContent;
document.querySelector("#refreshContent").onclick = loadContent;
adminKey.addEventListener("change",loadContent);


const scheduleDate = document.querySelector("#scheduleDate");
const scheduleList = document.querySelector("#scheduleList");
const scheduleMessage = document.querySelector("#scheduleMessage");
let scheduleRequest = 0;
function localISO(d) {
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,"0")}-${String(d.getDate()).padStart(2,"0")}`;
}
function weekStart(value) {
  const d = new Date(value + "T12:00:00");
  d.setDate(d.getDate() - (d.getDay()+6)%7);
  return d;
}
function addDays(d, n) {
  const result = new Date(d); result.setDate(result.getDate()+n); return result;
}
function element(tag, text, cls) {
  const node = document.createElement(tag); node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
function renderSchedule(data, start) {
  scheduleList.replaceChildren();
  for (let i=0; i<7; i++) {
    const day = addDays(start,i), key = localISO(day);
    const block = element("article", "", "schedule-day");
    block.append(element("h3", day.toLocaleDateString("de-DE", {weekday:"long", day:"2-digit", month:"2-digit", year:"numeric"})));
    for (const [heading, rows, activity] of [["Aktivitäten",data.activities,true],["Speiseplan",data.meals,false]]) {
      block.append(element("h4",heading));
      const entries = rows.filter(row => row.date === key);
      if (!entries.length) block.append(element("p","Keine Einträge."));
      for (const row of entries) {
        const entry = element("div","","schedule-entry");
        entry.append(element("strong", activity ? `${row.start_time || "Ohne Uhrzeit"}${row.end_time ? "–"+row.end_time : ""} · ${row.title}` : row.meal_type));
        entry.append(element("p", activity ? [row.resident_id === null ? "Alle Bewohner" : row.resident_name || `Bewohner ${row.resident_id}`,row.location,row.description].filter(Boolean).join(" · ") : row.option_description));
        entry.append(element("small", `ID ${row.id} · ${row.status === "published" ? "Veröffentlicht" : row.status === "draft" ? "Entwurf" : row.status}`));
        block.append(entry);
      }
    }
    scheduleList.append(block);
  }
}
async function loadSchedule() {
  const request = ++scheduleRequest;
  scheduleList.replaceChildren();
  if (!adminKey.value.trim()) { scheduleMessage.textContent = "Bitte Administrator-Schlüssel eingeben."; return; }
  if (!scheduleDate.value) { scheduleMessage.textContent = "Bitte Datum auswählen."; return; }
  const start = weekStart(scheduleDate.value);
  const params = new URLSearchParams({start_date:localISO(start),end_date:localISO(addDays(start,6))});
  scheduleMessage.textContent = "Plan wird geladen …";
  try {
    const data = await requestJson(`/v1/admin/schedule?${params}`);
    if (request !== scheduleRequest) return;
    renderSchedule(data,start);
    scheduleMessage.textContent = `${data.activities.length} Aktivitäten · ${data.meals.length} Mahlzeiten`;
  } catch (error) {
    if (request === scheduleRequest) scheduleMessage.textContent = error.message;
  }
}
scheduleDate.value = localISO(new Date());
scheduleDate.addEventListener("change",()=>{loadSchedule();loadContent();});
document.querySelector("#refreshSchedule").addEventListener("click",loadSchedule);
for (const [id,delta] of [["previousWeek",-7],["nextWeek",7]]) {
  document.querySelector("#"+id).addEventListener("click",()=>{
    scheduleDate.value = localISO(addDays(weekStart(scheduleDate.value || localISO(new Date())),delta));
    loadSchedule(); loadContent();
  });
}


adminKey.addEventListener("change",loadSchedule);
adminKey.addEventListener("input",()=>{residentRequest++;scheduleRequest++;contentRequest++;residentList.replaceChildren();activityResidentId.replaceChildren(new Option("Bewohner auswählen", ""));scheduleList.replaceChildren();content={activities:[],meals:[]};renderContent();scheduleMessage.textContent="Schlüssel bestätigen, um den Plan zu laden.";deviceMessage.textContent="";if(dialog.open)dialog.close();});
loadResidents();loadSchedule();loadContent();

function resetScheduleForm(form) {
  form.reset(); delete form.dataset.editId;
  form.querySelector('button[type="submit"]').textContent = "Als Entwurf speichern";
  form.querySelector('.cancel-schedule-edit').hidden = true;
}
function editScheduleEntry(kind, entry) {
  const form = document.getElementById(kind === "activity" ? "activityForm" : "mealForm");
  resetScheduleForm(form);
  for (const field of (kind === "activity" ? ["resident_id","title","description","date","start_time","end_time","location"] : ["date","meal_type","option_description"])) {
    const input = form.elements.namedItem(field);
    input.value = field === "resident_id" && entry[field] === null ? "shared" : (entry[field] ?? "");
  }
  form.dataset.editId = String(entry.id);
  form.querySelector('button[type="submit"]').textContent = "Änderungen als Entwurf speichern";
  form.querySelector('.cancel-schedule-edit').hidden = false;
  form.scrollIntoView({behavior:"smooth",block:"start"});
}
for (const id of ["activityForm","mealForm"]) {
  const form = document.getElementById(id);
  form.querySelector('.cancel-schedule-edit').onclick = () => resetScheduleForm(form);
}
adminKey.addEventListener("input", () => { for (const id of ["activityForm","mealForm"]) resetScheduleForm(document.getElementById(id)); });
