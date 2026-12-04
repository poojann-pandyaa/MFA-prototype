// The customer's own check ladder: which ways to confirm it's them, the order, and extra checks for riskier moments.
// At sign-up it comes before setup (and setup then sets up the ways picked here); from Security it edits the saved ladder.
// The bank's own checks show as locked chips: the customer can only add to them.
import { api } from "../api.js";
import { go, refresh, state } from "../app.js";
import { next, start } from "../actions.js";
import { add, button, chip, clear, h, iconButton, item, list, note, stepsBar, tile, toast, topbar } from "../ui.js";

const WAYS = { FACE: ["Face", "face", "A quick head turn"], VOICE: ["Voice", "mic", "Read three short sentences"],
  UEBA: ["Typing", "keyboard", "How you type a short phrase"] };
const NAME = { OTP: "Code", DEVICE: "Fingerprint", UEBA: "Typing", FACE: "Face", VOICE: "Voice" };
const LEVELS = [["LOW", "Everyday", "Normal payments to people you usually pay"],
  ["MEDIUM", "Unusual", "Something looks a little different"],
  ["HIGH", "High risk", "Something looks quite wrong"]];
const HAVE = { Face: "FACE", Voice: "VOICE", Typing: "UEBA", "Fingerprint or screen lock": "DEVICE" };

export async function render(root) {
  const signingUp = state.me.protection.have.length < 2;
  const saved = await api("GET", "/api/check-ladder");
  if (!saved.enabled) {
    if (!signingUp) toast("Demo Bank doesn't offer this yet.");
    return go(signingUp ? "setup" : "security");
  }
  const enrolled = state.me.protection.have.map((n) => HAVE[n]).filter(Boolean);

  // what the customer is choosing; at sign-up the ways start as face only, as before
  const pick = {
    ways: signingUp ? (state.draft.ways || ["FACE"]) : enrolled.filter((f) => saved.allowed.includes(f)),
    extras: Object.fromEntries(LEVELS.map(([b]) => [b, [...(saved.extras[b] || [])]])),
    order: saved.order.length ? saved.order.filter((f) => f !== "OTP") : [],
    prefer: saved.preferBiometric,
  };
  const body = h("div", { class: "stack" });
  const error = h("p", { class: "form-error", role: "alert" });
  const save = button(signingUp ? "Continue" : "Save", { onClick: submit });

  function ordered() {
    const out = pick.order.filter((f) => pick.ways.includes(f));
    return out.concat(pick.ways.filter((f) => !out.includes(f)));
  }

  function extraFor(b) {   // a check chosen on a lower level is on for every level above it
    const i = LEVELS.findIndex(([x]) => x === b);
    return new Set(LEVELS.slice(0, i + 1).flatMap(([x]) => pick.extras[x]));
  }

  function draw() {
    add(clear(body),
      signingUp ? h("div", { class: "section-label", text: "Ways to confirm it's you" }) : null,
      signingUp ? list([
        item({ lead: tile("mail"), title: "Email code", sub: "Always on: sent to the email you gave", trail: chip("On", "ok") }),
        ...Object.entries(WAYS).map(([f, [name, ic, sub]]) => {
          const on = pick.ways.includes(f);
          return item({ lead: tile(ic, on ? "" : "grey"), title: name, sub,
            trail: button(on ? "On" : "Add", { kind: "soft", cls: on ? "" : "solid", onClick: () => toggleWay(f) }) });
        }),
      ]) : null,

      h("div", { class: "section-label", text: "The order we ask in" }),
      list([item({ lead: tile("mail", "grey"), title: "1. Code", sub: "Always first: it is sent as soon as a check starts" }),
        ...ordered().map((f, i, all) => item({ lead: tile(WAYS[f] ? WAYS[f][1] : "phone", "grey"), title: `${i + 2}. ${NAME[f]}`,
          trail: h("span", { class: "row-between" },
            i > 0 ? iconButton("up", `Move ${NAME[f]} up`, () => move(f, -1)) : null,
            i < all.length - 1 ? iconButton("down", `Move ${NAME[f]} down`, () => move(f, 1)) : null) }))]),

      h("div", { class: "section-label", text: "Extra checks for riskier moments" }),
      ...LEVELS.map(([b, label, sub]) => {
        const mine = extraFor(b);
        const bank = saved.bankMinimum[b];
        const full = mine.size >= saved.maxExtrasPerBand;
        const addable = ordered().filter((f) => !bank.includes(f));
        return h("div", { class: "card stack" },
          h("div", {}, h("strong", { text: label }), h("p", { class: "muted small", text: sub })),
          h("div", { class: "chips" }, bank.map((f) => chip(`${NAME[f]} · bank`, "brand"))),
          addable.length ? null : h("p", { class: "muted small", text: "The bank already asks for every way you picked here." }),
          h("div", { class: "segmented" }, addable.map((f) => {
            const fromBelow = mine.has(f) && !pick.extras[b].includes(f);
            return h("button", { type: "button", class: mine.has(f) ? "on" : "", "aria-pressed": String(mine.has(f)),
              disabled: fromBelow || (!mine.has(f) && full), text: `+ ${NAME[f]}`, onclick: () => toggleExtra(b, f) });
          })));
      }),

      pick.ways.includes("FACE") && pick.ways.includes("VOICE") ? h("div", { class: "card stack" },
        h("strong", { text: "When either face or voice would do, ask for" }),
        h("div", { class: "segmented" }, [[null, "Let the bank choose"], ["FACE", "Face"], ["VOICE", "Voice"]].map(([v, t]) =>
          h("button", { type: "button", class: pick.prefer === v ? "on" : "", "aria-pressed": String(pick.prefer === v), text: t,
            onclick: () => { pick.prefer = v; draw(); } })))) : null,

      saved.pending ? note("warn", "shieldClock", "A change that removes a check starts " +
        new Date(saved.pendingFrom * 1000).toLocaleString() + ".") : null,
      note("plain", "info", "These only ever add checks. The bank still asks for everything it needs."));
  }

  function toggleWay(f) {
    pick.ways = pick.ways.includes(f) ? pick.ways.filter((x) => x !== f) : [...pick.ways, f];
    for (const b of Object.keys(pick.extras)) pick.extras[b] = pick.extras[b].filter((x) => pick.ways.includes(x));
    if (!pick.ways.includes(pick.prefer)) pick.prefer = null;
    draw();
  }

  function move(f, by) {
    const o = ordered();
    const i = o.indexOf(f);
    [o[i], o[i + by]] = [o[i + by], o[i]];
    pick.order = o;
    draw();
  }

  function toggleExtra(b, f) {
    const mine = pick.extras[b];
    pick.extras[b] = mine.includes(f) ? mine.filter((x) => x !== f) : [...mine, f];
    draw();
  }

  async function submit() {
    error.textContent = "";
    if (signingUp && !pick.ways.length) { error.textContent = "Choose at least one way besides the code."; return; }
    const ladder = { extras: pick.extras, order: ["OTP", ...ordered()], preferBiometric: pick.prefer };
    save.disabled = true;
    try {
      await api("PUT", "/api/check-ladder", ladder);
      if (signingUp) {
        state.draft.ways = pick.ways;
        return go("setup");
      }
      await refresh();
      toast("Your extra checks are saved.");
      go("security");
    } catch (e) {
      if (e.status === 409 && /needs-checks/i.test(e.message)) {   // it takes a check away: confirm it's you first (api.js tidies the text)
        try { return next(await start("ladder", ladder)); } catch (e2) { error.textContent = e2.message; }
      } else error.textContent = e.message;
      save.disabled = false;
    }
  }

  draw();
  root.appendChild(h("div", { class: "page" },
    signingUp ? topbar({ label: "Step 1 of 3 · your choice" }) : topbar({ title: "Your extra checks", back: () => go("security") }),
    signingUp ? stepsBar(1, 3) : null,
    h("h1", { text: signingUp ? "Choose how we check it's you" : "Your extra checks" }),
    h("p", { class: "lede", text: "Pick your ways, the order, and anything extra you want when a payment looks risky." }),
    body, error, save));
}
