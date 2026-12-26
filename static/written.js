/** Monologues and scenes: the lists, the form for a new one, and the page where drafts are read and changed. */

import { LANGUAGES, api, askToDelete, chips, closePop, copyText, date, facts, flash, h, plural, popsOut, readyForClaude, state, wait, watch } from "./ui.js";

const main = document.getElementById("main");
const WORDS_PER_MINUTE = 120; // the same pace the writer is given
const KINDS = { turn: "Turn", unsaid: "Not said", body: "In the body", word: "Word choice" };
const LENGTHS = [1, 2, 3, 5, 7, 10];
const GENDERS = [["Woman", "Woman"], ["Man", "Man"], ["Non-binary person", "Non-binary"], ["", "Any"]];
const LINE = ["Say it more simply", "Make it sharper", "Cut this", "Give me another version"];
const LOOKING = "Looking things up online";

const MONOLOGUE = {
  one: "monologue", many: "Monologues", home: "#/monologues",
  invite: "Give a few keywords and get a new piece to practise with. Then change it until it fits you.",
  example: "For example: scooter, elder brother, a wedding tomorrow",
  stages: ["Thinking it through", "Finding the person", "Writing the monologue", "Adding notes for you"],
  changes: ["Make it shorter", "Make it funnier", "Explain less", "Give it a stronger ending", "Use more everyday words"],
};
const SCENE = {
  one: "scene", many: "Scenes", home: "#/scenes",
  invite: "Describe a scene for two or three people and get a few drafts. Pick one, then change it until you're happy.",
  example: "For example: two sisters, one house to sell, their father's radio",
  stages: ["Thinking it through", "Finding the people", "Writing the scene", "Adding notes for you"],
  changes: ["Make it shorter", "Raise the tension", "Explain less", "Give it a stronger ending", "Balance the parts better"],
};

const words = (paragraphs) => paragraphs.filter((p) => p.kind === "speech").reduce((n, p) => n + p.text.trim().split(/\s+/).length, 0);
const length = (n) => {
  const minutes = Math.round((n / WORDS_PER_MINUTE) * 2) / 2;
  return minutes < 1 ? "Under a minute" : `About ${plural(minutes, "minute")}`;
};

/* ---------- The lists ---------- */

export const monologuesPage = (page) => listPage(page, MONOLOGUE);
export const scenesPage = (page) => listPage(page, SCENE);

async function listPage(page, kind) {
  document.title = `${kind.many} | Co-actor`;
  const pieces = await api(`/${kind.one}s`);
  if (page !== state.visit) return;
  main.replaceChildren(h("div", { class: "home" },
    h("h1", {}, kind.many),
    h("section", { class: "invite" }, h("p", {}, kind.invite),
      h("a", { class: "button primary", href: `${kind.home}/new` }, `Write a ${kind.one}`)),
    pieces.length
      ? h("ul", { class: "scripts" }, pieces.map((m) => h("li", {},
          h("a", { href: `#/${kind.one}/${m.id}` },
            h("h3", {}, m.title, m.brief.is_sample ? h("span", { class: "tag" }, "Example") : null),
            h("span", { class: "muted" }, [m.brief.about, m.brief.people ? plural(m.brief.people.length, "person").replace("persons", "people") : null,
              LANGUAGES[m.brief.language], plural(m.brief.minutes, "minute"), date(m.created_at)].filter(Boolean).join(" · "))),
          h("button", { type: "button", class: "quiet", "aria-label": `Delete ${m.title}`, onclick: () =>
            askToDelete(m.title, "This deletes every draft of it. You can't undo it.", `/pieces/${m.id}`, () => listPage(state.visit, kind)) }, "Delete"))))
      : h("p", { class: "muted" }, `${kind.many} you write will be listed here.`)));
}

/* ---------- The form for a new one ---------- */

const field = (id, label, input, extra) => h("div", {}, h("label", { for: id }, label), input, extra);
const line = (id, props = {}) => h("input", { type: "text", id, autocomplete: "off", maxlength: "200", ...props });
const group = (label, ...control) => h("fieldset", {}, h("legend", {}, label), control);

export function newMonologuePage() {
  const listener = line("listener");
  const listeners = chips(["A parent", "A lover", "An ex", "A friend", "A boss", "A stranger", "God", "Themselves"].map((x) => [x, x]),
    (value) => { listener.value = value; }, { toggle: true, label: "Suggestions" });
  listener.addEventListener("input", () => listeners.mark(listener.value));
  const age = line("age", { maxlength: "60" });
  let gender = "";
  formPage(MONOLOGUE, {
    who: [group("Who is speaking?", chips(GENDERS, (v) => { gender = v; }, { selected: "", label: "Gender" })),
      field("listener", "Who are they talking to?", listener, listeners)],
    more: [field("age", "Age", age)],
    read: () => ({ gender, speaking_to: listener.value.trim(), age: age.value.trim() }),
  });
}

export function newScenePage() {
  const people = [1, 2, 3].map((n) => {
    const who = line(`person-${n}`);
    const person = { gender: "", who };
    person.box = h("div", { class: "person", hidden: n === 3 }, field(`person-${n}`, `Person ${n}`, who),
      chips(GENDERS, (v) => { person.gender = v; }, { selected: "", label: `Person ${n}, gender` }));
    return person;
  });
  let count = 2;
  let takes = 3;
  formPage(SCENE, {
    who: [group("How many people?", chips([[2, "2 people"], [3, "3 people"]], (n) => { count = n; people[2].box.hidden = n < 3; }, { selected: 2, label: "How many people" })),
      group("Who are they?", h("p", { class: "hint" }, "For example: elder sister, 35, moved to Pune. Leave it empty to be surprised."), people.map((p) => p.box))],
    more: [],
    read: () => ({ takes, people: people.slice(0, count).map((p) => ({ who: p.who.value.trim(), gender: p.gender })) }),
    last: group("How many drafts to start with?", chips([[1, "1"], [2, "2"], [3, "3"]], (n) => { takes = n; }, { selected: 3, label: "Drafts" }),
      h("p", { class: "hint" }, "Each one takes a different way in. More drafts use more of your Claude plan.")),
  });
}

function formPage(kind, { who, more, read, last = null }) {
  document.title = `Write a ${kind.one} | Co-actor`;
  const brief = { language: "hinglish", minutes: 2 };
  const about = h("textarea", { id: "about", rows: "2", maxlength: "1000", required: true });
  const situation = h("textarea", { id: "situation", rows: "3", maxlength: "2000" });
  const mood = line("mood");
  const lookUp = h("input", { type: "checkbox", checked: true });

  const pasted = h("textarea", { id: "pasted", rows: "4", maxlength: "60000" });
  const file = h("input", { type: "file", accept: ".pdf,.fdx,.docx,.txt,.md,.fountain,.pages", hidden: true, onchange: () => showFile() });
  const pick = h("button", { type: "button", class: "quiet", onclick: () => file.click() }, "Upload a file");
  const drop = h("button", { type: "button", class: "quiet", hidden: true, onclick: () => { file.value = ""; showFile(); } }, "Remove file");
  function showFile() {
    pick.textContent = file.files[0]?.name ?? "Upload a file";
    drop.hidden = !file.files[0];
    pasted.disabled = Boolean(file.files[0]);
  }

  const error = h("p", { class: "error", role: "alert" });
  const go = h("button", { type: "submit", class: "primary" }, `Write my ${kind.one}`);

  async function submit(event) {
    event.preventDefault();
    error.textContent = "";
    if (!(await readyForClaude())) return;
    go.disabled = true;
    const body = new FormData();
    body.append("brief", JSON.stringify({ ...brief, ...read(), about: about.value.trim(), situation: situation.value.trim(), mood: mood.value.trim(), look_up: lookUp.checked }));
    if (file.files[0]) body.append("file", file.files[0]);
    else body.append("reference_text", pasted.value);
    try {
      const { id } = await api(`/${kind.one}s`, { method: "POST", body });
      location.hash = `#/${kind.one}/${id}`;
    } catch (exc) {
      error.textContent = exc.message;
      go.disabled = false;
    }
  }

  const situationField = field("situation", "What is happening?", situation);
  const isScene = kind === SCENE;
  main.replaceChildren(h("div", { class: "home" }, h("h1", {}, `Write a ${kind.one}`),
    h("form", { class: "setup brief", onsubmit: submit },
      field("about", "What is it about? Keywords are fine.", about, h("p", { class: "hint" }, kind.example)),
      isScene ? who : null,
      isScene ? situationField : null,
      group("How long?", chips(LENGTHS.map((n) => [n, `${n} min`]), (n) => { brief.minutes = n; }, { selected: 2, label: "Length" })),
      group("Which language?", chips(Object.entries(LANGUAGES), (v) => { brief.language = v; }, { selected: "hinglish", label: "Language" })),
      isScene ? field("mood", "Mood (optional)", mood) : who,
      isScene ? null : h("details", { class: "more" }, h("summary", {}, "More detail (optional)"),
        situationField, h("div", { class: "pair" }, more, field("mood", "Mood", mood))),
      h("details", { class: "more" }, h("summary", {}, "Add a reference (optional)"),
        h("p", { class: "hint" }, "A piece you like. The writer learns from its style and writes something new."),
        h("div", { class: "actions" }, pick, drop, file),
        field("pasted", "Or paste the text", pasted)),
      h("label", { class: "switch" }, lookUp, h("span", {}, h("b", {}, "Look things up online first"), "For true details about the place, work and people. It takes longer and uses more of your plan.")),
      last, error,
      h("div", { class: "actions" }, go, h("a", { class: "button quiet", href: kind.home }, "Cancel")))));
}

/* ---------- One piece and its drafts ---------- */

export const monologuePage = (page, id) => piecePage(page, id, MONOLOGUE);
export const scenePage = (page, id) => piecePage(page, id, SCENE);

async function piecePage(page, id, kind) {
  let piece = await api(`/pieces/${id}`);
  if (page !== state.visit) return;
  const box = h("div", { class: "stage-page" });
  main.replaceChildren(box);
  let playing = ""; // the part whose lines are marked
  let polling = false;
  let drawLater = () => {};

  // Drafts arrive newest first. A failed one takes no number.
  const numbered = () => piece.drafts.filter((d) => d.status !== "failed").reverse();
  const done = () => numbered().filter((d) => d.status === "done");
  const running = () => numbered().filter((d) => d.status === "running");
  const refresh = async () => { piece = await api(`/pieces/${id}`); };

  show();

  /** Decide what to put on screen: something being written, the best draft to read, or what went wrong. */
  function show() {
    const changing = running().find((d) => d.parent_id);
    if (changing) return waitFor(changing);
    if (!done().length && running().length) return waitFor(running()[0]);
    const newest = piece.drafts[0];
    if (newest.status === "failed" && (newest.parent_id || !done().length)) return failed(newest);
    // Several first drafts: start with the first. After a change: the latest.
    open(newest.parent_id ? newest : done()[0]);
  }

  function waitFor(draft) {
    const steps = [...(piece.brief.look_up && !done().length ? [LOOKING] : []), ...kind.stages];
    const several = running().length > 1;
    const title = draft.parent_id ? "Writing a new draft" : several ? `Writing ${running().length} drafts` : `Writing your ${kind.one}`;
    watch(`/drafts/${draft.id}`, steps, page, box, title, async (row) => {
      await refresh();
      if (page !== state.visit) return;
      if (row.status === "done") return open(row, true);
      if (row.parent_id) return failed(row);
      show();
    });
  }

  function failed(draft) {
    const last = done().at(-1);
    const note = h("p", { class: "error", role: "alert" }, draft.error);
    const again = h("button", { type: "button", class: "primary", onclick: () => send({ parent_id: draft.parent_id, request: draft.request }, note, again) }, "Try again");
    box.replaceChildren(h("h2", {}, "This draft didn't get written"), note, h("div", { class: "actions" }, again,
      last ? h("button", { type: "button", class: "quiet", onclick: () => open(last) }, "Back to the last draft") : h("a", { class: "button quiet", href: kind.home }, `Your ${kind.one}s`)));
  }

  async function send(body, error, button) {
    error.textContent = "";
    if (!(await readyForClaude())) return;
    button.disabled = true;
    try {
      const { id: draftId } = await api(`/pieces/${id}/drafts`, { method: "POST", json: body });
      await refresh();
      waitFor(piece.drafts.find((d) => d.id === draftId));
    } catch (exc) {
      error.textContent = exc.message;
      button.disabled = false;
    }
  }

  function open(draft, fresh = false) {
    const r = draft.result;
    const scene = kind === SCENE;
    document.title = `${r.title} | Co-actor`;
    const count = words(r.paragraphs);

    /* Feedback: tapping a line or a suggestion adds to one note, so changes go in together. */
    const request = h("textarea", { id: "request", rows: "4", maxlength: "4000" });
    const situation = scene ? h("textarea", { id: "situation", rows: "5", maxlength: "2000" }) : null;
    if (scene) situation.value = r.situation;
    const error = h("p", { class: "error", role: "alert" });
    const go = h("button", { type: "submit", class: "primary" }, "Write a new draft");
    const add = (text) => {
      request.value = [request.value.trimEnd(), text].filter(Boolean).join("\n");
      closePop();
      flash(request);
    };
    const addAndType = (text) => { add(text); request.focus({ preventScroll: true }); };

    const paper = h("article", { class: `paper${scene ? " cast" : ""}${fresh ? " fresh" : ""}`, lang: piece.brief.language === "english" ? "en" : "hi" },
      scene ? h("p", { class: "place" }, r.heading) : null,
      r.paragraphs.map((p, i) => {
        const el = h("p", { class: p.kind, style: `--i:${i}`, "data-speaker": p.speaker || null },
          p.speaker ? h("b", { class: "speaker" }, p.speaker) : null,
          h("span", { class: "said" }, markNotes(p.text, r.notes.filter((n) => n.at === i + 1))));
        if (p.kind === "action") return el;
        const short = p.text.length > 60 ? `${p.text.slice(0, 57).trimEnd()}…` : p.text;
        const quote = p.speaker ? `${p.speaker}: “${short}”` : `“${short}”`;
        el.append(popsOut(h("button", { type: "button", class: "pencil", "aria-label": `Change this part: ${short}` }, "Change"), "change", () => [
          h("h3", {}, "Change this part"),
          h("div", { class: "chips" }, LINE.map((what) => h("button", { type: "button", onclick: () => add(`${quote} ${what}.`) }, what))),
          h("button", { type: "button", class: "quiet", onclick: () => addAndType(`${quote} `) }, "Write my own note"),
        ], { hover: false }));
        return el;
      }));

    const present = Object.keys(KINDS).filter((k) => r.notes.some((n) => n.kind === k));
    const legend = h("div", { class: "legend", role: "group", "aria-label": "Show notes" }, present.map((k) =>
      h("button", { type: "button", "data-kind": k, "aria-pressed": "true", onclick: (e) => {
        const hidden = paper.classList.toggle(`hide-${k}`);
        e.currentTarget.setAttribute("aria-pressed", String(!hidden));
      } }, KINDS[k])));

    let parts = null;
    if (scene) {
      const names = r.characters.map((c) => c.name);
      if (!names.includes(playing)) playing = "";
      const mark = () => paper.querySelectorAll("[data-speaker]").forEach((el) => el.classList.toggle("yours", el.dataset.speaker === playing));
      parts = h("div", { class: "playing" }, h("span", {}, "I'm playing"),
        chips(names.map((n) => [n, n]), (n) => { playing = n; mark(); }, { selected: playing, toggle: true, label: "The part I'm playing" }));
      mark();
    }

    const drafts = h("div", { class: "drafts" });
    function drawDrafts() {
      const all = numbered();
      if (all.length < 2) return drafts.replaceChildren();
      const ready = all.map((d, i) => [d, `Draft ${i + 1}`]).filter(([d]) => d.status === "done");
      const left = running().length;
      drafts.replaceChildren(
        chips(ready.map(([d, label]) => [d.id, label]), (draftId) => open(done().find((d) => d.id === draftId)), { selected: draft.id, label: "Drafts" }),
        h("p", { class: "muted", role: "status" }, left ? `${plural(left, "more draft")} on the way` : ""));
    }
    drawDrafts();
    drawLater = drawDrafts;
    follow();

    const copied = h("span", { class: "sr", role: "status" });
    const copy = h("button", { type: "button", class: "quiet", onclick: async () => {
      const text = [scene ? r.heading : null, ...r.paragraphs.map((p) => (p.kind === "action" ? `(${p.text})` : p.speaker ? `${p.speaker.toUpperCase()}\n${p.text}` : p.text))].filter(Boolean).join("\n\n");
      try {
        await copyText(text);
        copy.textContent = copied.textContent = "Copied";
      } catch {
        copy.textContent = copied.textContent = "Couldn't copy";
      }
      setTimeout(() => { copy.textContent = "Copy text"; }, 1600);
    } }, "Copy text");
    /** Both need the draft in Scripts first. */
    const toScript = (label, then = "") => h("button", { type: "button", class: "quiet", onclick: async () => {
      try {
        location.hash = `#/script/${(await api(`/drafts/${draft.id}/script`, { method: "POST" })).id}${then}`;
      } catch (exc) {
        error.textContent = exc.message;
      }
    } }, label);
    const breakdown = toScript(scene ? "I'm happy, break it down" : "Break it down");
    const rehearse = toScript(scene ? "Rehearse it" : "Learn the lines", "/partner");

    const sources = piece.reference.sources ?? [];
    box.replaceChildren(h("div", { class: "duo" },
      h("div", {},
        h("header", { class: "bill" }, h("h1", {}, r.title), h("p", {}, scene ? r.version : r.character),
          h("p", { class: "muted" }, `${length(count)}, ${count} words`)),
        drafts,
        r.changes ? h("p", { class: "changed" }, h("b", {}, "What changed: "), r.changes) : null,
        parts, legend, paper,
        h("div", { class: "actions" }, copy, breakdown, rehearse, copied)),
      h("aside", {},
        h("section", { class: "part" }, scene
          ? facts(r.characters.map((c) => [c.name, [h("span", {}, c.who), h("span", { class: "wants" }, h("b", {}, "Wants: "), c.wants)]]))
          : facts([["Speaking to", r.speaking_to], ["Just before", r.just_before], ["Wants", r.wants]])),
        h("form", { class: "revise", onsubmit: (e) => {
          e.preventDefault();
          const moved = scene && situation.value.trim() !== r.situation.trim() ? situation.value.trim() : "";
          if (!request.value.trim() && !moved) { error.textContent = "Say what you'd like to change."; return request.focus(); }
          send({ parent_id: draft.id, request: request.value, situation: moved }, error, go);
        } },
          scene ? [h("label", { for: "situation" }, "The situation"), h("p", { class: "hint" }, "Edit this to change what is going on."), situation] : null,
          h("label", { for: "request" }, "What would you change?"),
          h("p", { class: "hint" }, "Type it, pick from these, or press Change beside a line."),
          h("div", { class: "chips" }, kind.changes.map((what) => h("button", { type: "button", onclick: () => add(`${what}.`) }, what))),
          request, error, h("div", { class: "actions" }, go)),
        sources.length ? h("details", { class: "more" }, h("summary", {}, `Looked up online (${sources.length})`),
          h("ul", {}, sources.map((s) => h("li", {}, h("a", { href: s.url, target: "_blank", rel: "noopener noreferrer" }, s.title))))) : null,
        piece.reference.lookup_failed ? h("p", { class: "muted" }, "The online lookup didn't work this time, so this was written without it.") : null)));
  }

  /** While a draft is being read, add the others as they arrive without touching what is on the page. */
  async function follow() {
    if (polling) return;
    polling = true;
    while (page === state.visit && running().some((d) => !d.parent_id)) {
      await wait(2000);
      if (page !== state.visit) break;
      try {
        await refresh();
      } catch {
        continue; // the next round tries again
      }
      drawLater();
    }
    polling = false;
  }

  function markNotes(text, notes) {
    const parts = [];
    let from = 0;
    const found = notes.map((n) => ({ ...n, start: n.quote ? text.indexOf(n.quote) : -1 })).filter((n) => n.start >= 0);
    for (const n of found.sort((a, b) => a.start - b.start)) {
      if (n.start < from) continue;
      parts.push(text.slice(from, n.start), popsOut(h("mark", { "data-kind": n.kind }, n.quote), n.kind, () => [
        h("h3", {}, KINDS[n.kind]), h("p", {}, n.comment)]));
      from = n.start + n.quote.length;
    }
    return [...parts, h("span", {}, text.slice(from))];
  }
}
