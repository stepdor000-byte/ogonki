const tg = window.Telegram && window.Telegram.WebApp;
if (tg) {
  try {
    tg.ready();
    tg.expand();
    tg.setHeaderColor && tg.setHeaderColor("#06060a");
    tg.setBackgroundColor && tg.setBackgroundColor("#06060a");
  } catch (error) {
    /* старые клиенты */
  }
}

const HABITS = {
  mat: { emoji: "🫧", title: "Без мата", short: "без мата" },
  pp: { emoji: "🥑", title: "Питание", short: "правильное питание" },
};
const MEDALS = { 1: "👑", 2: "2.", 3: "3." };
const MILESTONES = [3, 7, 14, 30, 60, 100];
const VIEWS = ["board", "chats", "profile"];

const params = new URLSearchParams(location.search);
let state = null;
let view = params.get("view") && VIEWS.includes(params.get("view")) ? params.get("view") : "board";
let photoUrl = "";

const el = (id) => document.getElementById(id);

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
  for (const mark of MILESTONES) if (n < mark) return mark;
  return n + 30;
}

function progress(n) {
  const target = nextMilestone(n);
  return Math.max(3, Math.min(100, Math.round((n / target) * 100)));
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

function plural(n, one, few, many) {
  const tail10 = n % 10;
  const tail100 = n % 100;
  if (tail10 === 1 && tail100 !== 11) return one;
  if (tail10 >= 2 && tail10 <= 4 && (tail100 < 10 || tail100 >= 20)) return few;
  return many;
}

function shortDay(day) {
  return day ? `${day.slice(8, 10)}.${day.slice(5, 7)}` : "";
}

function authUrl(path) {
  const url = new URL(path, location.origin);
  if ((!tg || !tg.initData) && params.get("user")) url.searchParams.set("user", params.get("user"));
  return url;
}

async function api(path, options) {
  const headers = { "Content-Type": "application/json" };
  if (tg && tg.initData) headers["X-Init-Data"] = tg.initData;
  const response = await fetch(authUrl(path), Object.assign({ headers }, options || {}));
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.message || "Не получилось — попробуй ещё раз");
  return payload;
}

async function loadPhoto() {
  if (tg && tg.initData && tg.initDataUnsafe && tg.initDataUnsafe.user && tg.initDataUnsafe.user.photo_url) {
    setPhoto(tg.initDataUnsafe.user.photo_url);
    return;
  }
  try {
    const headers = {};
    if (tg && tg.initData) headers["X-Init-Data"] = tg.initData;
    const response = await fetch(authUrl("/api/photo"), { headers });
    if (!response.ok) return;
    const blob = await response.blob();
    if (!blob.size) return;
    setPhoto(URL.createObjectURL(blob));
  } catch (error) {
    /* без фото тоже красиво */
  }
}

function setPhoto(url) {
  if (!url) return;
  photoUrl = url;
  const img = el("avatar-photo");
  img.src = url;
  img.onload = () => el("avatar").classList.add("has-photo");
}

let toastTimer = null;
function toast(message) {
  const node = el("toast");
  node.textContent = message;
  node.classList.add("is-on");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove("is-on"), 2400);
}

function buzz(kind) {
  try {
    tg && tg.HapticFeedback && tg.HapticFeedback.impactOccurred(kind || "light");
  } catch (error) {
    /* не во всех клиентах есть вибрация */
  }
}

function countUp(node, value) {
  const from = Number(node.dataset.value || 0);
  if (from === value) {
    node.textContent = value;
    return;
  }
  node.dataset.value = String(value);
  const start = performance.now();
  const span = 520;
  function step(now) {
    const t = Math.min(1, (now - start) / span);
    const eased = 1 - Math.pow(1 - t, 3);
    node.textContent = Math.round(from + (value - from) * eased);
    if (t < 1) requestAnimationFrame(step);
  }
  requestAnimationFrame(step);
}

/* ---------- навигация ---------- */

function setView(next, silent) {
  if (!VIEWS.includes(next)) return;
  view = next;
  document.querySelectorAll(".screen").forEach((node) => {
    node.classList.toggle("is-active", node.dataset.screen === next);
  });
  document.querySelectorAll(".dock-btn").forEach((node) => {
    const active = node.dataset.view === next;
    node.classList.toggle("is-active", active);
    if (active) node.setAttribute("aria-current", "page");
    else node.removeAttribute("aria-current");
  });
  const index = VIEWS.indexOf(next);
  el("dock-pill").style.transform = `translateX(${index * 100}%)`;
  if (!silent) buzz("light");
  try {
    const nextUrl = new URL(location.href);
    nextUrl.searchParams.set("view", next);
    history.replaceState(null, "", nextUrl);
  } catch (error) {
    /* file:// */
  }
  const screens = el("screens");
  if (screens) screens.scrollTo({ top: 0, behavior: silent ? "auto" : "smooth" });
  window.scrollTo({ top: 0, behavior: silent ? "auto" : "smooth" });
}

/* ---------- отрисовка ---------- */

function habitCard(key, habit, index) {
  const meta = HABITS[key];
  const done = Boolean(habit.status);
  const blocked = Boolean(habit.blocked);
  const classes = ["habit", done ? "is-done" : "", blocked ? "is-blocked" : ""].join(" ");
  const label = blocked ? "🚫 мат в чате" : done ? "✅ закрыто" : "";
  return `
    <button class="${classes}" data-habit="${key}" style="--i:${index}" ${blocked ? "disabled" : ""}>
      <span class="h-emoji">${meta.emoji}</span>
      <span class="h-title">${meta.short}</span>
      <span class="h-streak">${habit.streak}<small>${flame(habit.streak)}</small></span>
      <span class="h-meta">рекорд ${habit.best} · дней ${habit.days}</span>
      ${label ? `<span class="h-state">${label}</span>` : ""}
    </button>`;
}

function habitBoardRow(member, habitKey, index, topStreak) {
  const habit = (member.habits && member.habits[habitKey]) || {};
  const streak = habit.streak || 0;
  const isLeader = index === 0 && streak > 0 && streak === topStreak;
  const badge = isLeader ? "👑" : `${index + 1}.`;
  let right = `<span class="score-dash">—</span>`;
  if (habit.blocked) {
    right = `<span class="score-blocked">🚫 мат</span>`;
  } else if (streak > 0) {
    right = `<span class="score-fire">🔥 <b>${streak}</b></span>`;
  }
  return `
    <li class="board-row ${member.me ? "is-me" : ""} ${isLeader ? "is-leader" : ""}" style="--i:${index}">
      <span class="medal">${badge}</span>
      <span class="who">${escapeHtml(member.name)}${member.me ? " <em>ты</em>" : ""}</span>
      <span class="score">${right}</span>
    </li>`;
}

function personCard(member, index) {
  return `
    <div class="person" style="animation-delay:${index * 50}ms">
      <div class="pic ${member.me ? "me" : ""}">${initials(member.name)}</div>
      <div class="nm">${escapeHtml(member.name)}</div>
      <div class="n">${member.total}${flame(member.total)}</div>
    </div>`;
}

function chatItem(chat, activeId, index) {
  const top = chat.members.slice().sort((a, b) => b.total - a.total)[0];
  const lead = top ? `${escapeHtml(top.name)} · ${top.total}${flame(top.total)}` : "никого";
  return `
    <button class="chat-item ${chat.chat_id === activeId ? "is-active" : ""}" data-chat="${chat.chat_id}" style="--i:${index}">
      <span class="chat-icon">${chat.chat_id < 0 ? "👥" : "💬"}</span>
      <span>
        <span class="chat-title">${escapeHtml(chat.title)}</span>
        <span class="chat-meta">${chat.members.length} в игре · топ: ${lead}</span>
      </span>
      <span class="chat-go">›</span>
    </button>`;
}

function activeChat(data) {
  if (!data || !data.chats || !data.chats.length) return null;
  return data.chats.find((chat) => chat.chat_id === data.active) || data.chats[0];
}

function renderProfile(data) {
  const profile = data.profile || { achievements: [], records: {} };
  const user = data.user || {};
  el("profile-name").textContent = user.name || "Игрок";
  el("profile-username").textContent = user.username ? `@${user.username}` : "без юзернейма";
  el("avatar-initials").textContent = initials(user.name);
  el("profile-date").textContent = data.date ? `сегодня ${shortDay(data.date)}` : "привет";
  el("profile-total").textContent = `${data.total || 0} ${plural(data.total || 0, "огонь", "огня", "огней")}`.trim();

  countUp(el("total"), data.total || 0);
  el("ring").style.setProperty("--p", progress(data.total || 0));

  const chat = activeChat(data);
  el("hint").textContent = !chat
    ? "Тебя пока нет в игре — напиши /join в чате с друзьями"
    : data.total >= 1
      ? `до цели ${nextMilestone(data.total)} подряд · ${chat.title}`
      : "Отметь, что выполнено сегодня";

  const activeHabits = (data.active_habits && data.active_habits.length)
    ? data.active_habits
    : Object.keys(HABITS);
  el("habits").innerHTML = activeHabits
    .map((key, index) =>
      habitCard(key, data.habits[key] || { streak: 0, best: 0, days: 0, status: 0, blocked: false }, index)
    )
    .join("");

  const curMode = activeHabits.slice().sort().join(",");
  document.querySelectorAll(".mode-btn").forEach((node) => {
    const modeVal = node.dataset.mode.split(",").sort().join(",");
    node.classList.toggle("is-active", modeVal === curMode);
  });

  countUp(el("stat-best"), profile.best || 0);
  countUp(el("stat-days"), profile.days || 0);
  el("stat-place").textContent = profile.place ? `${profile.place}/${profile.members}` : "—";

  el("achievements").innerHTML = (profile.achievements || [])
    .map(
      (item) => `
      <div class="ach-item ${item.done ? "is-done" : ""}">
        <span>${item.emoji}</span>
        <small>${escapeHtml(item.title)}</small>
      </div>`
    )
    .join("");
}

function renderHabitList(listId, chat, habitKey, inGame) {
  const node = el(listId);
  if (!node) return;
  if (!chat || !chat.members.length) {
    node.innerHTML = `<li class="empty">${inGame ? "В этом чате ещё никто не вступил — /join" : "Напиши /join в чате с друзьями"}</li>`;
    return;
  }
  const participants = chat.members
    .filter((m) => !m.active_habits || m.active_habits.includes(habitKey))
    .slice()
    .sort((a, b) => {
      const sa = (a.habits && a.habits[habitKey] && a.habits[habitKey].streak) || 0;
      const sb = (b.habits && b.habits[habitKey] && b.habits[habitKey].streak) || 0;
      return sb - sa || a.name.localeCompare(b.name, "ru");
    });
  if (!participants.length) {
    node.innerHTML = `<li class="empty">Никто пока не выбрал этот раздел</li>`;
    return;
  }
  const topStreak = (participants[0].habits && participants[0].habits[habitKey] && participants[0].habits[habitKey].streak) || 0;
  node.innerHTML = participants.map((m, i) => habitBoardRow(m, habitKey, i, topStreak)).join("");
}

function renderBoard(data) {
  const chat = activeChat(data);
  el("board-date").textContent = chat ? `${chat.title} · общий лидерборд` : "общий лидерборд";
  el("tabs").innerHTML = (data.chats || [])
    .map(
      (item) =>
        `<button class="tab ${chat && item.chat_id === chat.chat_id ? "is-active" : ""}" data-chat="${item.chat_id}">${escapeHtml(item.title)}</button>`
    )
    .join("");
  el("chat-name").textContent = chat ? chat.title : "—";
  if (el("chat-name-mat")) el("chat-name-mat").textContent = chat ? chat.title : "—";
  renderHabitList("board-pp", chat, "pp", data.in_game);
  renderHabitList("board-mat", chat, "mat", data.in_game);
}

function renderChats(data) {
  const chat = activeChat(data);
  const count = (data.chats || []).length;
  el("chats-sub").textContent = `${count} ${plural(count, "чат", "чата", "чатов")} · ${data.date ? shortDay(data.date) : ""}`;
  el("chats").innerHTML = (data.chats || []).length
    ? data.chats.map((item, index) => chatItem(item, chat ? chat.chat_id : null, index)).join("")
    : '<div class="card"><p class="sub">Пока пусто — добавь бота в чат друзей и напиши /join.</p></div>';
  el("people").innerHTML = chat ? chat.members.map(personCard).join("") : "";
}

function render(data) {
  state = data;
  renderProfile(data);
  renderBoard(data);
  renderChats(data);
  const activeHabits = (data.active_habits && data.active_habits.length)
    ? data.active_habits
    : Object.keys(HABITS);
  const done = activeHabits.filter((key) => (data.habits || {})[key] && data.habits[key].status).length;
  if (el("brand-done")) el("brand-done").textContent = done;
  if (el("brand-total")) el("brand-total").textContent = activeHabits.length;
  document.body.dataset.ready = "1";
  hideSplash();
  maybeStartTour();
}

/* ---------- загрузочный экран ---------- */

const bootAt = Date.now();

function hideSplash() {
  const splash = el("splash");
  if (!splash || splash.classList.contains("is-hidden")) return;
  const wait = Math.max(0, 750 - (Date.now() - bootAt));
  setTimeout(() => {
    splash.classList.add("is-hidden");
    setTimeout(() => { splash.hidden = true; }, 420);
  }, wait);
}

/* ---------- обучение ---------- */

const TOUR_KEY = "jmd_tour_v1";

const TOUR_STEPS = [
  {
    view: "board",
    sel: '.dock [data-view="board"]',
    text: "Внизу — три вкладки: лидерборд чата, твои чаты и профиль. Переключайся в один тап.",
  },
  {
    view: "profile",
    sel: ".habit",
    text: "Это твои привычки. Нажми на карточку — день засчитан, огонёк растёт. Нажми ещё раз, чтобы снять.",
  },
  {
    view: "profile",
    sel: '.dock [data-view="profile"]',
    text: "В профиле — текущий стрик, рекорд и достижения. Открывай, когда хочется посмотреть, как растёшь.",
  },
];

let tourStep = 0;
let tourClosed = false;
let tourScheduled = false;
let tourStartView = null;

function maybeStartTour() {
  if (tourClosed || tourScheduled) return;
  let seen = null;
  try {
    seen = localStorage.getItem(TOUR_KEY);
  } catch (error) {
    return;
  }
  if (seen) return;
  tourScheduled = true;
  setTimeout(() => {
    if (tourClosed) return;
    tourStartView = view;
    tourStep = 0;
    el("tour").hidden = false;
    showTourStep();
  }, 900);
}

function positionTourStep() {
  const step = TOUR_STEPS[tourStep];
  const target = step && document.querySelector(step.sel);
  if (!step || !target) return finishTour();
  const rect = target.getBoundingClientRect();
  if (!rect.width || !rect.height) return finishTour();
  const pad = 6;
  const hole = el("tour-hole");
  hole.style.top = `${Math.max(4, rect.top - pad)}px`;
  hole.style.left = `${Math.max(4, rect.left - pad)}px`;
  hole.style.width = `${Math.min(window.innerWidth - 8, rect.width + pad * 2)}px`;
  hole.style.height = `${Math.min(window.innerHeight - 8, rect.height + pad * 2)}px`;

  el("tour-count").textContent = `${tourStep + 1} / ${TOUR_STEPS.length}`;
  el("tour-text").textContent = step.text;
  el("tour-next").textContent = tourStep === TOUR_STEPS.length - 1 ? "Понятно" : "Далее";

  const card = el("tour-card");
  const cardH = card.offsetHeight || 156;
  const below = rect.top + rect.height / 2 < window.innerHeight / 2;
  const rawTop = below ? rect.bottom + 18 : rect.top - cardH - 18;
  const clamped = Math.max(12, Math.min(window.innerHeight - cardH - 12, rawTop));
  card.style.top = `${clamped}px`;
}

function showTourStep() {
  const step = TOUR_STEPS[tourStep];
  if (!step) return finishTour();
  if (step.view && view !== step.view) {
    setView(step.view, true);
  }
  requestAnimationFrame(() => {
    const target = document.querySelector(step.sel);
    if (target && target.scrollIntoView) {
      target.scrollIntoView({ block: "center", behavior: "auto" });
    }
    requestAnimationFrame(positionTourStep);
  });
}

function finishTour() {
  tourClosed = true;
  el("tour").hidden = true;
  if (tourStartView && view !== tourStartView) {
    setView(tourStartView, true);
  }
  try {
    localStorage.setItem(TOUR_KEY, "1");
  } catch (error) {
    /* приватный режим — просто не запоминаем */
  }
}

window.addEventListener("resize", () => {
  if (!el("tour").hidden) positionTourStep();
});

el("tour-next").addEventListener("click", () => {
  tourStep += 1;
  if (tourStep >= TOUR_STEPS.length) return finishTour();
  showTourStep();
});

el("tour-skip").addEventListener("click", finishTour);

/* ---------- действия ---------- */

async function load(chatId) {
  const path = chatId ? `/api/state?chat=${encodeURIComponent(chatId)}` : "/api/state";
  try {
    render(await api(path));
  } catch (error) {
    toast(error.message);
    el("hint").textContent = error.message;
    hideSplash();
  }
}

async function toggle(habitKey) {
  if (!state || !state.habits || !state.habits[habitKey]) return;
  const habit = state.habits[habitKey];
  const chat = activeChat(state);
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
    buzz(habit.status ? "light" : "medium");
    toast(habit.status ? "Снято ⬜" : `Засчитано ✅ ${flame(state.habits[habitKey].streak)}`);
  } catch (error) {
    toast(error.message);
  }
}

async function switchMode(csv) {
  const habits = csv.split(",").filter(Boolean);
  const chat = activeChat(state);
  buzz("light");
  try {
    const next = await api("/api/mode", {
      method: "POST",
      body: JSON.stringify({ habits, chat_id: chat ? chat.chat_id : null }),
    });
    render(next);
    toast("Режим привычек обновлён ✅");
  } catch (error) {
    toast(error.message);
  }
}

document.addEventListener("click", (event) => {
  const dockBtn = event.target.closest("[data-view]");
  if (dockBtn) {
    setView(dockBtn.dataset.view);
    return;
  }
  const habitButton = event.target.closest("[data-habit]");
  if (habitButton) {
    toggle(habitButton.dataset.habit);
    return;
  }
  const modeBtn = event.target.closest("[data-mode]");
  if (modeBtn) {
    switchMode(modeBtn.dataset.mode);
    return;
  }
  const chatTab = event.target.closest("[data-chat]");
  if (chatTab) {
    buzz("light");
    load(chatTab.dataset.chat);
    if (view !== "board" && chatTab.classList.contains("tab")) setView("board");
    return;
  }
});

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  const chat = activeChat(state);
  load(chat ? chat.chat_id : null);
});

setView(view, true);
loadPhoto();
load(params.get("chat"));
