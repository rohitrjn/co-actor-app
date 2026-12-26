import { api, closePop, h, refreshConnection, state } from "./ui.js";
import { scriptPage, scriptsPage } from "./scripts.js";
import { actionsPage } from "./actions.js";
import { interviewPage } from "./interview.js";
import { partnerPage } from "./partner.js";
import { monologuePage, monologuesPage, newMonologuePage, newScenePage, scenePage, scenesPage } from "./written.js";

const main = document.getElementById("main");
const PAGES = [
  [/^#\/script\/([0-9a-f]+)$/, scriptPage, "scripts"],
  [/^#\/script\/([0-9a-f]+)\/partner$/, partnerPage, "scripts"],
  [/^#\/actions\/([0-9a-f]+)$/, actionsPage, "scripts"],
  [/^#\/interview\/([0-9a-f]+)$/, interviewPage, "scripts"],
  [/^#\/monologue\/([0-9a-f]+)$/, monologuePage, "monologues"],
  [/^#\/monologues\/new$/, newMonologuePage, "monologues"],
  [/^#\/monologues$/, monologuesPage, "monologues"],
  [/^#\/scene\/([0-9a-f]+)$/, scenePage, "scenes"],
  [/^#\/scenes\/new$/, newScenePage, "scenes"],
  [/^#\/scenes$/, scenesPage, "scenes"],
  [/^/, scriptsPage, "scripts"],
];

async function route() {
  const page = ++state.visit;
  closePop();
  document.querySelectorAll("dialog[open]").forEach((d) => d.close());
  const [pattern, show, section] = PAGES.find(([p]) => p.test(location.hash));
  for (const link of document.querySelectorAll(".nav a")) {
    if (link.dataset.section === section) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  try {
    await show(page, location.hash.match(pattern)[1]);
  } catch (exc) {
    if (page !== state.visit) return;
    main.replaceChildren(h("div", { class: "home" }, h("h1", {}, "Can't open this"),
      h("p", { class: "error" }, exc.message), h("p", {}, h("a", { href: "#/" }, "Go to your scripts"))));
  }
}
window.addEventListener("hashchange", () => {
  if (location.hash === "#main") return; // the skip link
  window.scrollTo(0, 0);
  route();
});
/** The phone link, when the app was started for a phone. */
async function offerPhone() {
  const phone = await api("/phone").catch(() => null); // a phone isn't told
  if (!phone?.link) return;
  const dialog = document.getElementById("phone");
  const button = document.getElementById("phone-open");
  document.getElementById("phone-qr").src = phone.qr;
  button.hidden = false;
  button.addEventListener("click", () => dialog.showModal());
  if (location.search === "?phone") {
    history.replaceState(null, "", `/${location.hash}`); // so a reload doesn't bring it back
    dialog.showModal();
  }
}

await refreshConnection();
await route();
offerPhone();
