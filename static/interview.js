/** Character interview: the app asks, you answer as the character, and the story becomes yours. */

import { LANGUAGES, api, askToDelete, chips, copyText, h, paragraphs, plural, readyForClaude, state, wait, watch } from "./ui.js";

const main = document.getElementById("main");
const STAGES = ["Taking in what you said", "Choosing the next question", "Finding ways in, if you need them"];
const STORY_STAGES = ["Reading your answers", "Putting your story in order", "Finding what to carry into the scene", "Noting what's still open"];
const WAYS = [["see", "See it"], ["what_if", "What if"], ["do", "Do it"]];
const SKIPPED = { smaller: "You asked for something smaller.", later: "Left for later." };

/** What you've typed stays on this device until it is sent, so closing the page loses nothing. */
const draft = {
  key: (id) => `interview-answer:${id}`,
  read(id) { try { return localStorage.getItem(this.key(id)) ?? ""; } catch { return ""; } },
  save(id, text) { try { text ? localStorage.setItem(this.key(id), text) : localStorage.removeItem(this.key(id)); } catch { /* private window */ } },
};

export async function interviewPage(page, id) {
  const about = await api(`/breakdowns/${id}/interview`);
  if (page !== state.visit) return;
  const role = about.role;
  document.title = `Interview: ${role} | Co-actor`;
  const button = (text, onclick, kind = "quiet") => h("button", { type: "button", class: kind, onclick }, text);
  const back = () => h("a", { class: "button quiet", href: `#/script/${about.script.id}` }, "Back to the script");
  let talk = about.interview;

  const again = async () => { talk = await api(`/interviews/${talk.id}`); };
  const answered = () => talk.questions.filter((q) => q.outcome === "answered");

  if (!talk) introduce();
  else if (talk.status === "running") gathering();
  else ask();

  /* ----- Before it starts ----- */

  function introduce() {
    let language = about.language;
    const error = h("p", { class: "error", role: "alert" });
    const go = button("Start the interview", async () => {
      error.textContent = "";
      if (!(await readyForClaude())) return;
      go.disabled = true;
      try {
        talk = await api(`/breakdowns/${id}/interview`, { method: "POST", json: { language } });
        if (page === state.visit) ask();
      } catch (exc) {
        error.textContent = exc.message;
        go.disabled = false;
      }
    }, "primary");
    main.replaceChildren(h("div", { class: "home partner" }, h("h1", {}, `Meet ${role}`),
      h("p", { class: "lead" }, `You'll be asked questions as ${role}. Answer as ${role}: say "I", not "he" or "she".`),
      h("ul", { class: "advice" },
        h("li", {}, h("b", {}, "If you don't know, make it up"), "That is the work. Whatever you imagine becomes true, as long as it fits the script."),
        h("li", {}, h("b", {}, "If nothing comes, ask for a way in"), "You'll get something to see, to try or to do. You won't be given an answer, because the story has to be yours."),
        h("li", {}, h("b", {}, "Take your time"), "It can go on as long as you like, over many days. Every answer is saved.")),
      h("form", { class: "setup brief", onsubmit: (e) => e.preventDefault() },
        h("fieldset", {}, h("legend", {}, "Language for the questions"),
          chips(Object.entries(LANGUAGES), (l) => { language = l; }, { selected: language, label: "Language for the questions" }),
          h("p", { class: "hint" }, "You can answer in any language, or a mix.")),
        error, h("div", { class: "actions" }, go, back()))));
  }

  /* ----- The interview ----- */

  function ask() {
    const now = talk.questions.find((q) => !q.outcome);
    const chair = h("section", { class: "chair", "aria-label": "Interview" });
    main.replaceChildren(h("div", { class: "stage-page" },
      h("div", { class: "interview-top" },
        h("p", {}, h("b", {}, role), h("span", { class: "muted" }, about.script.title)),
        button("Step out", stepOut)),
      h("div", { class: "duo" }, chair, aside(now))));
    if (!now) draw(null);
    else if (now.status === "running") listen(now.id);
    else draw(now);

    function listen(questionId) {
      watch(`/questions/${questionId}`, STAGES, page, chair, answered().length ? "Listening" : "Thinking of where to start", async (row) => {
        if (row.status === "done") await again().catch(() => { talk.questions = [...talk.questions.filter((q) => q.id !== row.id), row]; });
        else talk.questions = [...talk.questions.filter((q) => q.id !== row.id), row];
        if (page === state.visit) ask();
      }, (row) => {
        if (!row.result) return false;
        draw(row); // the question is here; the ways in follow while you think
        return true;
      });
    }

    function draw(q) {
      if (!q || q.status === "failed") {
        const error = h("p", { class: "error", role: "alert" }, q?.error ?? "");
        return chair.replaceChildren(h("h2", {}, "The next question didn't come"), h("p", {}, "Your answers are safe."), error,
          h("div", { class: "actions" }, button("Try again", () => another(null, error), "primary")));
      }
      const r = q.result;
      const error = h("p", { class: "error", role: "alert" });
      const box = h("textarea", { id: "answer", rows: "6", maxlength: "20000", placeholder: "", oninput: () => { draft.save(q.id, box.value); grow(box); },
        onkeydown: (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); send("answered"); } } });
      box.value = draft.read(q.id);
      const ways = h("div", { class: "ways-in", role: "status" });
      let shown = 0;
      const stuck = button("I don't know yet", () => {
        const [key, name] = WAYS[shown];
        ways.append(h("div", {}, h("b", {}, name), h("p", {}, r.ways_in[key])));
        ways.lastChild.scrollIntoView({ block: "nearest" });
        shown += 1;
        if (shown < WAYS.length) stuck.textContent = "Another way in";
        else stuck.replaceWith(smaller);
      });
      const smaller = button("Ask me something smaller", () => send("smaller"));
      const reply = button("Answer", () => send("answered"), "primary");
      const buttons = [reply, stuck, smaller, button("Leave it for later", () => send("later"))];
      if (q.status === "running") arrive();

      /** Wait for the ways in. What's being typed is left alone. */
      async function arrive() {
        buttons.forEach((b) => { b.disabled = true; });
        for (let row = q; row.status === "running";) {
          await wait(700);
          if (page !== state.visit || !box.isConnected) return;
          row = await api(`/questions/${q.id}`).catch(() => row);
          if (row.status === "running") continue;
          if (row.status === "failed") return draw(row);
          Object.assign(q, row);
          Object.assign(r, row.result);
          talk.questions = [...talk.questions.filter((x) => x.id !== q.id), q];
        }
        [...buttons, ...main.querySelectorAll(".areas button")].forEach((b) => { b.disabled = false; });
      }

      async function send(outcome) {
        error.textContent = "";
        if (outcome === "answered" && !box.value.trim()) {
          error.textContent = "Write your answer first. If nothing comes, press “I don't know yet”.";
          return box.focus();
        }
        buttons.forEach((b) => { b.disabled = true; });
        try {
          const { id: next } = await api(`/questions/${q.id}/answer`, { method: "POST", json: { answer: outcome === "answered" ? box.value : "", outcome } });
          Object.assign(q, { outcome, answer: outcome === "answered" ? box.value.trim() : "" });
          draft.save(q.id, "");
          talk.questions.push({ id: next, status: "running", outcome: "", answer: "" });
          if (page !== state.visit) return;
          window.scrollTo(0, 0);
          ask();
        } catch (exc) {
          error.textContent = exc.message;
          buttons.forEach((b) => { b.disabled = false; });
        }
      }

      chair.replaceChildren(...[
        r.aside && h("p", { class: "aside-note" }, h("b", {}, "To you, not to the character: "), r.aside),
        r.heard && h("p", { class: "heard" }, r.heard),
        r.quote && h("p", { class: "quote" }, r.quote),
        h("h2", { class: "asked", id: "asked" }, r.question),
        ways,
        h("label", { class: "sr", for: "answer" }, `Your answer, as ${role}`), box,
        h("p", { class: "hint" }, "You can speak your answer too: use the microphone key on your keyboard."),
        error,
        h("div", { class: "actions" }, buttons[0], buttons[1], buttons[3]),
        h("details", { class: "more" }, h("summary", {}, "Why this question?"), h("p", {}, r.why)),
      ].filter(Boolean));
      grow(box);
      if (matchMedia("(min-width: 56.01rem)").matches) box.focus({ preventScroll: true }); // on a phone the keyboard would cover the question
    }
  }

  /** Change the subject, or ask again after a problem. */
  async function another(area, error) {
    error.textContent = "";
    if (!(await readyForClaude())) return;
    try {
      const { id: next } = await api(`/interviews/${talk.id}/questions`, { method: "POST", json: { about: area } });
      talk.questions = [...talk.questions.filter((q) => q.outcome), { id: next, status: "running", outcome: "", answer: "" }];
      if (page !== state.visit) return;
      window.scrollTo(0, 0);
      ask();
    } catch (exc) {
      error.textContent = exc.message;
    }
  }

  /** Beside the question: where you've been, and everything you've said. */
  function aside(now) {
    const error = h("p", { class: "error", role: "alert" });
    const count = (key) => answered().filter((q) => q.result.area === key).length;
    const areas = Object.entries(about.areas).map(([key, name]) => h("li", {}, h("button", {
      type: "button", disabled: now?.status === "running", "aria-label": `${name}: ${plural(count(key), "answer")}. Ask me about this`, onclick: () => {
        if (document.getElementById("answer")?.value.trim()) error.textContent = "You've started an answer. Send it or clear it first, so it isn't lost.";
        else another(key, error);
      },
    }, h("span", {}, name), h("span", { class: count(key) ? "tally" : "tally none" }, count(key) ? String(count(key)) : ""))));
    return h("aside", {}, h("h3", {}, "Ask me about"), h("ul", { class: "areas" }, areas), error, said());
  }

  function said() {
    const past = talk.questions.filter((q) => q.outcome).reverse();
    if (!past.length) return null;
    return h("details", { class: "more said" }, h("summary", {}, `What you've said (${answered().length})`), past.map(exchange));
  }

  /** One question and its answer, which can be changed. */
  function exchange(q) {
    const el = h("div", { class: "exchange" });
    const show = () => el.replaceChildren(h("p", { class: "muted" }, q.result.question),
      ...(q.answer ? paragraphs(q.answer) : [h("p", { class: "muted" }, SKIPPED[q.outcome])]), button(q.answer ? "Change" : "Answer it now", edit));
    const edit = () => {
      const error = h("p", { class: "error", role: "alert" });
      const box = h("textarea", { rows: "4", maxlength: "20000", "aria-label": q.result.question, oninput: () => grow(box) });
      box.value = q.answer;
      const save = button("Save", async () => {
        error.textContent = "";
        if (!box.value.trim()) { error.textContent = "Write your answer first."; return; }
        try {
          await api(`/questions/${q.id}/answer`, { method: "PUT", json: { answer: box.value } });
          Object.assign(q, { answer: box.value.trim(), outcome: "answered" });
          show();
        } catch (exc) { error.textContent = exc.message; }
      }, "primary");
      el.replaceChildren(h("p", { class: "muted" }, q.result.question), box, error, h("div", { class: "actions" }, save, button("Cancel", show)));
      grow(box);
      box.focus();
    };
    show();
    return el;
  }

  /* ----- Out of the interview ----- */

  function stepOut() {
    window.scrollTo(0, 0);
    const n = answered().length;
    const newer = talk.result ? n - talk.result.answers : 0;
    const error = h("p", { class: "error", role: "alert" }, talk.status === "failed" ? talk.error : "");
    const gather = button(talk.result ? "Put my story together again" : "Put my story together", async () => {
      error.textContent = "";
      if (!(await readyForClaude())) return;
      gather.disabled = true;
      try {
        await api(`/interviews/${talk.id}/story`, { method: "POST" });
        gathering();
      } catch (exc) {
        error.textContent = exc.message;
        gather.disabled = false;
      }
    }, talk.result ? "quiet" : "primary");
    const carryOn = button("Carry on with the interview", () => { window.scrollTo(0, 0); ask(); }, talk.result || !n ? "primary" : "quiet");
    main.replaceChildren(h("div", { class: "home partner" },
      h("h1", {}, talk.result ? `${role}'s story` : "Step out"),
      h("p", { class: "lead" }, `Leave ${role} in the chair. Stand up, shake out your hands, say your own name, and look at the room you're really in.`),
      talk.result ? story(talk.result) : h("p", {}, n ? `You've given ${plural(n, "answer")}. They can be put together as ${role}'s own story, using only what you made up, with moments to carry into the scene.` : "You haven't answered anything yet."),
      newer > 0 ? h("p", {}, `You've given ${plural(newer, "more answer")} since this was put together.`) : null,
      error,
      h("div", { class: "actions" }, talk.result ? [carryOn, gather] : [n ? gather : null, carryOn], back()),
      said(),
      h("div", { class: "start-over" }, button("Delete this interview", () => askToDelete(`Interview with ${role}`,
        `This deletes ${plural(n, "answer")} and the story made from them. You can't undo it.`, `/interviews/${talk.id}`, () => { if (page === state.visit) { talk = null; introduce(); } })))));
  }

  function gathering() {
    const box = h("div", { class: "home partner" });
    main.replaceChildren(box);
    watch(`/interviews/${talk.id}`, STORY_STAGES, page, box, "Putting your story together", (row) => { talk = row; stepOut(); });
  }

  function story(r) {
    const copied = h("span", { class: "muted", role: "status" });
    return h("div", { class: "my-story" },
      h("div", { class: "voice" }, paragraphs(r.story)),
      h("p", { class: "actions" }, button("Copy my story", async () => {
        try { await copyText(r.story); copied.textContent = "Copied"; } catch { copied.textContent = "Couldn't copy. Select the text instead."; }
      }), copied),
      r.carry.length ? h("section", { class: "part" }, h("h2", {}, "Carry into the scene"), h("ul", { class: "advice carry" }, r.carry.map((k) => h("li", {},
        h("b", {}, k.words), h("p", { class: "quote" }, k.moment), h("p", {}, k.use))))) : null,
      r.still_open.length ? h("section", { class: "part" }, h("h2", {}, "Still open"), h("ul", { class: "advice" }, r.still_open.map((q) => h("li", {}, q)))) : null);
  }
}

/** Let the box grow with a long answer. */
function grow(box) {
  box.style.height = "auto";
  if (box.scrollHeight) box.style.height = `${box.scrollHeight + 2}px`;
}
