/** "Ways to see it": other readings of a scene, and one button for each acting teacher. */

import { api, chips, facts, h, paragraphs, readyForClaude, watch } from "./ui.js";

const STAGES = {
  readings: ["Reading the script again", "Finding other ways in", "Choosing an exercise"],
  teacher: ["Reading the script again", "Looking with their eyes", "Applying their ideas", "Choosing the key moment", "Choosing exercises", "Finding where they'd disagree"],
};
const READINGS = {
  key: "readings", short: "Different readings", name: "Different readings",
  about: "The same lines can hold more than one scene. See two or three ways of looking at it, what each one gives you, and what it costs.",
};

const part = (title, ...content) => h("section", { class: "part" }, h("h3", {}, title), content);
const steps = (items) => h("ol", { class: "advice" }, items.map((x) => h("li", {}, h("b", {}, x.what), paragraphs(x.how))));

/** `link(at, text)` makes a quote that jumps to its place in the script. */
function drawReadings(r, link) {
  return [
    r.readings.map((x) => h("section", { class: "reading" },
      h("h3", {}, x.name),
      paragraphs(x.idea),
      h("ul", { class: "proof" }, x.proof.map((p) => h("li", {}, h("span", { class: "quote" }, link(p.at, p.quote)), h("span", {}, p.how_it_reads)))),
      facts([["Play it", x.play_it], ["What it costs", x.costs]]))),
    part("Feel the difference", paragraphs(r.try_it)),
  ];
}

function drawTeacher(r, link, teacher) {
  return [
    h("p", { class: "lead" }, r.first_look),
    part(`${teacher.short}'s ideas in this scene`, h("ul", { class: "advice" }, r.ideas.map((x) =>
      h("li", {}, h("b", {}, x.name), h("span", { class: "muted" }, x.means), h("p", {}, x.here))))),
    part("The moment to work on", h("p", { class: "quote" }, link(r.moment.at, r.moment.quote)), paragraphs(r.moment.work)),
    part("Try this", steps(r.exercises)),
    part("Where they'd disagree", paragraphs(r.argues)),
    part("Be careful", paragraphs(r.careful)),
    h("p", { class: "muted" }, `Written by Claude from ${teacher.name}'s approach. These are not ${teacher.short}'s own words.`),
  ];
}

/** The whole tab. Kept as one element per breakdown, so switching tabs loses nothing that is being written. */
export function waysToSeeIt(page, breakdown, link) {
  const box = h("div", { class: "ways" }, h("p", { class: "muted" }, "Loading"));
  load();
  return box;

  async function load() {
    let teachers, written;
    try {
      [teachers, written] = await Promise.all([api("/teachers"), api(`/breakdowns/${breakdown.id}/views`)]);
    } catch (exc) {
      const again = h("button", { type: "button", onclick: load }, "Try again");
      return box.replaceChildren(h("p", { class: "error", role: "alert" }, exc.message), again);
    }
    const lenses = [READINGS, ...teachers];
    const panes = Object.fromEntries(lenses.map((lens) => [lens.key, h("div", { class: "way" })]));
    const slot = h("div");
    const pick = (key) => slot.replaceChildren(panes[key]);
    box.replaceChildren(chips(lenses.map((l) => [l.key, l.short]), pick, { selected: READINGS.key, label: "Ways to see this scene" }), slot);
    for (const lens of lenses) draw(lens, written.find((v) => v.lens === lens.key));
    pick(READINGS.key);

    function draw(lens, row) {
      const pane = panes[lens.key];
      const isTeacher = lens !== READINGS;
      const title = h("h2", {}, lens.name);
      if (row?.status === "running") {
        return watch(`/views/${row.id}`, isTeacher ? STAGES.teacher : STAGES.readings, page, pane,
          isTeacher ? `Seeing it ${lens.short}'s way` : "Finding different readings", (now) => draw(lens, now));
      }
      if (row?.status === "done") {
        return pane.replaceChildren(...[title, isTeacher ? drawTeacher(row.result, link, lens) : drawReadings(row.result, link)].flat(Infinity));
      }
      const error = h("p", { class: "error", role: "alert" }, row?.error ?? "");
      const go = h("button", { type: "button", class: "primary", onclick: async () => {
        error.textContent = "";
        if (!(await readyForClaude())) return;
        go.disabled = true;
        try {
          const { id } = await api(`/breakdowns/${breakdown.id}/views`, { method: "POST", json: { lens: lens.key } });
          draw(lens, { id, status: "running" });
        } catch (exc) {
          error.textContent = exc.message;
          go.disabled = false;
        }
      } }, row ? "Try again" : isTeacher ? `See it ${lens.short}'s way` : "Show me different readings");
      pane.replaceChildren(title, h("p", {}, lens.about), error, h("div", { class: "actions" }, go),
        h("p", { class: "muted" }, "It's written once and then saved here."));
    }
  }
}
