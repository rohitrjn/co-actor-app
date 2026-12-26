/** Scene partner: reads the other parts aloud, moves the script up, and hides your lines a little more each time. */

import { api, chips, h, plural, readyForClaude, state, watch } from "./ui.js";

const main = document.getElementById("main");
const STAGES = ["Reading the script", "Finding who speaks", "Learning the lines"];
const LEVELS = [[0, "Show them"], [1, "Hide some words"], [2, "First letters only"], [3, "Hide them"]];
const SPEEDS = [[0.8, "Slow"], [1, "Normal"], [1.2, "Fast"]];
const WORDS_PER_SECOND = 2.2;

const count = (text) => text.trim().split(/\s+/).length;
const seconds = (text) => count(text) / WORDS_PER_SECOND;
const synth = window.speechSynthesis;

/* ---------- Voices ---------- */

/** Voices load a moment after the page does. */
async function voicesFor(language) {
  if (!synth) return [];
  if (!synth.getVoices().length) {
    await new Promise((done) => {
      synth.addEventListener("voiceschanged", done, { once: true });
      setTimeout(done, 1200);
    });
  }
  const all = synth.getVoices().map((voice) => ({ voice, lang: voice.lang.replace("_", "-").toLowerCase() }));
  const inOrder = (test) => all.filter((v) => test(v.lang)).sort((a, b) => b.voice.localService - a.voice.localService).map((v) => v.voice);
  const indian = inOrder((lang) => lang === "en-in");
  // Without a Hindi voice, an Indian English one reads the lines as they are written.
  return language === "hi" ? [...inOrder((lang) => lang.startsWith("hi")), ...indian] : [...indian, ...inOrder((lang) => /^en-(gb|us)/.test(lang))];
}

/** Most devices have one Hindi voice, so people are told apart by how high or low it is. */
function pitches(people) {
  const base = { woman: 1.1, man: 0.7, child: 1.5, unclear: 0.95 };
  const used = {};
  return Object.fromEntries(people.map((p) => {
    const nth = used[p.sounds] = (used[p.sounds] ?? -1) + 1;
    return [p.name, base[p.sounds] + [0, 0.18, -0.15][nth % 3]];
  }));
}

/* ---------- Listening ---------- */

/** Hears when you start and stop speaking. Only loudness is measured: nothing is recorded or sent anywhere.
    `pace` is how much of the expected time you really spend speaking. It is learned as you go. */
async function openEar(pace = 0.7) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: false } });
  const context = new AudioContext();
  await context.resume();
  const meter = context.createAnalyser();
  meter.fftSize = 2048;
  context.createMediaStreamSource(stream).connect(meter);
  const wave = new Float32Array(meter.fftSize);
  const every = 50;
  const recent = []; // the last six seconds
  let onsound = null;
  const timer = setInterval(() => {
    meter.getFloatTimeDomainData(wave);
    const now = Math.sqrt(wave.reduce((sum, x) => sum + x * x, 0) / wave.length);
    recent.push(now);
    if (recent.length > 120) recent.shift();
    // Speech always has small gaps, so the quietest moments show how loud the room itself is.
    const room = [...recent].sort((a, b) => a - b)[Math.floor(recent.length * 0.1)];
    onsound?.(now > Math.max(0.006, room * 2));
  }, every);
  return {
    get pace() { return pace; },
    /** A line ended too early: allow longer ones from now on. */
    slower() { pace = Math.min(1.6, pace * 1.35); },
    /** Calls `done` once `text` has been spoken, and `onchange` with "speaking", "waiting" or "nothing". Returns a way to stop. */
    hear(text, done, onchange) {
      const expected = seconds(text) * 1000;
      let spoken = 0;
      let quiet = 0;
      let waited = 0;
      onsound = (speaking) => {
        waited += every;
        if (waited <= 250) return; // the end of your partner's voice
        if (speaking) { spoken += every; quiet = 0; } else quiet += every;
        onchange(speaking ? "speaking" : spoken < 150 && waited > 9000 ? "nothing" : "waiting");
        if (spoken < 150) return; // a cough or a cup, not a line
        // The nearer you are to the end of the line, the shorter the silence that ends it. A pause in the middle is acting.
        const part = count(text) <= 3 ? 1 : spoken / (expected * pace);
        if (quiet < (part > 0.8 ? 900 : part > 0.5 ? 1700 : 3000)) return;
        if (count(text) > 3) pace = Math.min(1.6, Math.max(0.4, pace * 0.7 + (spoken / expected) * 0.3));
        onsound = null;
        done();
      };
      return () => { onsound = null; };
    },
    close() {
      clearInterval(timer);
      stream.getTracks().forEach((track) => track.stop());
      context.close();
    },
  };
}

/* ---------- Hiding your lines ---------- */

const letters = new Intl.Segmenter(undefined, { granularity: "grapheme" }); // so a Hindi letter keeps its matra

function masked(text, level) {
  if (level === 0) return [text];
  if (level === 3) return [h("span", { class: "blank" }, "Your line")];
  return text.split(/(\s+)/).map((word, i) => {
    if (!word.trim()) return word;
    if (level === 1) return (i / 2 * 7 + 3) % 5 < 2 ? h("span", { class: "gap" }, word) : word;
    const first = [...letters.segment(word)].findIndex((x) => /[\p{L}\p{N}]/u.test(x.segment)) + 1;
    const parts = [...letters.segment(word)].map((x) => x.segment);
    return [parts.slice(0, first || 1).join(""), h("span", { class: "gap" }, parts.slice(first || 1).join(""))];
  }).flat();
}

/* ---------- The page ---------- */

export async function partnerPage(page, id) {
  const [script, saved] = await Promise.all([api(`/scripts/${id}`), api(`/scripts/${id}/partner`)]);
  if (page !== state.visit) return;
  document.title = `Scene partner: ${script.title} | Co-actor`;
  const box = h("div", { class: "home partner" });
  main.replaceChildren(box);

  const remembered = (() => { try { return JSON.parse(localStorage.getItem(`partner:${id}`)) ?? {}; } catch { return {}; } })();
  const canListen = Boolean(window.isSecureContext && navigator.mediaDevices?.getUserMedia);
  if (!remembered.pace) delete remembered.turn; // saved before listening became the usual way
  const choice = { role: "", level: 0, speed: 1, turn: "listen", pace: 0.7, voices: {}, ...remembered };
  const blocked = canListen && await navigator.permissions?.query({ name: "microphone" }).then((p) => p.state === "denied", () => false);
  if (page !== state.visit) return;
  if (choice.turn === "listen" && !canListen) choice.turn = "tap";
  const remember = () => { try { localStorage.setItem(`partner:${id}`, JSON.stringify(choice)); } catch { /* private window */ } };

  const back = () => h("a", { class: "button quiet", href: `#/script/${id}` }, "Back to the script");

  if (saved?.status === "done") setup(saved.result);
  else if (saved?.status === "running") learn(saved.id);
  else introduce(saved?.error);

  function introduce(problem = "") {
    const error = h("p", { class: "error", role: "alert" }, problem);
    const go = h("button", { type: "button", class: "primary", onclick: async () => {
      error.textContent = "";
      if (!(await readyForClaude())) return;
      go.disabled = true;
      try {
        learn((await api(`/scripts/${id}/partner`, { method: "POST" })).id);
      } catch (exc) {
        error.textContent = exc.message;
        go.disabled = false;
      }
    } }, problem ? "Try again" : "Teach my partner the lines");
    box.replaceChildren(h("h1", {}, script.title), h("p", { class: "lead" }, "Your scene partner reads the other parts aloud. You say yours."),
      h("p", {}, "First your partner learns how each line is pronounced. It happens once for each script and is then saved."),
      error, h("div", { class: "actions" }, go, back()));
  }

  function learn(rowId) {
    watch(`/partners/${rowId}`, STAGES, page, box, "Your partner is learning the lines", (row) =>
      row.status === "done" ? setup(row.result) : introduce(row.error));
  }

  /* ----- Before you start ----- */

  async function setup(sheet) {
    main.replaceChildren(box);
    const names = sheet.voices.map((v) => v.name);
    const cast = script.breakdowns.find((b) => b.status === "done")?.result.role.replace(/\([^)]*\)/g, "").trim().toUpperCase();
    if (!names.includes(choice.role)) choice.role = names.includes(cast) ? cast : names[0];
    const voices = await voicesFor(sheet.language);
    if (page !== state.visit) return;
    const pitch = pitches(sheet.voices);

    const voiceOf = (name) => voices.find((v) => v.name === choice.voices[name]) ?? voices[0];
    const utter = (line) => {
      const voice = voiceOf(line.speaker);
      const hindi = /^hi/i.test(voice.lang);
      const u = new SpeechSynthesisUtterance(sheet.language === "hi" && !hindi ? line.text : line.say || line.text);
      return Object.assign(u, { voice, lang: voice.lang, rate: choice.speed, pitch: pitch[line.speaker] });
    };

    const partners = h("div", { class: "partners" });
    const drawPartners = () => partners.replaceChildren(...sheet.voices.filter((v) => v.name !== choice.role).map((v) => {
      const pick = voices.length > 1 ? h("select", { "aria-label": `Voice for ${v.name}`, onchange: () => { choice.voices[v.name] = pick.value; } },
        voices.map((x) => h("option", { value: x.name, selected: x === voiceOf(v.name) }, x.name))) : null;
      return h("div", {}, h("b", {}, v.name), pick, voices.length ? h("button", { type: "button", class: "quiet", onclick: () => {
        synth.cancel();
        synth.speak(utter(sheet.lines.find((l) => l.speaker === v.name)));
      } }, "Hear the voice") : null);
    }));
    drawPartners();

    const group = (label, control, hint) => h("fieldset", {}, h("legend", {}, label), control, hint ? h("p", { class: "hint" }, hint) : null);
    const turns = [...(canListen ? [["listen", "It listens to me"]] : []), ["tap", "I'll tap"], ["timed", "Keep moving"]];
    const TURN_HINTS = {
      tap: "Tap the screen or press the space bar when you've said your line.",
      listen: "Just talk, like in a real scene. When you finish your line, your partner answers. It hears that you spoke, not which words. Nothing is recorded or sent.",
      timed: "The script moves up at a normal speaking pace, whether you're ready or not.",
    };
    const NO_MIC = `This browser is blocking the microphone. Open ${location.host} in Chrome or Safari and allow the microphone there, or choose "I'll tap".`;
    const turnHint = h("p", { class: "hint" }, TURN_HINTS[choice.turn]);
    const error = h("p", { class: "error", role: "alert" }, blocked && choice.turn === "listen" ? NO_MIC : "");
    const begin = async (event) => {
      event.preventDefault();
      synth?.cancel();
      remember();
      let ear = null;
      if (choice.turn === "listen") {
        try {
          ear = await openEar(choice.pace);
        } catch {
          error.textContent = NO_MIC;
          return;
        }
        if (page !== state.visit) return ear.close();
      }
      rehearse(sheet, { utter: voices.length ? utter : null, ear });
    };

    box.replaceChildren(h("h1", {}, script.title), h("form", { class: "setup brief", onsubmit: begin },
      group("Who are you playing?", chips(names.map((n) => [n, n]), (n) => { choice.role = n; drawPartners(); }, { selected: choice.role, label: "Your part" })),
      group("Your lines", chips(LEVELS, (n) => { choice.level = n; }, { selected: choice.level, label: "Your lines" }), "Start with them showing. After each run you can hide a little more."),
      group("How will your partner know you've finished?", chips(turns, (t) => { choice.turn = t; turnHint.textContent = TURN_HINTS[t]; error.textContent = blocked && t === "listen" ? NO_MIC : ""; }, { selected: choice.turn, label: "When you've finished a line" })),
      turnHint,
      names.length > 1 ? group("Your partner", partners) : null,
      names.length > 1 ? group("How fast should they speak?", chips(SPEEDS, (s) => { choice.speed = s; }, { selected: choice.speed, label: "Speed" })) : null,
      voices.length || names.length < 2 ? null : h("p", { class: "error" }, "This device has no Hindi or Indian English voice, so your partner will show their lines without speaking."),
      error, h("div", { class: "actions" }, h("button", { type: "submit", class: "primary" }, "Start"), back())));
  }

  /* ----- On stage ----- */

  /** `only` is a list of line numbers to practise; without it, the whole scene. */
  function rehearse(sheet, tools, only = null) {
    const queue = only ?? sheet.lines.map((_, i) => i);
    const peeked = new Set();
    const mine = (i) => sheet.lines[i].kind === "speech" && sheet.lines[i].speaker === choice.role;
    let at = 0; // place in the queue
    let run = 0; // goes up whenever playing is stopped or moved, so an older loop ends itself
    let playing = false;
    let release = () => {};

    const rows = queue.map((n) => {
      const line = sheet.lines[n];
      return h("div", { class: `cue ${line.kind}${mine(n) ? " mine" : ""}` },
        line.kind === "speech" ? h("b", {}, mine(n) ? "You" : line.speaker) : null,
        h("p", {}, mine(n) ? masked(line.text, choice.level) : line.text));
    });
    const scroll = h("div", { class: "scroll", tabindex: "0", "aria-label": "Script", onclick: () => { if (playing && mine(queue[at])) release(); } }, rows);
    const status = h("p", { class: "turn", role: "status" });
    const button = (text, onclick, kind = "quiet") => h("button", { type: "button", class: kind, onclick }, text);
    const pause = button("Pause", () => (playing ? hold() : play()));
    const peek = button("Peek", () => reveal(true));
    const next = button("Next", () => (playing ? release() : play(at + 1)), "primary");
    const stage = h("section", { class: "rehearsal", "aria-label": "Rehearsal", onkeydown: (e) => {
      const onButton = e.target.closest("button");
      const does = { " ": onButton ? null : () => next.click(), Enter: onButton ? null : () => next.click(), ArrowDown: () => next.click(), ArrowUp: goBack, p: () => reveal(true), Escape: () => playing && hold() }[e.key];
      if (does) { e.preventDefault(); does(); }
    } },
      h("header", {}, h("b", {}, script.title), status, button("Stop", () => { leave(); setup(sheet); })),
      scroll,
      h("footer", {}, button("Back", goBack), pause, peek, next));

    /** Wait until `begin` says it is over, or someone presses Next. */
    const until = (begin) => new Promise((resolve) => {
      let stop = () => {};
      release = () => { stop(); release = () => {}; resolve(); };
      stop = begin(() => release()) ?? stop;
    });
    const rest = (s) => until((done) => { const t = setTimeout(done, s * 1000); return () => clearTimeout(t); });

    const speak = (line) => until((done) => {
      const u = tools.utter(line);
      u.onend = u.onerror = done;
      stage.saying = u; // some browsers forget a voice that nothing holds on to, and never say it has ended
      synth.speak(u);
      const late = setTimeout(done, (seconds(line.text) * 2.5 / choice.speed + 4) * 1000);
      return () => { clearTimeout(late); u.onend = u.onerror = null; if (synth.speaking) synth.cancel(); };
    });

    const yourTurn = (line) => {
      if (choice.turn === "timed") return rest(seconds(line.text) + 1.2);
      if (choice.turn === "listen") return until((done) => tools.ear.hear(line.text, done, (what) => {
        stage.classList.toggle("hearing", what === "speaking");
        const words = { speaking: "I hear you", waiting: "Your line", nothing: "I can't hear you. Speak up, or press Next" }[what];
        if (status.textContent !== words) status.textContent = words;
      }));
      return until(() => {});
    };

    function reveal(asked) {
      const n = queue[at];
      if (!mine(n)) return;
      if (asked && choice.level > 0) peeked.add(n);
      rows[at].querySelector("p").replaceChildren(sheet.lines[n].text);
    }

    function show() {
      const yours = mine(queue[at]);
      rows.forEach((row, i) => { row.classList.toggle("now", i === at); row.classList.toggle("past", i < at); });
      const row = rows[at];
      const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
      scroll.scrollTo({ top: row.offsetTop - (scroll.clientHeight - row.offsetHeight) * 0.42, behavior: calm ? "auto" : "smooth" });
      status.textContent = yours ? "Your line" : "";
      peek.disabled = !yours || choice.level === 0;
      next.textContent = !yours ? "Skip" : choice.turn === "listen" ? "Next" : "I've said it";
      stage.classList.toggle("yours-now", yours);
    }

    async function play(from = at) {
      halt();
      if (from >= queue.length) return finish();
      const turn = run;
      playing = true;
      pause.textContent = "Pause";
      for (at = from; at < queue.length; at++) {
        const line = sheet.lines[queue[at]];
        show();
        if (mine(queue[at])) await yourTurn(line);
        else if (line.kind === "speech" && tools.utter) await speak(line);
        else await rest(line.kind === "aside" ? 0.3 : Math.min(seconds(line.text) * 0.7 + 0.5, 6));
        if (turn !== run) return;
        reveal(false); // once it's said, you can check it
        stage.classList.remove("hearing");
      }
      finish();
    }

    function halt() {
      run += 1;
      playing = false;
      release();
      synth?.cancel();
    }
    function hold() {
      halt();
      pause.textContent = "Carry on";
      status.textContent = "Paused";
    }
    /** To the spoken line before this one, hidden again if it's yours. */
    function goBack() {
      // Going back as soon as your partner starts means it answered too early.
      if (tools.ear && playing && at > 0 && !mine(queue[at]) && mine(queue[at - 1])) tools.ear.slower();
      let to = at - 1;
      while (to > 0 && sheet.lines[queue[to]].kind !== "speech") to -= 1;
      to = Math.max(0, to);
      for (let i = to; i < rows.length; i++) if (mine(queue[i])) rows[i].querySelector("p").replaceChildren(...masked(sheet.lines[queue[i]].text, choice.level));
      play(to);
    }
    function leave(keepEar = false) {
      halt();
      if (tools.ear) { choice.pace = tools.ear.pace; remember(); }
      window.removeEventListener("hashchange", gone);
      if (!keepEar) tools.ear?.close();
    }
    const gone = () => leave();
    window.addEventListener("hashchange", gone);

    function finish() {
      leave(true);
      const again = (level, lines) => { choice.level = level; remember(); rehearse(sheet, tools, lines); };
      const hard = [...peeked].sort((a, b) => a - b);
      // Each hard line comes with the line before it, because that is what you'll hear in the scene.
      const drill = [...new Set(hard.flatMap((n) => {
        let cue = n - 1;
        while (cue >= 0 && sheet.lines[cue].kind !== "speech") cue -= 1;
        return cue >= 0 ? [cue, n] : [n];
      }))];
      const more = LEVELS[choice.level + 1];
      const end = () => { tools.ear?.close(); window.removeEventListener("hashchange", end); };
      window.addEventListener("hashchange", end);
      const go = (level, lines) => { window.removeEventListener("hashchange", end); again(level, lines); };
      const harder = more ? button(`Again: ${more[1].toLowerCase()}`, () => go(more[0], null), hard.length ? "quiet" : "primary") : null;
      main.replaceChildren(box);
      box.replaceChildren(h("div", {}, h("h1", {}, hard.length ? "Nearly there" : choice.level === 3 && !only ? "You know it" : "Good run"),
        h("p", { class: "lead" }, hard.length ? `You looked at ${plural(hard.length, "line")}.` : choice.level ? "You didn't look at a single line." : "Now try it with some words hidden."),
        hard.length ? h("ul", { class: "advice" }, hard.map((n) => h("li", {}, sheet.lines[n].text))) : null,
        h("div", { class: "actions" },
          hard.length ? button("Practise just these", () => go(choice.level, drill), "primary") : null,
          harder,
          button(only ? "The whole scene again" : "Again, the same way", () => go(choice.level, null), more || hard.length ? "quiet" : "primary"),
          button("Change settings", () => { end(); setup(sheet); }), back())));
    }

    main.replaceChildren(stage);
    scroll.focus({ preventScroll: true });
    play(0);
  }
}
