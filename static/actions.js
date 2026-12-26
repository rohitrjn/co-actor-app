/** Actioning: choose what you do to the other person with each thought, then put it in the body, then let it go. */

import { api, askToDelete, chips, h, plural, readyForClaude, state, wait, watch } from "./ui.js";
import { VERBS, isState } from "./verbs.js";

const main = document.getElementById("main");
const LINE_STAGES = ["Reading the script", "Finding who speaks", "Learning the lines"];
const VERDICTS = { plays: "It plays", sharpen: "Make it sharper", not_yet: "Not an action yet" };
const ROUNDS = [
  ["say", "Say the verb", "Say the verb out loud, then the line. Let the verb change your body before the words come."],
  ["think", "Only think it", "The verbs are faint now. Say only the line, but still do the action. If it fails on them, let the next one come from that."],
  ["go", "Let it go", "The verbs are gone. Watch the other person and answer what they really do. If something new happens, follow it."],
];

export async function actionsPage(page, id) {
  const sheet = await api(`/breakdowns/${id}/actions`);
  if (page !== state.visit) return;
  document.title = `Actions: ${sheet.role} | Co-actor`;
  const button = (text, onclick, kind = "quiet") => h("button", { type: "button", class: kind, onclick }, text);
  const back = () => h("a", { class: "button quiet", href: `#/script/${sheet.script.id}` }, "Back to the script");
  const hindi = sheet.language !== "english";
  const spelling = { hinglish: 0, hindi: 1, english: 2 }[sheet.language];
  let row = sheet.actions;
  let at = 0;
  let reviewing = false;
  let saving = Promise.resolve();
  let timer;
  let problem = null; // where a failed save is shown

  /** "Sudha ko taalna", or "I put off SUDHA". */
  const said = (verb, to) => (hindi ? `${to || "usko"} ko ${verb}`.replace("usko ko", "usko") : `I ${verb} ${to || "them"}`);
  const note = (t) => { const n = row.result?.notes[t.id]; return n?.verb === t.verb ? n : null; };
  const chosen = () => row.thoughts.filter((t) => t.verb);

  if (!sheet.cues) needLines();
  else if (!row) introduce();
  else {
    at = Math.max(0, row.thoughts.findIndex((t) => !t.verb));
    work();
    if (row.status === "running") follow();
  }

  /* ----- Before you start ----- */

  /** A PDF's lines have to be listed once. The scene partner needs the same list, so it is shared. */
  function needLines() {
    const box = h("div", { class: "home partner" });
    main.replaceChildren(box);
    draw();
    function draw(problem = "") {
      const error = h("p", { class: "error", role: "alert" }, problem);
      const go = button("Read the lines", async () => {
        error.textContent = "";
        if (!(await readyForClaude())) return;
        go.disabled = true;
        try {
          const { id: partner } = await api(`/scripts/${sheet.script.id}/partner`, { method: "POST" });
          watch(`/partners/${partner}`, LINE_STAGES, page, box, "Reading the lines", (done) => (done.status === "done" ? actionsPage(page, id) : draw(done.error)));
        } catch (exc) {
          error.textContent = exc.message;
          go.disabled = false;
        }
      }, "primary");
      box.replaceChildren(h("h1", {}, "Find your actions"), h("p", { class: "lead" }, "This script is a PDF, so its lines have to be read out of it first."),
        h("p", {}, "It happens once and is then saved."), error, h("div", { class: "actions" }, go, back()));
    }
  }

  function introduce() {
    let speaker = sheet.speaker;
    const want = h("textarea", { id: "want", rows: "2", maxlength: "1000" });
    const error = h("p", { class: "error", role: "alert" });
    const go = h("button", { type: "submit", class: "primary" }, "Start");
    main.replaceChildren(h("div", { class: "home partner" }, h("h1", {}, "Find your actions"),
      h("p", { class: "lead" }, "What are you doing to the other person with each thing you say? Choose one verb for each thought."),
      h("ul", { class: "advice" },
        h("li", {}, h("b", {}, "It's something you do to them"), hindi ? "It has to fit “usko ___”: manana, chidhana, bachana. Not a feeling, like being sad." : "It has to fit “I ___ you”: coax, tease, protect. Not a feeling, like being sad."),
        h("li", {}, h("b", {}, "It's a try, and it can fail"), "When it doesn't work on them, you try something else. That is what moves the scene."),
        h("li", {}, h("b", {}, "There's no right verb"), "You choose. The coach never gives you one. It asks about yours.")),
      h("form", { class: "setup brief", onsubmit: async (e) => {
        e.preventDefault();
        error.textContent = "";
        if (!speaker) { error.textContent = "Choose which part is yours."; return; }
        go.disabled = true;
        try {
          row = await api(`/breakdowns/${id}/actions`, { method: "POST", json: { speaker, want: want.value } });
          if (page === state.visit) { window.scrollTo(0, 0); work(); }
        } catch (exc) { error.textContent = exc.message; go.disabled = false; }
      } },
        sheet.speaker ? null : h("fieldset", {}, h("legend", {}, "Which part is yours?"), chips(sheet.speakers.map((s) => [s, s]), (s) => { speaker = s; }, { label: "Your part" })),
        h("div", {}, h("label", { for: "want" }, "What do you want from them in this scene?"), want,
          h("p", { class: "hint" }, "In your own words. Every verb is a way of getting this. You can change it later.")),
        error, h("div", { class: "actions" }, go, back()))));
  }

  /* ----- Saving ----- */

  const soon = () => { clearTimeout(timer); timer = setTimeout(save, 700); };
  /** One save at a time, always with the newest version. */
  function save() {
    saving = saving.then(async () => {
      try {
        await api(`/actions/${row.id}`, { method: "PUT", json: { want: row.want, thoughts: row.thoughts } });
        if (problem) problem.textContent = "";
      } catch (exc) {
        if (problem) problem.textContent = `Not saved. ${exc.message}`;
      }
    });
    return saving;
  }

  /* ----- One thought at a time ----- */

  function work() {
    const chair = h("section", { class: "chair", "aria-label": "This thought" });
    const side = h("aside");
    problem = h("p", { class: "error", role: "alert" });
    const want = h("textarea", { id: "want", rows: "2", maxlength: "1000", oninput: () => { row.want = want.value; soon(); } });
    want.value = row.want;
    const board = h("div");
    side.append(h("label", { for: "want" }, "What you want"), want, problem, board);
    let showNote = () => {};
    main.replaceChildren(h("div", { class: "stage-page" },
      h("div", { class: "interview-top" }, h("p", {}, h("b", {}, row.speaker), h("span", { class: "muted" }, sheet.script.title)),
        button("Play them", () => score("say"), "rehearse")),
      h("div", { class: "duo" }, chair, side)));
    draw();

    function go(to, focus = true) {
      at = Math.max(0, Math.min(row.thoughts.length - 1, to));
      draw(focus);
      if (chair.getBoundingClientRect().top < 0) window.scrollTo(0, 0);
    }

    function draw(focus = true) {
      const t = row.thoughts[at];
      const cue = sheet.cues[t.line];
      const others = sheet.speakers.filter((s) => s !== row.speaker);
      const beat = cue.at ? sheet.beats.filter((b) => b.at <= cue.at).at(-1) : null;
      const verb = h("input", { type: "text", id: "verb", maxlength: "80", autocomplete: "off", autocapitalize: "none", spellcheck: false,
        oninput: () => { t.verb = verb.value.trim(); live(); find(); soon(); },
        onchange: () => { save(); drawSide(); },
        onkeydown: (e) => { if (e.key === "Enter") { e.preventDefault(); next(); } } });
      verb.value = t.verb;
      const sentence = h("p", { class: "try-verb", role: "status" });
      const coach = h("div");
      const live = () => {
        sentence.replaceChildren(...(!t.verb ? [] : isState(t.verb)
          ? [h("span", { class: "error" }, "That's a state you're in, not something you do to them. What does it make you do to them?")]
          : [h("b", {}, said(t.verb, t.to)), " Can you do that to them with these words?"]));
        const n = note(t);
        coach.replaceChildren(...(n ? [h("div", { class: `coach ${n.verdict}` }, h("b", {}, VERDICTS[n.verdict]), h("p", {}, n.note),
          n.question ? h("p", {}, n.question) : null, n.body ? h("p", {}, h("b", {}, "In the body: "), n.body) : null)] : []));
      };
      const next = () => { t.verb = verb.value.trim(); save(); if (at + 1 < row.thoughts.length) go(at + 1); else { draw(false); side.scrollIntoView({ block: "nearest" }); } };

      const bank = h("div", { class: "bank" });
      const pick = (word) => { verb.value = t.verb = word; live(); find(""); save(); drawSide(); verb.scrollIntoView({ block: "nearest" }); };
      /** Typing narrows the list; an empty box, or a finished verb, shows all of it. */
      const find = (typed = verb.value.trim().toLowerCase()) => {
        const all = VERBS.map(([name, words]) => [name, words.filter((w) => !typed || w.some((x) => x.toLowerCase().includes(typed)))]).filter(([, words]) => words.length);
        const shown = typed && all.length ? all : VERBS;
        bank.replaceChildren(...shown.map(([name, words]) => h("section", {}, h("h4", {}, name), h("div", { class: "chips" }, words.map((w) =>
          h("button", { type: "button", "aria-pressed": String(w[spelling] === t.verb), onclick: () => pick(w[spelling]) }, w[spelling], hindi ? h("span", { class: "muted" }, ` ${w[2]}`) : null))))));
      };
      const list = h("details", { class: "more", open: at === 0 && !chosen().length }, h("summary", {}, "Look through verbs"), bank);

      const line = h("p", { class: "my-line" }, row.thoughts.filter((x) => x.line === t.line).map((x) =>
        x === t ? h("mark", { class: "this" }, x.text) : h("button", { type: "button", class: "other", onclick: () => go(row.thoughts.indexOf(x)) }, x.text)).flatMap((el, i) => (i ? [" ", el] : [el])));
      const divide = button("Divide it differently", () => split(t.line, line, divide));

      chair.replaceChildren(...[
        h("p", { class: "muted" }, `${at + 1} of ${row.thoughts.length}`, beat ? ` · ${beat.title}` : ""),
        h("div", { class: "before" }, before(t.line).map((c) => h("p", { class: c.kind }, c.kind === "speech" ? h("b", {}, c.speaker) : null, c.text))),
        line,
        cue.text.trim().split(/\s+/).length > 1 ? divide : null,
        others.length > 1 ? h("div", { class: "to" }, h("span", { id: "to-label" }, "You're saying it to"), chips(others.map((o) => [o, o]), (o) => { t.to = o; save(); draw(false); }, { selected: t.to, label: "You're saying it to" })) : null,
        h("label", { for: "verb", class: "asked" }, hindi ? `${t.to || "Usko"}${t.to ? " ko" : ""} …` : `I … ${t.to || "them"}`),
        verb, sentence, coach,
        h("div", { class: "actions" }, button(at + 1 < row.thoughts.length ? "Next thought" : "Done", next, "primary"), at ? button("Back", () => { save(); go(at - 1); }) : null),
        h("details", { class: "more" }, h("summary", {}, "I can't find it"), h("ul", {},
          h("li", {}, "What did the last thing you heard do to you?"), h("li", {}, `What do you hope to see on ${t.to ? `${t.to}'s` : "their"} face when you've said it?`),
          h("li", {}, `If you had no words, what would your hands do to ${t.to || "them"}?`), h("li", {}, "Say the line and really try it on someone. What were you doing to them?"))),
        list,
      ].filter(Boolean));
      live();
      showNote = live;
      find("");
      if (focus && matchMedia("(min-width: 56.01rem)").matches) verb.focus({ preventScroll: true });
      drawSide();
    }

    /** The last two things that happened before your line. */
    function before(line) {
      return sheet.cues.slice(Math.max(0, line - 2), line);
    }

    /** Tap between two words to start or end a thought there. */
    function split(line, el, divide) {
      const mine = row.thoughts.filter((x) => x.line === line);
      const words = mine.flatMap((x) => x.text.trim().split(/\s+/));
      const cuts = new Set();
      mine.reduce((n, x) => { const end = n + x.text.trim().split(/\s+/).length; if (end < words.length) cuts.add(end); return end; }, 0);
      const gaps = words.map((word, i) => [word, i ? h("button", { type: "button", class: "cut", "aria-pressed": String(cuts.has(i)), "aria-label": `Divide before ${word}`, onclick: (e) => {
        cuts.has(i) ? cuts.delete(i) : cuts.add(i);
        e.currentTarget.setAttribute("aria-pressed", String(cuts.has(i)));
      } }) : null]);
      el.replaceChildren(...gaps.flatMap(([word, gap]) => (gap ? [gap, word] : [word])));
      const done = button("Done dividing", async () => {
        const edges = [0, ...[...cuts].sort((a, b) => a - b), words.length];
        const pieces = edges.slice(0, -1).map((from, i) => words.slice(from, edges[i + 1]).join(" "));
        // A thought that kept its words keeps its verb.
        const now = pieces.map((text) => mine.find((x) => x.text.trim().split(/\s+/).join(" ") === text) ?? { id: Math.random().toString(16).slice(2, 10).padEnd(8, "0"), line, text, to: mine[0].to, verb: "" });
        const first = row.thoughts.indexOf(mine[0]);
        row.thoughts.splice(first, mine.length, ...now);
        save();
        go(first);
      }, "primary");
      divide.replaceWith(h("div", {}, h("p", { class: "hint" }, "Tap between two words where a new thought starts. It's a new thought when you change what you're after, or how you go after it."), done));
      [...el.querySelectorAll(".cut")][0]?.focus();
    }

    /** Every thought with its verb, and the coach. */
    function drawSide() {
      const error = h("p", { class: "error", role: "alert" }, row.status === "failed" ? row.error : "");
      const fresh = chosen().filter((t) => !note(t)).length;
      const ask = button(reviewing ? "The coach is looking" : row.result ? "Show the coach what's new" : "Show the coach my verbs", async () => {
        error.textContent = "";
        if (!(await readyForClaude())) return;
        ask.disabled = true;
        try {
          await save();
          await api(`/actions/${row.id}/review`, { method: "POST" });
          follow();
        } catch (exc) { error.textContent = exc.message; ask.disabled = false; }
      });
      ask.disabled = reviewing || !fresh;
      const reverse = row.thoughts.find((t) => t.id === row.result?.opposite?.id);
      const scrolled = board.querySelector(".verbs")?.scrollTop ?? 0;
      const list = h("ol", { class: "areas verbs" }, row.thoughts.map((t, i) => h("li", {}, h("button", { type: "button", "aria-current": i === at ? "true" : null, onclick: () => go(i) },
          h("span", {}, t.text), t.verb ? h("span", { class: `tally ${note(t)?.verdict ?? ""}` }, t.verb) : null))));
      board.replaceChildren(...[
        h("h3", {}, "Your actions"), list, ask, error,
        row.result ? h("div", { class: "pattern" }, h("h3", {}, "How they move"), h("p", {}, row.result.pattern),
          reverse ? [h("h3", {}, "Play the opposite"), h("p", { class: "quote" }, reverse.text), h("p", {}, row.result.opposite.how)] : null) : null,
        button("Start over", () => askToDelete(`Actions for ${row.speaker}`, `This deletes ${plural(chosen().length, "verb")} and the coach's notes. You can't undo it.`, `/actions/${row.id}`, () => {
          if (page === state.visit) { row = null; introduce(); }
        })),
      ].flat().filter(Boolean));
      // Keep the thought you're on in sight without moving the page.
      const here = list.children[at];
      list.scrollTop = scrolled;
      if (here.offsetTop < scrolled || here.offsetTop + here.offsetHeight > scrolled + list.clientHeight) list.scrollTop = here.offsetTop - list.clientHeight / 3;
    }
    /** New notes arrive under the thought you're on, without touching what you're typing. */
    work.redraw = () => { if (side.isConnected) { drawSide(); showNote(); } };
  }

  /** Wait for the coach while you carry on working. */
  async function follow() {
    if (reviewing) return;
    reviewing = true;
    row.status = "running";
    work.redraw?.();
    while (row.status === "running") {
      await wait(1000);
      if (page !== state.visit) return;
      const now = await api(`/actions/${row.id}`).catch(() => null);
      if (now && now.status !== "running") Object.assign(row, { status: now.status, error: now.error, result: now.result });
    }
    reviewing = false;
    work.redraw?.();
  }

  /* ----- Playing them ----- */

  function score(round) {
    const how = h("p", { class: "lead", role: "status" });
    const lines = h("div", { class: "score" }, sheet.cues.map((c, i) => {
      const mine = row.thoughts.filter((t) => t.line === i);
      if (!mine.length) return h("p", { class: c.kind }, c.kind === "speech" ? h("b", {}, c.speaker) : null, c.text);
      return h("div", { class: "mine" }, h("b", {}, "You"), mine.map((t) => h("p", {}, h("span", { class: "verb" }, t.verb || "…"), h("span", {}, t.text))));
    }));
    const show = (key) => { lines.dataset.round = key; how.textContent = ROUNDS.find(([k]) => k === key)[2]; };
    show(round);
    window.scrollTo(0, 0);
    main.replaceChildren(h("div", { class: "home partner" }, h("h1", {}, "Play them"),
      chips(ROUNDS.map(([key, name]) => [key, name]), show, { selected: round, label: "Round" }), how, lines,
      h("div", { class: "actions" }, button("Back to the verbs", () => { window.scrollTo(0, 0); work(); }, "primary"),
        h("a", { class: "button quiet", href: `#/script/${sheet.script.id}/partner` }, "Rehearse with a scene partner"), back())));
  }
}
