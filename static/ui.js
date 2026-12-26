/** Shared pieces: building elements, talking to the app, dialogs and pop-out comments. */

export const LANGUAGES = { english: "English", hinglish: "Hinglish", hindi: "हिन्दी" };

/** `visit` goes up on every page change, so work started by an earlier page can stop. */
export const state = { connected: false, visit: 0 };

/* ---------- Helpers ---------- */

/** Build an element. Text always goes in as text, never as HTML. */
export function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key in el && typeof value !== "string") el[key] = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

export async function api(path, options = {}) {
  if (options.json !== undefined) {
    options.body = JSON.stringify(options.json);
    options.headers = { "Content-Type": "application/json" };
  }
  let res;
  try {
    res = await fetch(`/api${path}`, options);
  } catch {
    throw new Error("The app isn't running. Start it again, then reload this page.");
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(typeof data.detail === "string" ? data.detail : "That didn't work. Check what you entered and try again.");
  }
  return data;
}

export const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
export const paragraphs = (text) => text.split(/\n\s*\n/).filter(Boolean).map((t) => h("p", {}, t));
export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
export const date = (iso) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
export const facts = (rows) => h("dl", { class: "facts" }, rows.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)]));

/* ---------- Dialogs ---------- */

for (const button of document.querySelectorAll("[data-close]")) {
  button.addEventListener("click", () => button.closest("dialog").close());
}

const connectDialog = document.getElementById("connect");
const connectionButton = document.getElementById("connection");
const connectResult = document.getElementById("connect-result");
connectionButton.addEventListener("click", () => {
  connectResult.textContent = "";
  connectDialog.showModal();
});
document.getElementById("connect-check").addEventListener("click", async () => {
  await refreshConnection();
  if (state.connected) connectDialog.close();
  else connectResult.textContent = "Not connected yet. Finish the steps above, then check again.";
});

export async function refreshConnection() {
  try {
    state.connected = (await api("/status")).connected;
  } catch {
    state.connected = false;
  }
  connectionButton.hidden = state.connected;
}

/** True once Claude is connected; otherwise opens the steps and returns false. */
export async function readyForClaude() {
  if (!state.connected) await refreshConnection();
  if (!state.connected) connectionButton.click();
  return state.connected;
}

/** Ask before deleting. `path` is the thing's address in the API. */
export function askToDelete(title, detail, path, then) {
  const dialog = document.getElementById("remove");
  const error = document.getElementById("remove-error");
  error.textContent = "";
  document.getElementById("remove-title").textContent = `Delete “${title}”?`;
  document.getElementById("remove-detail").textContent = detail;
  document.getElementById("remove-yes").onclick = async () => {
    try {
      await api(path, { method: "DELETE" });
      dialog.close();
      then();
    } catch (exc) {
      error.textContent = exc.message;
    }
  };
  dialog.showModal();
}

/** Show progress until a background job ends, then hand its row to `then`.
    `early` sees the row while it is still being written, and returns true to take over from here. */
export async function watch(path, stages, page, box, title, then, early = () => false) {
  const list = h("ol", { class: "stages" });
  const live = h("p", { class: "sr", role: "status" });
  const error = h("p", { class: "error", role: "alert" });
  box.replaceChildren(h("h2", {}, title), list, live, error,
    h("p", { class: "muted" }, "You can leave this page. It keeps going while the app is running."));
  for (let failures = 0; page === state.visit; await wait(1000)) {
    let row;
    try {
      row = await api(path);
      failures = 0;
      error.textContent = "";
    } catch (exc) {
      if (++failures > 3) error.textContent = exc.message;
      continue;
    }
    if (page !== state.visit) return;
    if (row.status !== "running") return then(row);
    if (early(row)) return;
    const now = Math.max(0, stages.indexOf(row.stage));
    if (list.dataset.now !== String(now)) {
      list.dataset.now = String(now);
      list.replaceChildren(...stages.map((stage, i) => h("li", { class: i < now ? "past" : i === now ? "now" : "" }, stage)));
      live.textContent = stages[now];
    }
  }
}

export function flash(el) {
  if (!el) return;
  el.scrollIntoView({ block: "center", behavior: "smooth" });
  el.classList.remove("flash");
  void el.offsetWidth; // restart the animation
  el.classList.add("flash");
  el.addEventListener("animationend", () => el.classList.remove("flash"), { once: true });
}

/** Buttons that act as one choice or as on/off switches. */
export function chips(options, onpick, { selected = null, toggle = false, label } = {}) {
  const buttons = options.map(([value, text]) => h("button", { type: "button", "aria-pressed": String(value === selected), onclick: () => {
    const on = buttons[options.findIndex((o) => o[0] === value)].getAttribute("aria-pressed") === "true";
    const next = toggle && on ? "" : value;
    mark(next);
    onpick(next);
  } }, text));
  const mark = (value) => buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(options[i][0] === value)));
  const group = h("div", { class: "chips", role: "group", "aria-label": label }, buttons);
  group.mark = mark;
  return group;
}

/** Copy text. Phones only allow the modern way on secure addresses, so there is an older one behind it. */
export async function copyText(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const box = h("textarea", { class: "sr", readonly: true });
  box.value = text;
  document.body.append(box);
  box.select();
  const worked = document.execCommand("copy");
  box.remove();
  if (!worked) throw new Error("copy failed");
}

/* ---------- Pop-out comments ----------
   One card, reused. Hovering previews it; a click or tap keeps it open. */

const card = h("div", { class: "pop", popover: "manual", role: "dialog", "aria-label": "Comment" });
document.body.append(card);
let anchor = null;
let pinned = false;
let timer = 0;

export function closePop() {
  clearTimeout(timer);
  if (!anchor) return;
  const from = anchor;
  const hadFocus = card.contains(document.activeElement);
  anchor.classList.remove("popped");
  anchor = null;
  pinned = false;
  card.hidePopover();
  if (hadFocus && from.isConnected) from.focus({ preventScroll: true });
}

function openPop(el, build, kind, pin) {
  clearTimeout(timer);
  if (anchor && anchor !== el) closePop();
  const already = anchor === el;
  anchor = el;
  pinned = pinned || pin;
  if (!already) {
    el.classList.add("popped");
    card.dataset.kind = kind;
    card.replaceChildren(...build().flat(Infinity).filter(Boolean));
    card.showPopover();
    place();
  }
  if (pin) card.querySelector("button")?.focus({ preventScroll: true });
}

function place() {
  if (!anchor || matchMedia("(max-width: 56rem)").matches) {
    card.style.left = card.style.top = ""; // on a phone the card sits at the bottom
    return;
  }
  const at = anchor.getClientRects()[0] ?? anchor.getBoundingClientRect();
  const below = at.bottom + 10 + card.offsetHeight < innerHeight;
  card.style.left = `${Math.max(12, Math.min(at.left, innerWidth - card.offsetWidth - 12))}px`;
  card.style.top = `${below ? at.bottom + 10 : Math.max(12, at.top - card.offsetHeight - 10)}px`;
  card.dataset.side = below ? "below" : "above";
}

/** Give an element a comment that pops out. `build` returns the card's contents. */
export function popsOut(el, kind, build, { hover = true } = {}) {
  el.addEventListener("click", (e) => { e.stopPropagation(); openPop(el, build, kind, true); });
  if (el.tagName !== "BUTTON") {
    el.setAttribute("role", "button");
    el.setAttribute("tabindex", "0");
    el.addEventListener("keydown", (e) => {
      if (e.target === el && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); openPop(el, build, kind, true); }
    });
  }
  if (hover) {
    el.addEventListener("pointerenter", (e) => {
      if (e.pointerType !== "mouse" || pinned) return;
      clearTimeout(timer);
      timer = setTimeout(() => openPop(el, build, kind, false), 140);
    });
    el.addEventListener("pointerleave", leave);
  }
  return el;
}
function leave() {
  clearTimeout(timer);
  if (!pinned) timer = setTimeout(closePop, 220);
}
card.addEventListener("pointerenter", () => clearTimeout(timer));
card.addEventListener("pointerleave", leave);
card.addEventListener("click", (e) => e.stopPropagation());
document.addEventListener("click", closePop);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closePop(); });
document.addEventListener("scroll", () => (pinned ? place() : closePop()), true);
addEventListener("resize", closePop);
