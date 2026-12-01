const adminKey = document.querySelector("#adminKey");
const message = document.querySelector("#message");

function headers() {
  return {
    "Content-Type": "application/json",
    "X-Admin-Key": adminKey.value
  };
}

async function submitJson(url, body) {
  const response = await fetch(url, { method: "POST", headers: headers(), body: JSON.stringify(body) });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Anfrage fehlgeschlagen");
  message.textContent = "Gespeichert. " + JSON.stringify(data);
}

document.querySelector("#activityForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  try { await submitJson("/v1/admin/activities", data); }
  catch (error) { message.textContent = error.message; }
});

document.querySelector("#mealForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  try { await submitJson("/v1/admin/menus", data); }
  catch (error) { message.textContent = error.message; }
});

document.querySelector("#publishForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const data = Object.fromEntries(new FormData(event.currentTarget));
  data.id = Number(data.id);
  try { await submitJson("/v1/admin/publish", data); }
  catch (error) { message.textContent = error.message; }
});
