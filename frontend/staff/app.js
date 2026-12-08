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
adminKey.addEventListener("change", loadResidents);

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
  } catch (error) {
    message.textContent = error.message;
  }
});

loadResidents();
