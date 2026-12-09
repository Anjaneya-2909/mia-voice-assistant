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
  deviceMessage.textContent =
    `Einmaliger Gerätecode für ${resident.full_name}: ${device.device_token}. ` +
    "Kopieren Sie ihn auf das zugeordnete Bewohnergerät.";
}

function createResidentAction(label, action, callback) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = label;
  button.addEventListener("click", async () => {
    try {
      await callback(action);
    } catch (error) {
      residentMessage.textContent = error.message;
    }
  });
  return button;
}

function renderResidents(residents) {
  residentList.replaceChildren();
  activityResidentId.replaceChildren(new Option("Bewohner auswählen", ""));

  for (const resident of residents) {
    if (resident.is_active) {
      activityResidentId.add(
        new Option(`${resident.full_name} (ID ${resident.id})`, String(resident.id))
      );
    }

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

async function loadResidents() {
  const params = new URLSearchParams({ include_inactive: "true" });
  if (residentSearch.value.trim()) params.set("q", residentSearch.value.trim());
  try {
    const result = await requestJson(`/v1/admin/residents?${params}`);
    renderResidents(result.residents);
  } catch (error) {
    residentMessage.textContent = error.message;
  }
}

residentForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const id = Number(residentIdInput.value);
  try {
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
    resetResidentForm();
    await loadResidents();
  } catch (error) {
    residentMessage.textContent = error.message;
  }
});

document.querySelector("#cancelResidentEditButton").addEventListener("click", resetResidentForm);
document.querySelector("#searchResidentsButton").addEventListener("click", loadResidents);
adminKey.addEventListener("change", () => { loadResidents(); loadSchedule(); });
adminKey.addEventListener("input", () => { scheduleRequest++; scheduleList.replaceChildren(); scheduleMessage.textContent = "Schlüssel bestätigen, um den Plan zu laden."; });

document.querySelector("#activityForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  data.resident_id = Number(data.resident_id);
  try {
    const result = await requestJson("/v1/admin/activities", {
      method: "POST",
      body: data
    });
    message.textContent = `Entwurf gespeichert. ID ${result.id}.`;
    await loadSchedule();
  } catch (error) {
    message.textContent = error.message;
  }
});

document.querySelector("#mealForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  try {
    const result = await requestJson("/v1/admin/menus", {
      method: "POST",
      body: data
    });
    message.textContent = `Entwurf gespeichert. ID ${result.id}.`;
    await loadSchedule();
  } catch (error) {
    message.textContent = error.message;
  }
});

document.querySelector("#publishForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  data.id = Number(data.id);
  try {
    const result = await requestJson("/v1/admin/publish", {
      method: "POST",
      body: data
    });
    message.textContent = `Eintrag ${result.id} veröffentlicht.`;
    await loadSchedule();
  } catch (error) {
    message.textContent = error.message;
  }
});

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
scheduleDate.addEventListener("change",loadSchedule);
document.querySelector("#refreshSchedule").addEventListener("click",loadSchedule);
for (const [id,delta] of [["previousWeek",-7],["nextWeek",7]]) {
  document.querySelector("#"+id).addEventListener("click",()=>{
    scheduleDate.value = localISO(addDays(weekStart(scheduleDate.value || localISO(new Date())),delta));
    loadSchedule();
  });
}
loadResidents();
loadSchedule();
