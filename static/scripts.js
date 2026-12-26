import { LANGUAGES, api, askToDelete, chips, closePop, date, facts, flash, h, paragraphs, plural, popsOut, readyForClaude, state, watch } from "./ui.js";
import { waysToSeeIt } from "./views.js";

const main = document.getElementById("main");
const STAGES = [
  "Reading the script", "Finding the conflict", "Setting the circumstances",
  "Working out what each character wants", "Marking the beats", "Looking for what's easy to miss",
  "Writing dos and don'ts", "Choosing exercises", "Finding the inner voice",
];

const pasteDialog = document.getElementById("paste");
pasteDialog.querySelector("form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const error = document.getElementById("paste-error");
  error.textContent = "";
  try {
    const { id } = await api("/scripts/paste", {
      method: "POST",
      json: { title: document.getElementById("paste-name").value, text: document.getElementById("paste-text").value },
    });
    pasteDialog.close();
    form.reset();
    location.hash = `#/script/${id}`;
  } catch (exc) {
    error.textContent = exc.message;
  }
});

export async function scriptsPage(page) {
  document.title = "Co-actor";
  const scripts = await api("/scripts");
  if (page !== state.visit) return;
  const error = h("p", { class: "error", role: "alert" });
  const file = h("input", { type: "file", accept: ".pdf,.fdx,.docx,.txt,.md,.fountain,.pages", hidden: true, onchange: () => upload(file.files[0]) });
  const choose = h("button", { type: "button", class: "primary", onclick: () => file.click() }, "Upload a script");

  async function upload(picked) {
    if (!picked) return;
    error.textContent = "";
    choose.disabled = true;
    choose.textContent = "Uploading…";
    try {
      const body = new FormData();
      body.append("file", picked);
      const { id } = await api("/scripts/upload", { method: "POST", body });
      location.hash = `#/script/${id}`;
    } catch (exc) {
      error.textContent = exc.message;
      choose.disabled = false;
      choose.textContent = "Upload a script";
      file.value = "";
    }
  }

  const drop = h("section", {
    class: "drop", "aria-label": "Add a script",
    ondragover: (e) => { e.preventDefault(); drop.classList.add("over"); },
    ondragleave: () => drop.classList.remove("over"),
    ondrop: (e) => { e.preventDefault(); drop.classList.remove("over"); upload(e.dataTransfer.files[0]); },
  },
    h("p", {}, "Drop a script here to break it down. PDF, Final Draft, Word or text, in Hindi, Hinglish or English."),
    h("div", { class: "actions" }, choose, h("button", { type: "button", class: "quiet", onclick: () => pasteDialog.showModal() }, "Paste text"), file),
    error,
  );

  const line = (s) => [
    s.characters.slice(0, 4).join(", "),
    s.pages ? plural(s.pages, "page") : "",
    s.breakdowns ? plural(s.breakdowns, "breakdown") : "No breakdown yet",
    date(s.created_at),
  ].filter(Boolean).join(" · ");

  main.replaceChildren(h("div", { class: "home" },
    h("h1", {}, "Your scripts"),
    drop,
    scripts.length
      ? h("ul", { class: "scripts" }, scripts.map((s) => h("li", {},
          h("a", { href: `#/script/${s.id}` },
            h("h3", {}, s.title, s.is_sample ? h("span", { class: "tag" }, "Example") : null),
            h("span", { class: "muted" }, line(s))),
          h("button", { type: "button", class: "quiet", "aria-label": `Delete ${s.title}`, onclick: () => askToDelete(s.title, "This also deletes its breakdowns, and any character interview or actions you made for it. You can't undo it.", `/scripts/${s.id}`, () => scriptsPage(state.visit)) }, "Delete"))))
      : h("p", { class: "muted" }, "Scripts you add will be listed here."),
  ));
}

/* ---------- Script page ---------- */

export async function scriptPage(page, id) {
  const script = await api(`/scripts/${id}`);
  if (page !== state.visit) return;
  document.title = `${script.title} | Co-actor`;
  const isPdf = script.kind === "pdf";
  const sheet = h("section", { class: "sheet", "aria-label": "Script", tabindex: "0" });
  const body = h("div");
  const interview = h("a", { class: "button rehearse", hidden: true });
  const actions = h("a", { class: "button rehearse", hidden: true }, "Find your actions");
  const desk = h("div", { class: "desk", "data-view": "notes" });
  const viewButtons = Object.fromEntries([["script", "Script"], ["notes", "Notes"]].map(([view, label]) =>
    [view, h("button", { type: "button", onclick: () => show(view) }, label)]));

  /** On a phone only one side fits; on a wide screen this changes nothing. */
  function show(view) {
    desk.dataset.view = view;
    for (const [name, button] of Object.entries(viewButtons)) button.setAttribute("aria-pressed", String(name === view));
    if (view === "script") alignMarks(sheet);
  }

  /** Bring a line of the script (or a PDF page) into view. */
  function goTo(at) {
    show("script");
    if (isPdf) sheet.querySelector("iframe").replaceWith(pdf(at));
    else flash(sheet.querySelector(`[data-n="${at}"]`));
  }

  const pdf = (at) => h("iframe", { src: `/api/scripts/${id}/file#page=${at ?? 1}&navpanes=0&view=FitH`, title: `${script.title}, PDF` });

  function drawScript(row, openNote) {
    if (isPdf) {
      if (!sheet.firstChild) sheet.append(h("p", { class: "pdf-link" }, h("a", { href: `/api/scripts/${id}/file`, target: "_blank" }, "Open the PDF")), pdf());
      return;
    }
    const result = row?.result;
    const bare = (name) => name.replace(/\s*\([^)]*\)\s*/g, "").replace(/[\s:]+$/, "").trim().toUpperCase();
    const role = bare(row?.role || result?.role || "");
    let yours = false;
    sheet.replaceChildren(h("div", { class: "script" }, script.blocks.map((block, i) => {
      const n = i + 1;
      if (block.type === "character") yours = Boolean(role) && bare(block.text) === role;
      else if (block.type === "scene") yours = false; // speech that carries on after an action keeps its speaker
      const at = (items = []) => items.map((item, k) => ({ ...item, k })).filter((item) => item.at === n);
      return h("p", { class: `block ${block.type}${yours && block.type === "dialogue" ? " yours" : ""}`, "data-n": String(n) },
        h("span", {}, markDetails(block.text, at(result?.easy_to_miss), openNote)),
        at(result?.beats).map((b) => popsOut(
          h("button", { type: "button", class: "beat-mark", "aria-label": `Beat ${b.k + 1}: ${b.title}` }, String(b.k + 1)), "beat", () => [
            h("h3", {}, b.title), h("p", {}, b.playing),
            h("button", { type: "button", class: "quiet", onclick: () => openNote("beats", `beat-${b.k}`) }, "Open this beat")])));
    })));
    alignMarks(sheet);
  }

  /** Underline each quoted detail inside a line of the script. */
  function markDetails(text, details, openNote) {
    const parts = [];
    let from = 0;
    const found = details.map((d) => ({ ...d, start: text.indexOf(d.quote) })).filter((d) => d.start >= 0 && d.quote);
    for (const d of found.sort((a, b) => a.start - b.start)) {
      if (d.start < from) continue;
      parts.push(text.slice(from, d.start), popsOut(h("mark", { "data-miss": String(d.k) }, d.quote), "miss", () => [
        h("p", {}, d.why_it_matters), h("p", {}, h("b", {}, "Use it: "), d.use_it),
        h("button", { type: "button", class: "quiet", onclick: () => openNote("miss", `miss-${d.k}`) }, "Open in notes")]));
      from = d.start + d.quote.length;
    }
    return [...parts, text.slice(from)];
  }

  /* ----- Notes: asking for a breakdown ----- */

  function setup(previous) {
    drawScript(null);
    let language = previous?.language ?? "english";
    const role = h("input", { type: "text", id: "role", maxlength: "100", autocomplete: "off", oninput: () => syncChips() });
    role.value = previous?.role ?? "";
    const names = script.characters.map((name) => [name, name]);
    const roles = chips(names, (name) => { role.value = name; }, { toggle: true, label: "Characters" });
    const syncChips = () => roles.mark(role.value.trim().toUpperCase());
    syncChips();
    const notes = h("textarea", { id: "about", rows: "3", maxlength: "4000" });
    notes.value = previous?.notes ?? "";
    const error = h("p", { class: "error", role: "alert" }, previous?.status === "failed" ? previous.error : "");
    const go = h("button", { type: "submit", class: "primary" }, "Break down this script");

    async function submit(event) {
      event.preventDefault();
      error.textContent = "";
      if (!(await readyForClaude())) return;
      go.disabled = true;
      try {
        const { id: rowId } = await api(`/scripts/${id}/breakdowns`, { method: "POST", json: { role: role.value, language, notes: notes.value } });
        waitFor(rowId);
      } catch (exc) {
        error.textContent = exc.message;
        go.disabled = false;
      }
    }

    body.replaceChildren(h("form", { class: "setup", onsubmit: submit },
      error,
      h("div", {}, h("label", { for: "role" }, "Who are you playing?"), role,
        names.length ? roles : null,
        h("p", { class: "hint" }, "Leave it empty if you haven't been cast yet.")),
      h("fieldset", {}, h("legend", {}, "Language for your notes"), h("div", { class: "choices" }, Object.entries(LANGUAGES).map(([value, label]) =>
        h("label", {}, h("input", { type: "radio", name: "language", value, checked: value === language, onchange: () => { language = value; } }), label)))),
      h("div", {}, h("label", { for: "about" }, "Anything your teacher should know? (optional)"), notes,
        h("p", { class: "hint" }, "For example: it's a self-tape, a note from the director, or what you're struggling with.")),
      h("div", { class: "actions" }, go,
        latest() ? h("button", { type: "button", class: "quiet", onclick: () => open(latest()) }, "Back to breakdown") : null)));
  }

  function waitFor(rowId) {
    watch(`/breakdowns/${rowId}`, STAGES, page, body, "Working on your breakdown", (row) => {
      if (row.status === "failed") return setup(row);
      script.breakdowns = [row, ...script.breakdowns.filter((b) => b.id !== row.id)];
      open(row);
    });
  }

  const latest = () => script.breakdowns.find((b) => b.status === "done");

  /* ----- Notes: the breakdown ----- */

  function open(row) {
    const r = row.result;
    interview.href = `#/interview/${row.id}`;
    interview.textContent = `Be interviewed as ${r.role}`;
    interview.hidden = false;
    actions.href = `#/actions/${row.id}`;
    actions.hidden = false;
    const link = (at, text) => h("button", { type: "button", class: "to-script", title: isPdf ? `Page ${at}` : "Show in script", onclick: () => goTo(at) }, text);
    const part = (title, ...content) => h("section", { class: "part" }, h("h2", {}, title), content);
    const advice = (items) => h("ul", { class: "advice" }, items.map((a) => h("li", {}, h("b", {}, a.what), a.why)));

    const checked = new Set(row.checked);
    const check = (key, ...content) => {
      const box = h("input", { type: "checkbox", checked: checked.has(key), onchange: async () => {
        box.checked ? checked.add(key) : checked.delete(key);
        try {
          await api(`/breakdowns/${row.id}/checked`, { method: "PUT", json: { checked: [...checked] } });
          row.checked = [...checked];
        } catch {
          box.checked = !box.checked;
          box.checked ? checked.add(key) : checked.delete(key);
        }
      } });
      return h("li", {}, h("label", {}, box, h("span", {}, content)));
    };

    /** Pointing at a note lights up the lines it is about. */
    const lights = (match) => ({
      onpointerenter: () => sheet.querySelectorAll(".block").forEach((el) => el.classList.toggle("lit", match(Number(el.dataset.n)))),
      onpointerleave: () => sheet.querySelectorAll(".lit").forEach((el) => el.classList.remove("lit")),
    });

    let ways = null;
    const panels = {
      overview: ["Overview", () => [
        h("p", { class: "lead" }, r.one_liner),
        h("section", { class: "part" }, paragraphs(r.story)),
        part("Circumstances", facts([
          ["Where and when", r.circumstances.where_and_when], ["Just before", r.circumstances.moment_before],
          ["At stake", r.circumstances.stakes], ["Their world", r.circumstances.world]])),
        part("Between them", paragraphs(r.dynamic)),
        part(`${r.role}, first line to last`, h("ol", { class: "arc" }, r.arc.map((step) => h("li", {}, step)))),
      ]],
      ways: ["Ways to see it", () => [ways ??= waysToSeeIt(page, row, link)]],
      characters: ["Characters", () => [
        r.characters.map((c) => part(c.name, paragraphs(c.who), facts([
          ["Wants", c.wants], ["Is hiding", c.hiding], ["Wants underneath", c.wants_underneath],
          ["In the way", c.obstacle], ["Contradiction", c.contradiction]]))),
        part("Before the scene, in private",
          h("p", { class: "muted" }, "Invented from the script. Argue with it, then ", h("a", { href: `#/interview/${row.id}` }, "find your own in an interview"), "."),
          h("div", { class: "voice" }, paragraphs(r.inner_voice))),
      ]],
      beats: ["Beats", () => r.beats.map((b, i) => h("section", { class: "beat", id: `beat-${i}`, ...lights((n) => n >= b.at && n < (r.beats[i + 1]?.at ?? Infinity)) },
        h("div", { class: "beat-no", "aria-hidden": "true" }, String(i + 1)),
        h("div", {}, h("h3", {}, b.title), h("p", { class: "quote" }, link(b.at, b.opening_words)), facts([
          ["What happens", b.what_happens], ["What you're doing", b.playing], ["Not said", b.unsaid],
          ["Power", b.power], ["In the body", b.body]]))))],
      miss: ["Easy to miss", () => r.easy_to_miss.map((d, i) => h("section", { class: "miss", id: `miss-${i}`, ...lights((n) => n === d.at) },
        h("p", { class: "quote" }, link(d.at, d.quote)),
        h("p", {}, d.why_it_matters),
        h("p", {}, h("b", {}, "Use it: "), d.use_it)))],
      advice: ["Dos and don'ts", () => [part("Do", advice(r.do)), part("Don't", advice(r.dont))]],
      rehearse: ["Rehearse", () => [
        part("Don't forget", h("ul", { class: "checks" }, r.dont_forget.map((text, i) => check(`forget-${i}`, text)))),
        part("Work on", h("ul", { class: "checks" }, r.work_on.map((w, i) => check(`work-${i}`, h("b", {}, w.focus), w.how)))),
        part("Decide for yourself", h("p", { class: "muted" }, "The script doesn't answer these. You have to."),
          h("ul", { class: "advice" }, r.questions.map((q) => h("li", {}, q)))),
      ]],
    };

    const keys = Object.keys(panels);
    const panel = h("div", { role: "tabpanel", id: "panel" });
    const slider = h("i", { class: "slider", "aria-hidden": "true" });
    const tabs = keys.map((key) => h("button", {
      type: "button", role: "tab", id: `tab-${key}`, "aria-controls": "panel", onclick: () => select(key),
      onkeydown: (e) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (!step) return;
        const next = keys[(keys.indexOf(key) + step + keys.length) % keys.length];
        select(next);
        document.getElementById(`tab-${next}`).focus();
      },
    }, panels[key][0]));
    function select(key) {
      tabs.forEach((tab, i) => {
        tab.setAttribute("aria-selected", String(keys[i] === key));
        tab.tabIndex = keys[i] === key ? 0 : -1;
      });
      panel.setAttribute("aria-labelledby", `tab-${key}`);
      panel.replaceChildren(...panels[key][1]().flat(Infinity));
      const tab = tabs[keys.indexOf(key)];
      tab.scrollIntoView({ block: "nearest", inline: "nearest" });
      slider.style.cssText = `left:${tab.offsetLeft}px;width:${tab.offsetWidth}px;top:${tab.offsetTop + tab.offsetHeight - 4}px;bottom:auto`;
    }
    const openNote = (key, elementId) => {
      closePop();
      show("notes");
      select(key);
      flash(document.getElementById(elementId));
    };

    const done = script.breakdowns.filter((b) => b.status === "done");
    const picker = h("select", { "aria-label": "Breakdown", onchange: () => open(done.find((b) => b.id === picker.value)) },
      done.map((b) => h("option", { value: b.id, selected: b.id === row.id }, `${b.result.role} · ${LANGUAGES[b.language]} · ${date(b.created_at)}`)));
    body.replaceChildren(
      h("div", { class: "versions" }, picker, h("button", { type: "button", class: "quiet", onclick: () => setup() }, "New breakdown")),
      h("div", { class: "tabs", role: "tablist", "aria-label": "Parts of the breakdown" }, tabs, slider),
      panel);
    select("overview");
    drawScript(row, openNote);
  }

  desk.append(
    h("div", { class: "views" }, Object.values(viewButtons)),
    sheet,
    h("section", { class: "notes", "aria-label": "Notes" },
      h("header", {}, h("h1", {}, script.title),
        script.is_sample ? h("p", { class: "muted" }, "An example scene written for Co-actor, with a finished breakdown.") : null,
        h("div", { class: "work" }, interview, actions, h("a", { class: "button rehearse", href: `#/script/${id}/partner` }, "Rehearse with a scene partner"))),
      body));
  main.replaceChildren(desk);
  show("notes");

  const newest = script.breakdowns[0];
  if (newest?.status === "running") { drawScript(null); waitFor(newest.id); }
  else if (newest?.status === "failed") setup(newest);
  else if (newest) open(newest);
  else setup();
}

/** Lines are indented by type; put every beat mark in the same left margin. */
function alignMarks(sheet) {
  const page = sheet.querySelector(".script");
  if (!page) return;
  const left = page.getBoundingClientRect().left + parseFloat(getComputedStyle(page).paddingLeft) - 38;
  for (const mark of page.querySelectorAll(".beat-mark")) {
    mark.style.left = `${left - mark.parentElement.getBoundingClientRect().left}px`;
  }
}
new ResizeObserver(() => document.querySelectorAll(".sheet").forEach(alignMarks)).observe(main);

