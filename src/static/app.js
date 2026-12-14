"use strict";
const byId = (id) => document.getElementById(id);
const statusLine = byId("status");
const account = byId("account");
const editor = byId("editor");
const state = {
  user: null,
  groups: [],
  meetings: [],
  tab: "all",
  register: false,
  mode: "create",
  editing: null,
};
let revision = 0;
async function api(path, method = "GET", payload = {}) {
  const options = { method };
  if (method !== "GET") {
    options.headers = { "Content-Type": "application/json" };
    options.body = JSON.stringify(payload);
  }
  let response;
  try {
    response = await fetch("/api/" + path, options);
  } catch {
    throw new Error("Връзката прекъсна. Опитайте отново.");
  }
  const value = await response.json().catch(() => ({}));
  if (!response.ok)
    throw new Error(value.error || "Услугата е временно недостъпна.");
  return value;
}
function el(tag, text, className) {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  return element;
}
function action(text, callback, quiet = false) {
  const button = el("button", text, quiet ? "quiet" : "");
  button.onclick = callback;
  return button;
}
function notice(text) {
  statusLine.textContent = text;
}
function showTab(tab) {
  state.tab = tab;
  byId("pageTitle").textContent = {
    all: "Открий група",
    mine: "Моите групи",
    sessions: "Предстоящи сесии",
  }[tab];
  document.querySelectorAll("[data-tab]").forEach((button) => {
    if (button.dataset.tab === tab) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  });
  byId("discovery").hidden = tab !== "all";
  draw();
}
function draw() {
  const list = byId("items");
  list.replaceChildren();
  if (state.tab === "sessions") {
    for (const meeting of state.meetings) {
      const card = el("article", "");
      const date = new Date(meeting.starts_at * 1000).toLocaleString("bg-BG", {
        dateStyle: "long",
        timeStyle: "short",
      });
      card.append(
        el("p", meeting.group_title, "label"),
        el("h2", meeting.topic),
        el("p", date),
      );
      list.append(card);
    }
    if (!list.children.length)
      list.append(el("p", "Все още няма предстоящи сесии във вашите групи."));
    return;
  }
  const filter = byId("courseFilter").value;
  const groups = state.groups.filter((g) =>
    state.tab === "mine" ? g.joined : !filter || g.course_id === filter,
  );
  for (const g of groups) {
    const card = el("article", "");
    card.append(
      el("p", g.course, "label"),
      el("h2", g.title),
      el("p", g.description),
      el(
        "p",
        (g.is_open ? "Отворена" : "Затворена") + " · Участници: " + g.members,
        "meta",
      ),
    );
    const controls = el("div", "", "actions");
    if (g.owner_id === state.user.id) {
      controls.append(
        action("Насрочи сесия", () => openEditor("meeting", g)),
        action("Редактирай", () => openEditor("edit", g), true),
      );
    } else if (!g.joined && g.is_open) {
      controls.append(
        action("Присъедини се", (event) =>
          joinGroup(g.id, event.currentTarget),
        ),
      );
    } else controls.append(el("span", "Членуваш в групата", "meta"));
    card.append(controls);
    list.append(card);
  }
  if (!groups.length)
    list.append(
      el(
        "p",
        state.tab === "mine"
          ? "Все още не членуваш в групи. Избери група от „Всички групи“."
          : "Няма групи за този избор. Можеш да създадеш първата.",
      ),
    );
}
async function refresh() {
  const pending = ++revision;
  const [groups, meetings] = await Promise.all([
    api("groups"),
    api("sessions"),
  ]);
  if (pending !== revision) return;
  state.groups = groups;
  state.meetings = meetings;
  byId("suggestion").replaceChildren();
  showTab(state.tab);
}
async function joinGroup(id, button) {
  button.disabled = true;
  notice("Записване в групата…");
  try {
    await api("groups/" + id + "/join", "POST");
    await refresh();
    notice("Вече членуваш в групата.");
    byId("pageTitle").focus();
  } catch (e) {
    notice(e.message);
    button.disabled = false;
  }
}
function openEditor(mode, group = null) {
  state.mode = mode;
  state.editing = group;
  editor.reset();
  byId("dialogError").textContent = "";
  const meeting = mode === "meeting";
  byId("dialogTitle").textContent = {
    create: "Нова учебна група",
    edit: "Редакция на групата",
    meeting: "Нова учебна сесия",
  }[mode];
  byId("groupFields").hidden = meeting;
  byId("meetingFields").hidden = !meeting;
  for (const section of ["groupFields", "meetingFields"]) {
    byId(section)
      .querySelectorAll("input,select,textarea")
      .forEach((input) => {
        input.disabled = byId(section).hidden;
        input.required = !input.disabled && input.type !== "checkbox";
      });
  }
  if (mode === "edit") {
    for (const k of ["title", "description", "course_id"])
      editor.elements[k].value = group[k];
    editor.elements.is_open.checked = Boolean(group.is_open);
  }
  byId("dialog").showModal();
}
editor.onsubmit = async (event) => {
  event.preventDefault();
  const submit = event.submitter;
  submit.disabled = true;
  const data = Object.fromEntries(new FormData(editor));
  const gid = state.editing?.id;
  try {
    if (state.mode === "meeting") {
      data.starts_at = new Date(data.starts_at).toISOString();
      await api("groups/" + gid + "/sessions", "POST", data);
    } else {
      data.is_open = editor.elements.is_open.checked;
      await api(
        state.mode === "edit" ? "groups/" + gid : "groups",
        state.mode === "edit" ? "PATCH" : "POST",
        data,
      );
    }
    byId("dialog").close();
    await refresh();
    notice("Промените са запазени.");
    byId("pageTitle").focus();
  } catch (e) {
    if (byId("dialog").open) byId("dialogError").textContent = e.message;
    else notice(e.message);
  } finally {
    submit.disabled = false;
  }
};
byId("cancel").onclick = () => byId("dialog").close();
byId("create").onclick = () => openEditor("create");
byId("courseFilter").onchange = draw;
document.querySelectorAll("[data-tab]").forEach(
  (b) =>
    (b.onclick = async () => {
      showTab(b.dataset.tab);
      byId("items").replaceChildren(el("p", "Зареждане…"));
      byId("suggestion").replaceChildren();
      byId("retry").hidden = true;
      notice("");
      const request = refresh();
      const pending = revision;
      try {
        await request;
      } catch (error) {
        if (pending !== revision) return;
        byId("items").replaceChildren();
        notice(error.message);
        byId("retry").hidden = false;
      }
    }),
);
let goalRevision = 0;
byId("goal").oninput = () => {
  goalRevision++;
  byId("suggestion").replaceChildren();
};
byId("recommend").onsubmit = async (event) => {
  const submittedGoal = goalRevision;
  const submittedView = revision;
  const isCurrent = () => submittedGoal === goalRevision && submittedView === revision;
  event.preventDefault();
  const output = byId("suggestion");
  const button = event.submitter;
  button.disabled = true;
  output.textContent = "Търся подходяща група…";
  try {
    const result = await api("recommendations", "POST", {
      goal: byId("goal").value,
    });
    if (!isCurrent()) return;
    const message =
      result.source === "fallback"
        ? "Моделът е недостъпен или върна невалиден избор. Използвано е търсене по ключови думи. "
        : "";
    output.replaceChildren(
      el(
        "span",
        message +
          (result.group
            ? result.group.title + " · " + result.group.course
            : "Няма подходяща отворена група."),
      ),
    );
    if (result.group)
      output.append(
        " ",
        action(
          "Присъедини се към предложената група",
          (e) => joinGroup(result.group.id, e.currentTarget),
          true,
        ),
      );
  } catch (e) {
    if (isCurrent()) output.textContent = e.message;
  } finally {
    button.disabled = false;
  }
};
byId("switchAuth").onclick = () => {
  state.register = !state.register;
  byId("authHeading").textContent = state.register ? "Регистрация" : "Вход";
  byId("submitAccount").textContent = state.register
    ? "Регистрирай се"
    : "Влез";
  byId("switchAuth").textContent = state.register
    ? "Имам акаунт"
    : "Създай акаунт";
  account.elements.password.autocomplete = state.register
    ? "new-password"
    : "current-password";
  account.elements.password.minLength = state.register ? 10 : 1;
  notice(state.register ? "Изберете парола с поне 10 знака." : "");
  account.elements.email.focus();
};
account.onsubmit = async (event) => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  notice("Момент…");
  try {
    await api(
      "auth/" + (state.register ? "register" : "login"),
      "POST",
      Object.fromEntries(new FormData(account)),
    );
    account.reset();
    await start();
  } catch (e) {
    notice(e.message);
  } finally {
    button.disabled = false;
  }
};
byId("logout").onclick = async () => {
  try {
    await api("auth/logout", "POST");
    location.assign("/");
  } catch (e) {
    notice(e.message);
  }
};
async function start() {
  byId("retry").hidden = true;
  notice("Зареждане…");
  try {
    state.user = (await api("me")).user;
    byId("auth").hidden = Boolean(state.user);
    byId("workspace").hidden = !state.user;
    byId("logout").hidden = !state.user;
    if (state.user) {
      byId("who").textContent = state.user.email;
      const courses = await api("courses");
      byId("courseFilter").replaceChildren(new Option("Всички дисциплини", ""));
      byId("courseInput").replaceChildren();
      for (const c of courses) {
        for (const id of ["courseFilter", "courseInput"])
          byId(id).add(new Option(c.title, c.id));
      }
      await refresh();
    }
    const reason = new URLSearchParams(location.search).get("auth");
    notice(
      {
        link: "Влезте с паролата си и изберете „Свържи Google“.",
        denied: "Входът с Google не завърши успешно.",
        unavailable: "Входът с Google не е конфигуриран.",
      }[reason] || "",
    );
    if (reason) history.replaceState(null, "", "/");
  } catch (e) {
    notice(e.message);
    byId("retry").hidden = false;
  }
}
byId("retry").onclick = start;
start();
