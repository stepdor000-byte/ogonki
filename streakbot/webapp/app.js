const tg = window.Telegram && window.Telegram.WebApp;
if (tg) {
  try {
    tg.ready();
    tg.expand();
    tg.setHeaderColor && tg.setHeaderColor("#07070b");
    tg.setBackgroundColor && tg.setBackgroundColor("#07070b");
  } catch (error) {
    /* старые клиенты Telegram не знают эти методы */
  }
}

const HABITS = {
  mat: { emoji: "🤬", title: "Маты" },
  pp: { emoji: "🥗", title: "ПП" },
};
const MILESTONES = [3, 7, 14, 30, 60, 100];
const MEDALS = ["🥇", "🥈", "🥉"];

let state = null;

const el = (id) => document.getElementById(id);
const params = new URLSearchParams(location.search);

function flame(n) {
  if (n >= 100) return "👑";
  if (n >= 60) return "💎";
  if (n >= 30) return "⚡";
  if (n >= 14) return "🔥🔥🔥";
  if (n >= 7) return "🔥🔥";
  if (n >= 3) return "🔥";
  return "·";
}

function nextMilestone(n) {
  return MILESTONES.find((mark) => n < mark) || n + 30;
}

function progress(n) {
  const next = nextMilestone(n);
  const passed = [0, ...MILESTONES].filter((mark) => mark <= n).pop() || 0;
  const span = Math.max(1, next - passed);
  return Math.max(0, Math.min(100, Math.round(((n - passed) / span) * 100)));
}

function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

function initials(name) {
  const parts = String(name || "?").replace(/^[^0-9A-Za-zА-Яа-яЁё]+/, "").trim().split(/\s+/);
  const letters = ((parts[0] || "?")[0] + (parts[1] ? parts[1][0] : "")).toUpperCase();
  return /[0-9A-ZА-ЯЁ]/.test(letters[0] || "") ? letters : "🔥";
}

function shortDay(day) {
  return day ? `${day.slice(8, 10)}.${day.slice(5, 7)}` : "";
}

async function api(path, options) {
  const headers = { "Content-Type": "application/json" };
  if (tg && tg.initData) headers["X-Init-Data"] = tg.initData;
  const url = new URL(path, location.origin);
  if ((!tg || !tg.initData) && params.get("user")) url.searchParams.set("user", params.get("user"));
  const response = await fetch(url, Object.assign({ headers }, options || {}));
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.message || "Не получилось — попробуй ещё раз");
  return payload;
}

let toastTimer = null;
function toast(message) {
  const node = el("toast");
  node.textContent = message;
  node.classList.add("is-on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove("is-on"), 2200);
}

function buzz(kind) {
  try {
    tg && tg.HapticFeedback && tg.HapticFeedback.impactOccurred(kind || "light");
  } catch (error) {
    /* не во всех клиентах есть вибрация */
  }
}

/* ---------- отрисовка ---------- */

function habitCard(key, habit) {
  const meta = HABITS[key];
  const done = Boolean(habit.status);
  const blocked = Boolean(habit.blocked);
  const classes = ["habit", done ? "is-done" : "", blocked ? "is-blocked" : ""].join(" ");
  const label = blocked ? "🚫 мат в чате" : done ? "✅ закрыто" : "отметить";
  return `
    <button class="${classes}" data-habit="${key}" ${blocked ? "disabled" : ""}>
      <span class="h-emoji">${meta.emoji}</span>
      <span class="h-title">${meta.title}</span>
      <span class="h-streak">${habit.streak}<small>${flame(habit.streak)}</small></span>
      <span class="h-meta">рекорд ${habit.best} · дней ${habit.days}</span>
      <span class="h-state">${label}</span>
    </button>`;
}

function boardRow(member, index) {
  const medal = MEDALS[index] || `${index + 1}.`;
  const split = Object.keys(HABITS)
    .map((key) => {
      const habit = (member.habits && member.habits[key]) || {};
      const cls = habit.blocked ? "is-blocked" : habit.status ? "is-done" : "is-off";
      const mark = habit.blocked ? " 🚫" : habit.status ? " ✅" : "";
      return `<b class="h-pill ${key} ${cls}">${HABITS[key].emoji} ${habit.streak || 0}${mark}</b>`;
    })
    .join("");
  return `
    <li class="${member.me ? "is-me" : ""}">
      <span class="medal">${medal}</span>
      <span class="who">${escapeHtml(member.name)}${member.me ? " <em>ты</em>" : ""}</span>
      <span class="score">${member.total}<small>${flame(member.total)}</small></span>
      <span class="split">${split}</span>
    </li>`;
}

function personCard(member) {
  return `
    <div class="person">
      <div class="pic ${member.me ? "me" : ""}">${initials(member.name)}</div>
      <div class="nm">${escapeHtml(member.name)}</div>
      <div class="n">${member.total}${flame(member.total)}</div>
    </div>`;
}

function activeChat() {
  if (!state || !state.chats || !state.chats.length) return null;
  return state.chats.find((chat) => chat.chat_id === state.active) || state.chats[0];
}

function render(data) {
  state = data;
  const chat = activeChat();

  el("today").textContent = data.date ? `сегодня ${shortDay(data.date)}` : "привет";
  el("avatar").textContent = initials(data.user && data.user.name);

  if (!data.in_game) {
    el("habits").innerHTML = "";
    el("tabs").innerHTML = "";
    el("board").innerHTML = "";
    el("people").innerHTML = "";
    el("chat-name").textContent = "—";
    el("chat-count").textContent = "0";
    el("hint").innerHTML =
      "Тебя пока нет в игре — напиши <b>/join</b> в чате с друзьями и открой приложение снова.";
    return;
  }

  el("total").textContent = data.total;
  el("total-flame").textContent = flame(data.total);
  el("hint").textContent =
    data.total >= 1
      ? `до цели ${nextMilestone(data.total)} подряд · оставайся в игре`
      : "Отметь, что закрыл сегодня";
  const ring = el("ring");
  ring.style.setProperty("--p", progress(data.total));
  el("ring-text").textContent = `${progress(data.total)}%`;

  el("habits").innerHTML = Object.keys(HABITS)
    .map((key) => habitCard(key, data.habits[key] || { streak: 0, best: 0, days: 0, status: 0, blocked: false }))
    .join("");

  el("chat-count").textContent = `${data.chats.length}`;
  el("tabs").innerHTML = data.chats
    .map(
      (item) =>
        `<button class="tab ${chat && item.chat_id === chat.chat_id ? "is-active" : ""}" data-chat="${item.chat_id}">${escapeHtml(item.title)}</button>`
    )
    .join("");

  if (!chat) {
    el("board").innerHTML = '<li class="empty">Пока пусто</li>';
    el("people").innerHTML = "";
    return;
  }

  el("chat-name").textContent = chat.title;
  el("board").innerHTML = chat.members.length
    ? chat.members.map(boardRow).join("")
    : '<li class="empty">В этом чате ещё никто не вступил — /join</li>';
  el("people").innerHTML = chat.members.map(personCard).join("");
}

/* ---------- действия ---------- */

async function load(chatId) {
  const path = chatId ? `/api/state?chat=${encodeURIComponent(chatId)}` : "/api/state";
  try {
    render(await api(path));
    document.body.dataset.ready = "1";
  } catch (error) {
    el("hint").textContent = error.message;
    toast(error.message);
  }
}

async function toggle(habitKey) {
  if (!state || !state.habits || !state.habits[habitKey]) return;
  const habit = state.habits[habitKey];
  const chat = activeChat();
  buzz("light");
  try {
    const next = await api("/api/mark", {
      method: "POST",
      body: JSON.stringify({
        habit: habitKey,
        status: habit.status ? 0 : 1,
        chat_id: chat ? chat.chat_id : null,
        day: state.date,
      }),
    });
    render(next);
    buzz("medium");
    toast(habit.status ? "Снято ⬜" : `Засчитано ✅ ${flame(state.habits[habitKey].streak)}`);
  } catch (error) {
    toast(error.message);
  }
}

document.addEventListener("click", (event) => {
  const habitButton = event.target.closest("[data-habit]");
  if (habitButton) {
    toggle(habitButton.dataset.habit);
    return;
  }
  const tab = event.target.closest("[data-chat]");
  if (tab) {
    buzz("light");
    load(tab.dataset.chat);
  }
});

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") load(activeChat() ? activeChat().chat_id : null);
});

load(params.get("chat"));
