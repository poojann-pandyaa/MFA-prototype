import { api } from "../api.js";
import { go, refresh, state } from "../app.js";
import { openAmfa } from "../amfa-frame.js";
import { button, chip, h, item, list, note, stepsBar, tile, toast, topbar } from "../ui.js";

const WAYS = { FACE: ["Face", "face", "Five quick pictures, about 30 seconds"], VOICE: ["Voice", "mic", "Read three short sentences"],
  UEBA: ["Typing", "keyboard", "Type a phrase a few times"] };

// Progressive setup: one-time codes go to the email given at sign-up, so only the ways the customer picked (the face, unless the
// bank lets them choose) are set up now. Anything else can be added later in Security.
export function render(root) {
  const me = state.me;
  const chose = Array.isArray(state.draft.ways) && state.draft.ways.length > 0;
  const ways = chose ? state.draft.ways.filter((f) => WAYS[f]) : ["FACE"];
  const byEmail = (me.codeTo || "").includes("@");
  const hasCode = me.protection.have.some((w) => w.endsWith("code"));
  const ready = (f) => me.protection.have.includes(WAYS[f][0]);
  const todo = ways.filter((f) => !ready(f));
  const error = h("p", { class: "form-error", role: "alert" });
  const label = todo.length === 1 && todo[0] === "FACE" ? "Set up my face" : todo.length ? "Set them up" : "Continue";
  const go_ = button(label, { onClick: begin });

  async function begin() {
    go_.disabled = true;
    error.textContent = "";
    try {
      const { url } = await api("POST", "/api/amfa/enrol", { factors: todo.length ? todo : ["FACE"] });
      const res = await openAmfa(url, { flow: "enroll", title: "Set up" });
      await refresh();
      if (state.me.protection.have.length >= 2) {
        state.draft.ways = null;
        toast("You're all set. Welcome to Demo Bank.");
        return go("home");
      }
      if (!res.closed) error.textContent = "That isn't set up yet. Please try again.";
    } catch (e) {
      error.textContent = e.message;
    }
    go_.disabled = false;
  }

  root.appendChild(h("div", { class: "page" },
    topbar({ label: chose ? "Step 2 of 3 · about 1 minute" : "Step 1 of 2 · about 1 minute" }),
    chose ? stepsBar(2, 3) : stepsBar(1, 2),
    h("h1", { text: "Let's protect your account" }),
    h("p", { class: "lede", text: "A few things, then you can start banking. We'll only ask for a check when a payment looks unusual." }),
    list([
      item({ lead: tile(byEmail ? "mail" : "phone"), title: byEmail ? "Codes by email" : "SMS codes",
        sub: `Sent to ${me.codeTo}`, trail: chip(hasCode ? "Ready" : "Setting up", hasCode ? "ok" : "") }),
      ...ways.map((f) => item({ lead: tile(WAYS[f][1]), title: `Your ${WAYS[f][0].toLowerCase()}`, sub: WAYS[f][2],
        trail: chip(ready(f) ? "Ready" : "Next", ready(f) ? "ok" : "") })),
    ]),
    note("brand", "lock", "Your photos and recordings never reach the bank. Only an encrypted template is kept, and Demo Bank will delete it if you ask."),
    h("div", { class: "spacer" }),
    error,
    go_,
    h("p", { class: "muted center small", text: "You'll confirm your consent on the next screen. Anything you skip can be added later in Security." })));
}
