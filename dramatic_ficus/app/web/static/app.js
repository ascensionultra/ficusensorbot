"use strict";

const ui = Object.fromEntries([
  "plants", "empty", "plant-view", "humidity", "progress", "status", "drama", "updated",
  "slider", "preview", "controls", "events", "no-events", "action-error", "connection",
  "set", "water", "dry",
].map((id) => [id, document.getElementById(id)]));

const statuses = { healthy: "Здоров", thirsty: "Хочет пить", critical: "Критическое состояние" };
const eventLabels = {
  registered: "Регистрация", humidity_set: "Влажность установлена", watered: "Полив",
  dried: "Высушивание", natural_drying: "Естественное высыхание",
  drama_changed: "Уровень драмы изменён", notification_sent: "Уведомление отправлено",
};
const localTime = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "medium" });

let selectedId = null;
let revision = 0;
let dirtySlider = false;
let writing = false;
let refreshing = null;
let refreshQueued = false;

async function request(path, options) {
  try {
    const response = await fetch(path, { ...options, cache: "no-store" });
    if (response.ok) return await response.json();
    const data = await response.json().catch(() => null);
    const detail = typeof data?.detail === "string" ? data.detail : null;
    throw new Error(detail || (response.status === 422
      ? "Проверьте введённое значение."
      : `Панель вернула ошибку (${response.status}).`));
  } catch (error) {
    if (error instanceof TypeError) throw new Error("Нет связи с локальной панелью.");
    throw error;
  }
}

function showConnection(error = null) {
  ui.connection.textContent = error ? error.message : "Панель подключена";
  ui.connection.classList.toggle("error", Boolean(error));
}

function showActionError(error = null) {
  ui["action-error"].textContent = error?.message ?? "";
  ui["action-error"].hidden = !error;
}

function selectPlant(id) {
  if (selectedId === id) return;
  selectedId = id;
  revision += 1;
  dirtySlider = false;
  ui["plant-view"].hidden = true;
  showActionError();
}

function renderOptions(plants) {
  if (!plants.some((plant) => plant.telegram_user_id === selectedId)) {
    selectPlant(plants[0]?.telegram_user_id ?? null);
  }
  const options = plants.map((plant) => {
    const option = document.createElement("option");
    option.value = String(plant.telegram_user_id);
    option.textContent = `${plant.display_name} · ${plant.telegram_user_id}`;
    return option;
  });
  const consistent = options.length === ui.plants.options.length && options.every((option, index) => {
    const current = ui.plants.options[index];
    return option.value === current.value && option.textContent === current.textContent;
  });
  if (!consistent) ui.plants.replaceChildren(...options);
  if (selectedId !== null) ui.plants.value = String(selectedId);
  ui.plants.disabled = options.length === 0;
  ui.empty.hidden = options.length !== 0;
}

function updatePreview() {
  ui.preview.value = `${ui.slider.value}%`;
}

function renderPlant(plant) {
  ui.humidity.textContent = `${plant.humidity}%`;
  ui.progress.value = plant.humidity;
  ui.status.textContent = statuses[plant.status];
  ui.status.dataset.status = plant.status;
  ui.drama.textContent = `${plant.drama_level}/5`;
  ui.updated.dateTime = plant.updated_at;
  ui.updated.textContent = localTime.format(new Date(plant.updated_at));
  if (!dirtySlider) {
    ui.slider.value = plant.humidity;
    updatePreview();
  }
  ui["plant-view"].hidden = false;
  ui.controls.disabled = writing;
}

function renderEvents(events) {
  ui.events.replaceChildren(...events.map((event) => {
    const item = document.createElement("li");
    const label = eventLabels[event.type] ?? event.type;
    const values = [event.old_value, event.new_value].filter((value) => value !== null);
    item.textContent = values.length ? `${label} · ${values.join(" → ")}` : label;
    const time = document.createElement("time");
    time.dateTime = event.created_at;
    time.textContent = localTime.format(new Date(event.created_at));
    item.append(time);
    if (event.message) {
      const message = document.createElement("p");
      message.textContent = event.message;
      item.append(message);
    }
    return item;
  }));
  ui["no-events"].hidden = events.length !== 0;
}

async function refresh() {
  let snapshot = revision;
  try {
    const plants = await request("/api/plants");
    if (snapshot !== revision) return;
    renderOptions(plants);
    snapshot = revision;
    if (selectedId !== null) {
      const base = `/api/plants/${selectedId}`;
      const results = await Promise.allSettled([
        request(base), request(`${base}/events`),
      ]);
      if (snapshot !== revision) return;
      const [plant, events] = results.map((result) => {
        if (result.status === "rejected") throw result.reason;
        return result.value;
      });
      renderPlant(plant);
      renderEvents(events);
    }
    showConnection();
  } catch (error) {
    if (snapshot === revision) showConnection(error);
  }
}

function queueRefresh() {
  refreshQueued = true;
  if (refreshing === null) {
    refreshing = (async () => {
      try {
        while (refreshQueued) {
          refreshQueued = false;
          await refresh();
        }
      } finally {
        refreshing = null;
      }
    })();
  }
  return refreshing;
}

async function poll() {
  await queueRefresh();
  setTimeout(poll, 5000);
}

async function changeHumidity(action) {
  if (writing || selectedId === null) return;
  const id = selectedId;
  const snapshot = ++revision;
  writing = true;
  ui.controls.disabled = true;
  showActionError();
  const options = { method: "POST", headers: { "X-Local-Panel": "1" } };
  if (action === "humidity") {
    options.method = "PUT";
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify({ value: Number(ui.slider.value) });
  }
  try {
    const plant = await request(`/api/plants/${id}/${action}`, options);
    if (snapshot === revision) {
      revision += 1;
      dirtySlider = false;
      renderPlant(plant);
    }
    await queueRefresh();
  } catch (error) {
    if (snapshot === revision) showActionError(error);
  } finally {
    writing = false;
    ui.controls.disabled = false;
  }
}

ui.plants.addEventListener("change", () => {
  selectPlant(Number(ui.plants.value));
  queueRefresh();
});
ui.slider.addEventListener("input", () => {
  dirtySlider = true;
  updatePreview();
});
ui.set.addEventListener("click", () => changeHumidity("humidity"));
ui.water.addEventListener("click", () => changeHumidity("water"));
ui.dry.addEventListener("click", () => changeHumidity("dry"));
poll();
