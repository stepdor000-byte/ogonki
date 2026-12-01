const tg = window.Telegram && window.Telegram.WebApp;
if (tg) {
  try {
    tg.ready();
    tg.expand();
    tg.setHeaderColor && tg.setHeaderColor("#050507");
    tg.setBackgroundColor && tg.setBackgroundColor("#050507");
  } catch (error) {
    /* старые клиенты */
  }
}

const HABITS = {
  mat: { emoji: "🫧", title: "Без мата", short: "без мата" },
  pp: { emoji: "🥑", title: "Правильное питание", short: "правильное питание" },
};
const MILESTONES = [3, 7, 14, 30, 60, 100];

const params = new URLSearchParams(location.search);
let state = null;
let adminData = null;
let adminUserId = null;
let requestedView = params.get("view") || "board";
let view = ["board", "chats", "profile"].includes(requestedView) ? requestedView : "board";

const el = (id) => document.getElementById(id);

function visibleViews() {
  return state && state.is_admin ? ["board", "chats", "profile", "admin"] : ["board", "chats", "profile"];
}

function nextMilestone(n) {
  for (const mark of MILESTONES) if (n < mark) return mark;
  return n + 30;
}

function progress(n) {
  const target = nextMilestone(n);
  return Math.max(4, Math.min(100, Math.round((n / target) * 100)));
}

function escapeHtml(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
}

function initials(name) {
  const parts = String(name || "?").replace(/^[^0-9A-Za-zА-Яа-яЁё]+/, "").trim().split(/\s+/);
  const letters = ((parts[0] || "?")[0] + (parts[1] ? parts[1][0] : "")).toUpperCase();
  return /[0-9A-ZА-ЯЁ]/.test(letters[0] || "") ? letters : "Ж";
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

function hourOptionsHtml(selected) {
  const opts = [`<option value="off"${selected == null ? " selected" : ""}>Выкл</option>`];
  for (let h = 0; h < 24; h++) {
    const label = `${String(h).padStart(2, "0")}:00`;
    opts.push(`<option value="${h}"${Number(selected) === h && selected != null ? " selected" : ""}>${label}</option>`);
  }
  return opts.join("");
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
    if (!response.ok || response.status === 204) return;
    const blob = await response.blob();
    if (!blob.size) return;
    setPhoto(URL.createObjectURL(blob));
  } catch (error) {
    /* без фото */
  }
}

function setPhoto(url) {
  if (!url) return;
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
    /* не во всех клиентах */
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
  const span = 420;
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
  const views = visibleViews();
  if (!views.includes(next)) return;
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
  const index = views.indexOf(next);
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
  if (next === "admin") loadAdmin();
}

/* ---------- отрисовка основных экранов ---------- */

function activeChat(data) {
  if (!data || !data.chats || !data.chats.length) return null;
  return data.chats.find((chat) => chat.chat_id === data.active) || data.chats[0];
}

function habitCard(key, habit, index) {
  const meta = HABITS[key];
  const done = Boolean(habit.status);
  const blocked = Boolean(habit.blocked);
  const classes = ["habit", done ? "is-done" : "", blocked ? "is-blocked" : ""].join(" ");
  const label = blocked ? "🚫 мат в чате" : done ? "✓ выполнено" : "нажми, чтобы отметить";
  const streakHtml = habit.streak > 0 ? `<small>🔥</small>${habit.streak}` : "—";
  return `
    <button class="${classes}" data-habit="${key}" style="--i:${index}" ${blocked ? "disabled" : ""}>
      <span class="h-emoji">${meta.emoji}</span>
      <span class="h-title">${meta.title}</span>
      <span class="h-streak">${streakHtml}</span>
      <span class="h-meta">рекорд ${habit.best} · до ${nextMilestone(habit.streak)} дн.</span>
      <span class="h-state">${label}</span>
      <span class="h-bar"><i style="width:${progress(habit.streak)}%"></i></span>
    </button>`;
}

function habitBoardRow(member, habitKey, index, topStreak) {
  const habit = (member.habits && member.habits[habitKey]) || {};
  const streak = habit.streak || 0;
  const isLeader = index === 0 && streak > 0 && streak === topStreak;
  const badge = isLeader ? "👑" : `${index + 1}.`;
  let right = `<span class="score-dash">—</span>`;
  if (habit.blocked) right = `<span class="score-blocked">🚫 мат</span>`;
  else if (streak > 0) right = `<span class="score-fire">🔥 <b>${streak}</b></span>`;
  return `
    <li class="board-row ${member.me ? "is-me" : ""} ${isLeader ? "is-leader" : ""}" style="--i:${index}">
      <span class="medal">${badge}</span>
      <span class="who">${escapeHtml(member.name)}${member.me ? " <em>ты</em>" : ""}</span>
      <span class="score">${right}</span>
    </li>`;
}

function personCard(member) {
  return `
    <div class="person">
      <div class="pic ${member.me ? "me" : ""}">${initials(member.name)}</div>
      <div class="nm">${escapeHtml(member.name)}</div>
      <div class="n">${member.total > 0 ? `🔥 ${member.total}` : "—"}</div>
    </div>`;
}

function chatItem(chat, activeId) {
  const top = chat.members.slice().sort((a, b) => b.total - a.total)[0];
  const lead = top && top.total > 0 ? `${escapeHtml(top.name)} · 🔥 ${top.total}` : "старт";
  return `
    <button class="chat-item ${chat.chat_id === activeId ? "is-active" : ""}" data-chat="${chat.chat_id}">
      <span class="chat-icon">${chat.chat_id < 0 ? "👥" : "💬"}</span>
      <span>
        <span class="chat-title">${escapeHtml(chat.title)}</span>
        <span class="chat-meta">${chat.members.length} в игре · топ: ${lead}</span>
      </span>
      <span class="chat-go">›</span>
    </button>`;
}

function renderWeek(data) {
  const box = el("week-strip");
  if (!box) return;
  const activeHabits = (data.active_habits && data.active_habits.length) ? data.active_habits : Object.keys(HABITS);
  const week = data.week || [];
  box.innerHTML = week
    .map((item) => {
      const doneCount = activeHabits.filter((h) => item[h]).length;
      const allDone = doneCount === activeHabits.length && activeHabits.length > 0;
      const blocked = activeHabits.includes("mat") && item.blocked_mat;
      let dot = "·";
      if (blocked && doneCount === 0) dot = "🚫";
      else if (allDone) dot = "🔥";
      else if (doneCount > 0) dot = "✦";
      return `
        <div class="w-day ${item.today ? "is-today" : ""} ${doneCount > 0 ? "is-lit" : ""}">
          <span class="wd-lbl">${item.label}</span>
          <span class="wd-dot">${dot}</span>
          <span class="wd-num">${item.num}</span>
        </div>`;
    })
    .join("");
}

function renderProfile(data) {
  const profile = data.profile || { achievements: [], records: {} };
  const user = data.user || {};
  const activeHabits = (data.active_habits && data.active_habits.length)
    ? data.active_habits
    : Object.keys(HABITS);
  const curStreak = Math.max(
    0,
    ...activeHabits.map((key) => ((data.habits || {})[key] && data.habits[key].streak) || 0)
  );

  el("profile-name").textContent = user.name || "Игрок";
  el("profile-username").textContent = user.username ? `@${user.username}` : "без username";
  el("avatar-initials").textContent = initials(user.name);
  el("profile-date").textContent = data.date ? `сегодня ${shortDay(data.date)}` : "привет";
  el("profile-total").textContent = `🔥 ${curStreak} ${plural(curStreak, "день", "дня", "дней")}`;

  countUp(el("total"), curStreak);

  const chat = activeChat(data);
  el("hint").textContent = !chat
    ? "Напиши /join в чате с друзьями"
    : curStreak >= 1
      ? `до цели ${nextMilestone(curStreak)} дн. · ${chat.title}`
      : "Отметь, что выполнено сегодня";

  renderWeek(data);

  el("habits").innerHTML = activeHabits
    .map((key, index) =>
      habitCard(key, data.habits[key] || { streak: 0, best: 0, days: 0, status: 0, blocked: false }, index)
    )
    .join("");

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

  renderSettings(data, chat, activeHabits);
}

function renderSettings(data, chat, activeHabits) {
  const curMode = activeHabits.slice().sort().join(",");
  document.querySelectorAll("#mode-bar .mode-btn").forEach((node) => {
    const modeVal = node.dataset.mode.split(",").sort().join(",");
    node.classList.toggle("is-active", modeVal === curMode);
  });

  const dmInput = el("set-dm");
  if (dmInput) dmInput.checked = Boolean(data.user && data.user.dm);

  const chatBox = el("chat-settings-box");
  if (!chatBox) return;
  if (!chat) {
    chatBox.hidden = true;
    return;
  }
  chatBox.hidden = false;
  el("set-chat-label").textContent = chat.title;
  el("set-mat-watch").checked = Boolean(chat.mat_watch);
  el("set-ask-hour").innerHTML = hourOptionsHtml(chat.ask_hour);
  if (el("set-motiv-hour")) el("set-motiv-hour").innerHTML = hourOptionsHtml(chat.motiv_hour);
  const tzSel = el("set-timezone");
  if (tzSel) {
    const hasTz = Array.from(tzSel.options).some((o) => o.value === chat.timezone);
    if (!hasTz && chat.timezone) {
      const opt = document.createElement("option");
      opt.value = chat.timezone;
      opt.textContent = chat.timezone;
      tzSel.appendChild(opt);
    }
    tzSel.value = chat.timezone || "Europe/Moscow";
  }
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
  el("chats").innerHTML = count
    ? data.chats.map((item) => chatItem(item, chat ? chat.chat_id : null)).join("")
    : '<div class="card"><p class="sub">Пока пусто — добавь бота в чат друзей и напиши /join.</p></div>';
  el("people").innerHTML = chat ? chat.members.map(personCard).join("") : "";
}

function render(data) {
  state = data;
  const dock = el("dock");
  const adminBtn = el("dock-admin");
  if (adminBtn && dock) {
    adminBtn.hidden = !data.is_admin;
    dock.classList.toggle("has-admin", Boolean(data.is_admin));
  }
  renderProfile(data);
  renderBoard(data);
  renderChats(data);
  const activeHabits = (data.active_habits && data.active_habits.length)
    ? data.active_habits
    : Object.keys(HABITS);
  const topStreak = Math.max(
    0,
    ...activeHabits.map((key) => ((data.habits || {})[key] && data.habits[key].streak) || 0)
  );
  if (el("brand-done")) el("brand-done").textContent = topStreak;
  if (el("brand-total")) el("brand-total").textContent = "365";
  document.body.dataset.ready = "1";
  if (requestedView === "admin" && data.is_admin && view !== "admin") {
    requestedView = "";
    setView("admin", true);
  } else {
    setView(view, true);
  }
  hideSplash();
  maybeStartTour();
}

/* ---------- АДМИН-ПАНЕЛЬ В МИНИ-АППЕ ---------- */

async function loadAdmin() {
  if (!state || !state.is_admin) return;
  try {
    adminData = await api("/api/admin/overview");
    renderAdmin();
  } catch (error) {
    toast(error.message);
  }
}

async function adminAct(payload) {
  buzz("light");
  try {
    const res = await api("/api/admin/action", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    adminData = res.overview;
    renderAdmin();
    if (adminUserId !== null && !el("adm-sheet").hidden) {
      openAdminUserSheet(adminUserId);
    }
    const chat = activeChat(state);
    api(chat ? `/api/state?chat=${encodeURIComponent(chat.chat_id)}` : "/api/state")
      .then(render)
      .catch(() => {});
    buzz("medium");
    toast(res.message || "Готово ✅");
    return res;
  } catch (error) {
    toast(error.message);
    return null;
  }
}

function renderAdmin() {
  if (!adminData) return;
  const st = adminData.stats || {};
  el("adm-st-users").textContent = st.users || 0;
  el("adm-st-chats").textContent = st.chats || 0;
  el("adm-st-streaks").textContent = st.active_streaks || 0;
  el("adm-st-emojis").textContent = st.custom_emojis || 0;

  // Выбор цели для объявления
  const bcSel = el("adm-bc-target");
  if (bcSel) {
    const prev = bcSel.value;
    bcSel.innerHTML =
      `<option value="">Во все подключённые группы (${(adminData.chats || []).length})</option>` +
      (adminData.chats || [])
        .map((c) => `<option value="${c.chat_id}">${escapeHtml(c.title)} (${c.members_count} чел.)</option>`)
        .join("");
    if (prev) bcSel.value = prev;
  }

  renderAdminUsers();
  renderAdminGroups();
  renderAdminEmojis();
  renderAdminMotivChats();
}

function renderAdminMotivChats() {
  const box = el("adm-motiv-chats");
  if (!box || !adminData) return;
  const autoOn = Boolean(adminData.auto_motivation);
  if (el("adm-motiv-status")) {
    el("adm-motiv-status").textContent = autoOn ? "авто: вкл" : "авто: пауза";
  }
  if (el("adm-motiv-desc")) {
    el("adm-motiv-desc").textContent = autoOn
      ? "Авто-отправка включена: случайное время в окнах 11:30–14:00 и 17:30–19:20. Можно также кинуть вручную:"
      : "Плановые рандом-окна: 11:30–14:00 и 17:30–19:20. Сейчас авто-отправка на паузе — проверяй по одному чату ниже:";
  }
  const chats = adminData.chats || [];
  const rows = [
    `<div style="display:flex;gap:8px">
       <button type="button" class="btn-secondary" style="flex:1" data-adm-motiv-chat="me">👤 Тест в личку</button>
       <button type="button" class="btn-secondary" data-adm-motiv-chat="me" data-adm-motiv-leg="1">🏆 Легенд.</button>
     </div>`,
  ];
  chats.forEach((c) => {
    rows.push(
      `<div style="display:flex;gap:8px">
         <button type="button" class="btn-primary" style="flex:1" data-adm-motiv-chat="${c.chat_id}">✨ ${escapeHtml(c.title)} (${c.members_count})</button>
         <button type="button" class="btn-secondary" data-adm-motiv-chat="${c.chat_id}" data-adm-motiv-leg="1">🏆 Легенд.</button>
       </div>`
    );
  });
  if (chats.length > 1) {
    rows.push(
      `<button type="button" class="btn-danger-ghost full" data-adm-motiv-all="1">📢 Отправить во все чаты сразу (${chats.length})</button>`
    );
  }
  box.innerHTML = rows.join("");
}

function renderAdminUsers() {
  const list = el("adm-users-list");
  if (!list || !adminData) return;
  const q = (el("adm-user-search").value || "").trim().toLowerCase();
  const users = (adminData.users || []).filter((u) => {
    if (!q) return true;
    return (
      (u.name || "").toLowerCase().includes(q) ||
      (u.username || "").toLowerCase().includes(q) ||
      String(u.user_id).includes(q)
    );
  });
  if (!users.length) {
    list.innerHTML = `<div class="card"><p class="sub" style="text-align:center;margin:8px 0">Никого не найдено</p></div>`;
    return;
  }
  list.innerHTML = users
    .map((u) => {
      const pp = (u.habits && u.habits.pp) || { streak: 0 };
      const mat = (u.habits && u.habits.mat) || { streak: 0, blocked: false };
      const sub = `${u.username ? "@" + escapeHtml(u.username) : "без @"} · ID ${u.user_id} · ${u.chats.length} ${plural(u.chats.length, "группа", "группы", "групп")}`;
      const pills = [];
      if (u.active_habits.includes("pp")) {
        pills.push(`<span class="pill ${pp.streak > 0 ? "is-lit" : ""}">🥑 ${pp.streak}</span>`);
      }
      if (u.active_habits.includes("mat")) {
        pills.push(
          mat.blocked
            ? `<span class="pill is-danger">🚫 мат</span>`
            : `<span class="pill ${mat.streak > 0 ? "is-lit" : ""}">🫧 ${mat.streak}</span>`
        );
      }
      return `
        <button type="button" class="adm-user-card" data-adm-user="${u.user_id}">
          <span class="adm-ava">${initials(u.name)}</span>
          <span class="adm-u-main">
            <span class="adm-u-name">${escapeHtml(u.name)}</span>
            <span class="adm-u-sub">${sub}</span>
          </span>
          <span class="adm-u-pills">${pills.join("")}</span>
        </button>`;
    })
    .join("");
}

function renderAdminGroups() {
  const list = el("adm-groups-list");
  if (!list || !adminData) return;
  const chats = adminData.chats || [];
  if (!chats.length) {
    list.innerHTML = `<div class="card"><p class="sub" style="text-align:center;margin:8px 0">Бот пока не добавлен ни в одну группу</p></div>`;
    return;
  }
  list.innerHTML = chats
    .map((c) => {
      const membersHtml = c.members.length
        ? c.members.map((m) => `<span class="pill">${escapeHtml(m.name)}</span>`).join("")
        : `<span class="sub">Участников нет</span>`;
      return `
        <div class="adm-group-card" data-adm-group="${c.chat_id}">
          <div class="adm-group-head">
            <div>
              <div class="adm-group-title">${escapeHtml(c.title)}</div>
              <div class="adm-group-id">ID: ${c.chat_id} · ${c.has_pin ? "📌 закреп есть" : "без закрепа"}</div>
            </div>
            <span class="chip">${c.members_count} чел.</span>
          </div>
          <div class="adm-members-wrap">${membersHtml}</div>
          <div class="setting-row">
            <span class="setting-title">Авто-контроль мата</span>
            <label class="switch">
              <input type="checkbox" data-adm-chat-mat="${c.chat_id}" ${c.mat_watch ? "checked" : ""}>
              <span class="slider"></span>
            </label>
          </div>
          <div class="setting-grid" style="margin-top:8px">
            <label class="field">
              <span>Опрос в личке</span>
              <select data-adm-chat-ask="${c.chat_id}">${hourOptionsHtml(c.ask_hour)}</select>
            </label>
            <label class="field">
              <span>Мотивация в чат</span>
              <select data-adm-chat-motiv="${c.chat_id}">${hourOptionsHtml(c.motiv_hour)}</select>
            </label>
          </div>
          <div class="adm-btn-grid">
            ${
              c.has_pin
                ? `<button type="button" class="btn-primary" data-adm-refresh-chat="${c.chat_id}">Обновить закреп</button>
                   <button type="button" class="btn-secondary" data-adm-pin-chat="${c.chat_id}">Перезакрепить</button>`
                : `<button type="button" class="btn-primary full" style="grid-column:1/-1" data-adm-pin-chat="${c.chat_id}">📌 Создать и закрепить лидерборд</button>`
            }
          </div>
          <div style="display:flex;gap:8px;margin-top:8px">
            <button type="button" class="btn-secondary" style="flex:1" data-adm-motiv-chat="${c.chat_id}">✨ Кинуть мотивацию</button>
            <button type="button" class="btn-secondary" data-adm-motiv-chat="${c.chat_id}" data-adm-motiv-leg="1">🏆 Легенд.</button>
          </div>
        </div>`;
    })
    .join("");
}

function renderAdminEmojis() {
  const list = el("adm-emojis-list");
  if (!list || !adminData) return;
  list.innerHTML = (adminData.emojis || [])
    .map(
      (item) => `
      <div class="adm-emoji-row">
        <span class="em-ico">${item.fallback}</span>
        <div>
          <div class="setting-title">${escapeHtml(item.label)}</div>
          <input type="text" inputmode="numeric" placeholder="custom_emoji_id (пусто = обычный)" value="${escapeHtml(item.custom_id || "")}" data-adm-em-input="${item.slot}">
        </div>
        <button type="button" class="btn-primary sm" data-adm-em-save="${item.slot}">Ок</button>
      </div>`
    )
    .join("");
}

function openAdminUserSheet(uid) {
  if (!adminData) return;
  const user = (adminData.users || []).find((u) => u.user_id === Number(uid));
  if (!user) return;
  adminUserId = user.user_id;
  el("sheet-title").textContent = user.name;
  el("sheet-sub").textContent = `ID: ${user.user_id} · ${user.username ? "@" + user.username : "без username"}`;
  el("sheet-pp-days").value = (user.habits && user.habits.pp && user.habits.pp.streak) || 0;
  el("sheet-mat-days").value = (user.habits && user.habits.mat && user.habits.mat.streak) || 0;
  el("sheet-mat-block").checked = Boolean(user.habits && user.habits.mat && user.habits.mat.blocked);

  const curMode = (user.active_habits || ["mat", "pp"]).slice().sort().join(",");
  document.querySelectorAll("#sheet-mode-bar .mode-btn").forEach((btn) => {
    const val = btn.dataset.sheetMode.split(",").sort().join(",");
    btn.classList.toggle("is-active", val === curMode);
  });

  const chatsBox = el("sheet-chats-box");
  const chatsList = el("sheet-chats");
  if (user.chats && user.chats.length) {
    chatsBox.hidden = false;
    chatsList.innerHTML = user.chats
      .map(
        (c) => `
        <div class="sheet-chat-item">
          <span>${escapeHtml(c.title)}</span>
          <button type="button" class="mini-danger" data-sheet-kick="${c.chat_id}">Убрать</button>
        </div>`
      )
      .join("");
  } else {
    chatsBox.hidden = true;
  }

  el("adm-sheet").hidden = false;
}

function closeAdminSheet() {
  adminUserId = null;
  el("adm-sheet").hidden = true;
}

/* ---------- загрузочный экран ---------- */

const bootAt = Date.now();
function hideSplash() {
  const splash = el("splash");
  if (!splash || splash.classList.contains("is-hidden")) return;
  const wait = Math.max(0, 650 - (Date.now() - bootAt));
  setTimeout(() => {
    splash.classList.add("is-hidden");
    setTimeout(() => { splash.hidden = true; }, 380);
  }, wait);
}

/* ---------- обучение ---------- */

const TOUR_KEY = "jmd_tour_v2";
const TOUR_STEPS = [
  {
    view: "board",
    sel: '.dock [data-view="board"]',
    text: "Внизу — вкладки: общий лидерборд по ПП и матам, твои чаты и профиль с настройками.",
  },
  {
    view: "profile",
    sel: ".habit",
    text: "Это твои огоньки. Нажми на карточку — день засчитан. Нажми ещё раз, чтобы снять.",
  },
  {
    view: "profile",
    sel: "#settings-card",
    text: "Ниже в профиле — все настройки: выбор привычек, вечерний опрос, время и контроль мата.",
  },
];

let tourStep = 0;
let tourClosed = false;
let tourScheduled = false;
let tourStartView = null;

function maybeStartTour(force) {
  if (!force) {
    if (tourClosed || tourScheduled || view === "admin") return;
    let seen = null;
    try { seen = localStorage.getItem(TOUR_KEY); } catch (e) { return; }
    if (seen) return;
  }
  tourClosed = false;
  tourScheduled = true;
  setTimeout(() => {
    if (tourClosed) return;
    tourStartView = view;
    tourStep = 0;
    el("tour").hidden = false;
    showTourStep();
  }, force ? 120 : 850);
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
  if (step.view && view !== step.view) setView(step.view, true);
  requestAnimationFrame(() => {
    const target = document.querySelector(step.sel);
    if (target && target.scrollIntoView) target.scrollIntoView({ block: "center", behavior: "auto" });
    requestAnimationFrame(positionTourStep);
  });
}

function finishTour() {
  tourClosed = true;
  el("tour").hidden = true;
  if (tourStartView && view !== tourStartView) setView(tourStartView, true);
  try { localStorage.setItem(TOUR_KEY, "1"); } catch (e) { /* ignore */ }
}

el("tour-next").addEventListener("click", () => {
  tourStep += 1;
  if (tourStep >= TOUR_STEPS.length) return finishTour();
  showTourStep();
});
el("tour-skip").addEventListener("click", finishTour);
window.addEventListener("resize", () => { if (!el("tour").hidden) positionTourStep(); });

/* ---------- пользовательские действия ---------- */

async function load(chatId) {
  const path = chatId ? `/api/state?chat=${encodeURIComponent(chatId)}` : "/api/state";
  try {
    render(await api(path));
  } catch (error) {
    toast(error.message);
    if (el("hint")) el("hint").textContent = error.message;
    hideSplash();
  }
}

async function toggleHabit(habitKey) {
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
    toast(habit.status ? "Отметка снята" : `Засчитано 🔥 ${next.habits[habitKey].streak}`);
  } catch (error) {
    toast(error.message);
  }
}

async function saveUserSettings(patch, label) {
  const chat = activeChat(state);
  const body = Object.assign({}, patch);
  if (chat && body.chat_id === undefined) body.chat_id = chat.chat_id;
  buzz("light");
  try {
    const next = await api("/api/settings", {
      method: "POST",
      body: JSON.stringify(body),
    });
    render(next);
    toast(label || "Настройки сохранены ✅");
  } catch (error) {
    toast(error.message);
  }
}

/* ---------- обработчики событий ---------- */

document.addEventListener("click", (event) => {
  const dockBtn = event.target.closest("[data-view]");
  if (dockBtn) { setView(dockBtn.dataset.view); return; }

  const habitBtn = event.target.closest("[data-habit]");
  if (habitBtn) { toggleHabit(habitBtn.dataset.habit); return; }

  const modeBtn = event.target.closest("#mode-bar [data-mode]");
  if (modeBtn) {
    saveUserSettings({ habits: modeBtn.dataset.mode.split(",").filter(Boolean) }, "Привычки обновлены ✅");
    return;
  }

  const chatTab = event.target.closest("[data-chat]");
  if (chatTab) {
    buzz("light");
    load(chatTab.dataset.chat);
    if (view !== "board" && chatTab.classList.contains("tab")) setView("board");
    return;
  }

  // Админ: переключение подвкладок
  const admTab = event.target.closest("[data-admtab]");
  if (admTab) {
    const tab = admTab.dataset.admtab;
    document.querySelectorAll("[data-admtab]").forEach((b) => b.classList.toggle("is-active", b.dataset.admtab === tab));
    document.querySelectorAll("[data-admpane]").forEach((p) => p.classList.toggle("is-active", p.dataset.admpane === tab));
    buzz("light");
    return;
  }

  // Админ: открыть карточку игрока
  const admUser = event.target.closest("[data-adm-user]");
  if (admUser) { openAdminUserSheet(admUser.dataset.admUser); return; }

  // Админ: +/- шаги в модалке
  const stepBtn = event.target.closest("[data-step]");
  if (stepBtn) {
    const [habit, delta] = stepBtn.dataset.step.split(":");
    const input = el(`sheet-${habit}-days`);
    if (input) {
      input.value = Math.max(0, Math.min(3650, (parseInt(input.value, 10) || 0) + parseInt(delta, 10)));
      buzz("light");
    }
    return;
  }

  // Админ: сохранить стрик
  const saveStreak = event.target.closest("[data-sheet-save]");
  if (saveStreak && adminUserId !== null) {
    const habit = saveStreak.dataset.sheetSave;
    const days = parseInt(el(`sheet-${habit}-days`).value, 10);
    if (Number.isNaN(days) || days < 0) { toast("Укажи число от 0"); return; }
    adminAct({ action: "set_streak", user_id: adminUserId, habit, days });
    return;
  }

  // Админ: удалить один огонёк
  const clearOne = event.target.closest("[data-sheet-clear]");
  if (clearOne && adminUserId !== null) {
    adminAct({ action: "clear_streak", user_id: adminUserId, habit: clearOne.dataset.sheetClear });
    return;
  }

  // Админ: сменить режим привычек игрока
  const sheetMode = event.target.closest("[data-sheet-mode]");
  if (sheetMode && adminUserId !== null) {
    adminAct({ action: "set_mode", user_id: adminUserId, habits: sheetMode.dataset.sheetMode.split(",") });
    return;
  }

  // Админ: убрать игрока из группы
  const kickBtn = event.target.closest("[data-sheet-kick]");
  if (kickBtn && adminUserId !== null) {
    adminAct({ action: "kick", user_id: adminUserId, chat_id: Number(kickBtn.dataset.sheetKick) });
    return;
  }

  // Админ: обновить закреп конкретного чата
  const refChat = event.target.closest("[data-adm-refresh-chat]");
  if (refChat) {
    adminAct({ action: "refresh_pins", chat_id: Number(refChat.dataset.admRefreshChat) });
    return;
  }

  // Админ: создать/перезакрепить единый лидерборд
  const pinChat = event.target.closest("[data-adm-pin-chat]");
  if (pinChat) {
    adminAct({ action: "pin_board", chat_id: Number(pinChat.dataset.admPinChat) });
    return;
  }

  // Админ: отправить мотивацию в конкретный чат или себе в личку (обычную или легендарную Мак)
  const motivChat = event.target.closest("[data-adm-motiv-chat]");
  if (motivChat) {
    const target = motivChat.dataset.admMotivChat;
    const legendary = motivChat.dataset.admMotivLeg === "1";
    adminAct({
      action: "send_motivation",
      chat_id: target === "me" ? "me" : Number(target),
      legendary,
    });
    return;
  }

  // Админ: отправить мотивацию во все чаты с подтверждением
  const motivAll = event.target.closest("[data-adm-motiv-all]");
  if (motivAll) {
    if (confirm("Отправить мотивацию сразу во ВСЕ подключённые чаты?")) {
      adminAct({ action: "send_motivation" });
    }
    return;
  }

  // Админ: сохранить премиум-эмодзи
  const emSave = event.target.closest("[data-adm-em-save]");
  if (emSave) {
    const slot = emSave.dataset.admEmSave;
    const input = document.querySelector(`[data-adm-em-input="${slot}"]`);
    adminAct({ action: "set_emoji", slot, emoji_id: input ? input.value.trim() : "" });
    return;
  }
});

// Настройки пользователя (переключатели и селекты)
el("set-dm").addEventListener("change", (e) => {
  saveUserSettings({ dm: e.target.checked }, e.target.checked ? "Вечерний опрос включён" : "Вечерний опрос выключен");
});
el("set-mat-watch").addEventListener("change", (e) => {
  saveUserSettings({ mat_watch: e.target.checked }, e.target.checked ? "Авто-мат включён" : "Авто-мат выключен");
});
el("set-ask-hour").addEventListener("change", (e) => {
  saveUserSettings({ ask_hour: e.target.value }, "Время опроса обновлено");
});
if (el("set-motiv-hour")) {
  el("set-motiv-hour").addEventListener("change", (e) => {
    saveUserSettings({ motiv_hour: e.target.value }, "Время мотивации обновлено");
  });
}
el("set-timezone").addEventListener("change", (e) => {
  saveUserSettings({ timezone: e.target.value }, "Часовой пояс обновлён");
});
el("btn-replay-tour").addEventListener("click", () => {
  try { localStorage.removeItem(TOUR_KEY); } catch (e) { /* ignore */ }
  maybeStartTour(true);
});
el("btn-leave-chat").addEventListener("click", async () => {
  const chat = activeChat(state);
  if (!chat) return;
  if (!confirm(`Выйти из чата «${chat.title}»?`)) return;
  try {
    const next = await api("/api/leave", {
      method: "POST",
      body: JSON.stringify({ chat_id: chat.chat_id }),
    });
    render(next);
    toast("Ты вышла из чата");
  } catch (error) {
    toast(error.message);
  }
});

// Админские элементы управления
let bcPhotoData = "";
let bcPhotoName = "";

function clearBcPhoto() {
  bcPhotoData = "";
  bcPhotoName = "";
  if (el("adm-bc-photo")) el("adm-bc-photo").value = "";
  if (el("adm-bc-preview-wrap")) el("adm-bc-preview-wrap").hidden = true;
  if (el("adm-bc-photo-btn")) el("adm-bc-photo-btn").textContent = "📎 Прикрепить фото";
}

el("adm-user-search").addEventListener("input", renderAdminUsers);
el("adm-refresh-pins").addEventListener("click", () => adminAct({ action: "refresh_pins" }));
el("adm-ask-all").addEventListener("click", () => adminAct({ action: "ask_all" }));
if (el("adm-send-motiv")) {
  el("adm-send-motiv").addEventListener("click", () => adminAct({ action: "send_motivation" }));
}
if (el("adm-bc-photo-btn") && el("adm-bc-photo")) {
  el("adm-bc-photo-btn").addEventListener("click", () => el("adm-bc-photo").click());
  el("adm-bc-photo").addEventListener("change", (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    if (file.size > 9 * 1024 * 1024) {
      toast("Фото больше 9 МБ — выбери поменьше");
      clearBcPhoto();
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      bcPhotoData = String(reader.result || "");
      bcPhotoName = file.name || "photo.jpg";
      el("adm-bc-preview").src = bcPhotoData;
      el("adm-bc-preview-wrap").hidden = false;
      el("adm-bc-photo-btn").textContent = `📎 ${bcPhotoName}`;
    };
    reader.readAsDataURL(file);
  });
}
if (el("adm-bc-photo-clear")) {
  el("adm-bc-photo-clear").addEventListener("click", clearBcPhoto);
}
el("adm-bc-send").addEventListener("click", async () => {
  const text = (el("adm-bc-text").value || "").trim();
  if (!text && !bcPhotoData) { toast("Напиши текст или прикрепи фото"); return; }
  const chatId = el("adm-bc-target").value;
  const payload = { action: "broadcast", text, chat_id: chatId || null };
  if (bcPhotoData) {
    payload.photo_b64 = bcPhotoData;
    payload.photo_name = bcPhotoName;
  }
  const res = await adminAct(payload);
  if (res) {
    el("adm-bc-text").value = "";
    clearBcPhoto();
  }
});
el("adm-reset-emojis").addEventListener("click", () => {
  if (confirm("Сбросить все премиум-эмодзи на обычные?")) adminAct({ action: "reset_emojis" });
});
el("sheet-close").addEventListener("click", closeAdminSheet);
el("adm-sheet").addEventListener("click", (e) => { if (e.target === el("adm-sheet")) closeAdminSheet(); });
el("sheet-clear-all").addEventListener("click", () => {
  if (adminUserId !== null && confirm("Сбросить все огоньки этого игрока?")) {
    adminAct({ action: "clear_streak", user_id: adminUserId, habit: "all" });
  }
});
el("sheet-mat-block").addEventListener("change", (e) => {
  if (adminUserId !== null) adminAct({ action: "set_block", user_id: adminUserId, blocked: e.target.checked });
});

// Изменения внутри карточек групп в админке
document.addEventListener("change", (e) => {
  const matCb = e.target.closest("[data-adm-chat-mat]");
  if (matCb) {
    adminAct({ action: "update_chat", chat_id: Number(matCb.dataset.admChatMat), mat_watch: matCb.checked });
    return;
  }
  const askSel = e.target.closest("[data-adm-chat-ask]");
  if (askSel) {
    adminAct({ action: "update_chat", chat_id: Number(askSel.dataset.admChatAsk), ask_hour: askSel.value });
    return;
  }
  const motivSel = e.target.closest("[data-adm-chat-motiv]");
  if (motivSel) {
    adminAct({ action: "update_chat", chat_id: Number(motivSel.dataset.admChatMotiv), motiv_hour: motivSel.value });
    return;
  }
});

document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  const chat = activeChat(state);
  load(chat ? chat.chat_id : null);
  if (view === "admin") loadAdmin();
});

setView(view, true);
loadPhoto();
load(params.get("chat"));
