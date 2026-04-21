const TOKEN_KEY = "chronomed.token";

const state = {
  token: localStorage.getItem(TOKEN_KEY),
  profile: null,
  summary: null,
  entries: [],
  report: null,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

document.addEventListener("DOMContentLoaded", () => {
  bindAuth();
  bindTabs();
  bindForms();
  bindRangeOutputs();
  boot();
});

async function boot() {
  await checkApi();
  if (!state.token) {
    showAuth();
    return;
  }

  try {
    await loadAll();
    showApp();
  } catch (error) {
    state.token = null;
    localStorage.removeItem(TOKEN_KEY);
    showAuth();
  }
}

async function loadAll() {
  await Promise.all([loadProfile(), loadSummary(), loadEntries(), loadReport()]);
}

async function api(path, options = {}) {
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (state.token) headers.Authorization = `Bearer ${state.token}`;

  const response = await fetch(path, { ...options, headers });
  if (response.status === 401) {
    state.token = null;
    localStorage.removeItem(TOKEN_KEY);
    showAuth();
  }

  if (!response.ok) {
    const payload = await response.text();
    let message = payload || `HTTP ${response.status}`;
    try {
      message = JSON.parse(payload).detail || message;
    } catch {
      // Keep raw response text.
    }
    throw new Error(message);
  }

  return response.json();
}

async function checkApi() {
  try {
    await api("/api/health");
    $("#apiStatus").textContent = "онлайн";
    $("#apiStatus").classList.add("ok");
  } catch {
    $("#apiStatus").textContent = "нет связи";
    $("#apiStatus").classList.remove("ok");
  }
}

function bindAuth() {
  $("#showRegister").addEventListener("click", () => setAuthMode("register"));
  $("#showLogin").addEventListener("click", () => setAuthMode("login"));
  $("#nextRegisterStep").addEventListener("click", () => {
    const form = $("#registerForm");
    const required = ["name", "condition", "age"];
    const valid = required.every((name) => form.elements[name].reportValidity());
    if (valid) setRegisterStep(2);
  });
  $("#prevRegisterStep").addEventListener("click", () => setRegisterStep(1));

  $("#registerForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const payload = profilePayload(event.currentTarget);
    payload.email = event.currentTarget.elements.email.value.trim();
    payload.password = event.currentTarget.elements.password.value;

    const result = await api("/api/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    await completeAuth(result);
    showToast("Аккаунт создан");
  });

  $("#loginForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const result = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        email: form.elements.email.value.trim(),
        password: form.elements.password.value,
      }),
    });
    await completeAuth(result);
    showToast("Вы вошли");
  });

  $("#logoutButton").addEventListener("click", async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      // Local logout still matters if the server session is already gone.
    }
    state.token = null;
    localStorage.removeItem(TOKEN_KEY);
    showAuth();
  });
}

function bindTabs() {
  $$(".tab").forEach((button) => {
    button.addEventListener("click", () => {
      $$(".tab").forEach((item) => item.classList.remove("active"));
      $$(".screen").forEach((screen) => screen.classList.remove("active"));
      button.classList.add("active");
      $(`#${button.dataset.tab}`).classList.add("active");
    });
  });
}

function bindForms() {
  $("#entryForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = Object.fromEntries(new FormData(form).entries());
    const payload = {
      content: data.content,
      pain_level: Number(data.pain_level),
      mood: Number(data.mood),
      energy: Number(data.energy),
      sleep_hours: data.sleep_hours === "" ? null : Number(data.sleep_hours),
      medication_taken: form.elements.medication_taken.checked,
      triggers: data.triggers || "",
    };

    await api("/api/diary/entries", {
      method: "POST",
      body: JSON.stringify(payload),
    });

    form.reset();
    form.elements.pain_level.value = 3;
    form.elements.mood.value = 4;
    form.elements.energy.value = 3;
    form.elements.sleep_hours.value = 7;
    form.elements.medication_taken.checked = true;
    updateOutputs();
    await Promise.all([loadSummary(), loadEntries(), loadReport()]);
    showToast("Запись сохранена");
  });

  $("#profileForm").addEventListener("submit", async (event) => {
    event.preventDefault();
    await api("/api/profile", {
      method: "PUT",
      body: JSON.stringify(profilePayload(event.currentTarget)),
    });

    await Promise.all([loadProfile(), loadReport()]);
    showToast("Профиль обновлен");
  });

  $("#refreshReport").addEventListener("click", async () => {
    await loadReport();
    showToast("Отчет обновлен");
  });

  $("#clearDiary").addEventListener("click", async () => {
    await api("/api/account/clear-diary", { method: "POST" });
    await Promise.all([loadSummary(), loadEntries(), loadReport()]);
    showToast("Дневник очищен");
  });
}

function bindRangeOutputs() {
  ["pain_level", "mood", "energy"].forEach((name) => {
    $(`#entryForm [name="${name}"]`).addEventListener("input", updateOutputs);
  });
  updateOutputs();
}

async function completeAuth(result) {
  state.token = result.token;
  localStorage.setItem(TOKEN_KEY, state.token);
  await loadAll();
  showApp();
}

async function loadProfile() {
  state.profile = await api("/api/profile");
  $("#patientName").textContent = state.profile.name;
  $("#patientMeta").textContent = `${state.profile.condition}, ${state.profile.age} лет`;

  const form = $("#profileForm");
  for (const field of ["name", "condition", "age", "sex", "weight_kg", "height_cm", "city", "doctor_name"]) {
    form.elements[field].value = state.profile[field] ?? "";
  }
  form.elements.medications.value = state.profile.medications
    .map((item) => [item.name, item.dosage, item.schedule].filter(Boolean).join(" "))
    .join("\n");
}

async function loadSummary() {
  state.summary = await api("/api/analytics/summary?days=14");
  $("#avgPain").textContent = valueOrDash(state.summary.average_pain);
  $("#avgMood").textContent = valueOrDash(state.summary.average_mood);
  $("#avgEnergy").textContent = valueOrDash(state.summary.average_energy);
  $("#adherence").textContent = state.summary.medication_adherence === null ? "-" : `${state.summary.medication_adherence}%`;
  $("#entryCount").textContent = pluralizeEntries(state.summary.entries_count);
  renderFlags();
  renderTimeline();
}

async function loadEntries() {
  state.entries = await api("/api/diary/entries?limit=20");
  renderEntries();
}

async function loadReport() {
  state.report = await api("/api/reports/doctor?days=14");
  renderReport();
}

function profilePayload(form) {
  const data = Object.fromEntries(new FormData(form).entries());
  return {
    name: data.name,
    condition: data.condition,
    age: Number(data.age),
    sex: data.sex || null,
    weight_kg: data.weight_kg === "" ? null : Number(data.weight_kg),
    height_cm: data.height_cm === "" ? null : Number(data.height_cm),
    city: data.city || null,
    doctor_name: data.doctor_name || null,
    medications: medicationLines(data.medications || ""),
  };
}

function medicationLines(value) {
  return value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => ({ name: line }));
}

function setAuthMode(mode) {
  const register = mode === "register";
  $("#registerForm").classList.toggle("hidden", !register);
  $("#loginForm").classList.toggle("hidden", register);
  $("#showRegister").classList.toggle("active", register);
  $("#showLogin").classList.toggle("active", !register);
}

function setRegisterStep(step) {
  $$("#registerForm .step").forEach((item) => {
    item.classList.toggle("active", item.dataset.step === String(step));
  });
}

function showAuth() {
  $("#authRoot").classList.remove("hidden");
  $("#appRoot").classList.add("hidden");
}

function showApp() {
  $("#authRoot").classList.add("hidden");
  $("#appRoot").classList.remove("hidden");
}

function updateOutputs() {
  $("#painOut").textContent = $("#entryForm").elements.pain_level.value;
  $("#moodOut").textContent = $("#entryForm").elements.mood.value;
  $("#energyOut").textContent = $("#entryForm").elements.energy.value;
}

function renderFlags() {
  $("#flags").innerHTML = state.summary.flags
    .map((flag) => `<li>${escapeHtml(flag)}</li>`)
    .join("");
}

function renderTimeline() {
  const timeline = $("#timeline");
  const points = state.summary.timeline.slice(-14);
  if (!points.length) {
    timeline.innerHTML = `<p class="muted">Нет данных</p>`;
    return;
  }

  timeline.innerHTML = points
    .map((point) => {
      const height = 18 + point.pain_level * 13;
      const label = point.date.slice(8, 10);
      return `<div class="bar" style="height:${height}px" data-label="${label}" title="Боль: ${point.pain_level}, настроение: ${point.mood}"></div>`;
    })
    .join("");
}

function renderEntries() {
  const root = $("#entries");
  if (!state.entries.length) {
    root.innerHTML = `<p class="muted">Записей пока нет</p>`;
    return;
  }

  root.innerHTML = state.entries
    .map(
      (entry) => `
      <article class="entry">
        <header>
          <span>${formatDate(entry.created_at)}</span>
          <span>боль ${entry.pain_level}/10</span>
        </header>
        <p>${escapeHtml(entry.content)}</p>
        <div class="chips">
          <span class="chip">настроение ${entry.mood}/5</span>
          <span class="chip">энергия ${entry.energy}/5</span>
          <span class="chip">${entry.medication_taken ? "лекарства приняты" : "лекарства пропущены"}</span>
          ${entry.triggers ? `<span class="chip">${escapeHtml(entry.triggers)}</span>` : ""}
        </div>
      </article>
    `
    )
    .join("");
}

function renderReport() {
  const report = state.report;
  $("#reportTitle").textContent = report.title;
  $("#reportContent").innerHTML = `
    <div class="report-row">
      <span>${escapeHtml(report.patient.name)}, ${report.patient.age} лет</span>
      <span>${new Date(report.generated_at).toLocaleDateString("ru-RU")}</span>
    </div>
    <h3>Профиль</h3>
    <p>${escapeHtml(report.patient.condition)}. Наблюдение: ${escapeHtml(report.patient.doctor_name || "не указано")}.</p>
    <h3>Метрики</h3>
    <ul>
      <li>Записей: ${report.summary.entries_count}</li>
      <li>Средняя боль: ${valueOrDash(report.summary.average_pain)}</li>
      <li>Среднее настроение: ${valueOrDash(report.summary.average_mood)}</li>
      <li>Регулярность лекарств: ${report.summary.medication_adherence ?? "-"}%</li>
    </ul>
    <h3>Сигналы</h3>
    <ul>${report.summary.flags.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
    <h3>Вопросы врачу</h3>
    <ul>${report.questions_for_doctor.map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
    <h3>Последние записи</h3>
    <ul>${report.recent_entries.map((entry) => `<li>${formatDate(entry.created_at)}: ${escapeHtml(entry.content)}</li>`).join("") || "<li>Нет записей</li>"}</ul>
    <p class="muted">${escapeHtml(report.disclaimer)}</p>
  `;
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("show");
  window.setTimeout(() => toast.classList.remove("show"), 2200);
}

function formatDate(value) {
  return new Date(`${value.replace(" ", "T")}Z`).toLocaleString("ru-RU", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function valueOrDash(value) {
  return value === null || value === undefined ? "-" : value;
}

function pluralizeEntries(count) {
  if (count % 10 === 1 && count % 100 !== 11) return `${count} запись`;
  if ([2, 3, 4].includes(count % 10) && ![12, 13, 14].includes(count % 100)) return `${count} записи`;
  return `${count} записей`;
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}
