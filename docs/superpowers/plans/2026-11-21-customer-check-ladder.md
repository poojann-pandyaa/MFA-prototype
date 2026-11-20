# Customer Check Ladder: Implementation Plan

**Goal:** At sign-up, the customer chooses which ways to confirm it's them, the order they are asked in, and which extra checks they want at each risk tier ("Everyday", "Unusual", "High risk"). They can change these later in Security.

**The one rule that keeps this safe:** a customer's choices may **add** checks, **reorder** them, or **swap one biometric for its equal** (face ↔ voice). They never remove a check that the risk model, the bank's policy or the legal minimum asked for. This is the same add-only rule the AI helper follows (decision.md 2.3), and the same `MonotonicityViolation` guard enforces it.

**Status:** built (2026-11-21), with the recommended answers below: the ladder keys on risk tiers, the code stays first, and skipped ways are set up later. The bank setting is `customerLadder` (bands are keyed LOW / MEDIUM / HIGH, shown as Everyday / Unusual / High risk). Until a customer's first verified transaction they are still signing up and may change the ladder freely.

---

## How it fits the current engine

| Today | Where | What changes |
|---|---|---|
| Model picks T0–T4 → `RESPONSE[level]` factors | `engine/risk/threat.py` | nothing |
| Bank policy and segment add factors | `availability.apply_org_requirements` | nothing |
| **new:** customer ladder adds factors for this tier | `availability.apply_customer_ladder` (new, runs right after org requirements) | added factors become part of `committed`, so the agent can't drop them either |
| Substitutes when a factor can't run | `availability.apply_availability` | prefer the customer's chosen biometric when both are equal |
| Order = `FRICTION_ORDER`, OTP forced first | `availability.enforce_floor`, `Plan.sequence()` | start from the customer's order; the orchestrator already runs `plan.sequence()` |
| Learning phase (device key only) | `decide.learning_plan` | the ladder applies here too (add-only) |
| T4 → manual review | `decide.select_by_model` | unchanged. Customers can't configure T4. |

**Tier mapping** (customers only ever see the labels, never T-levels or scores, which keeps to principle 6):

| Customer label | Threat levels | Bank minimum shown as locked chips |
|---|---|---|
| Everyday | T0, T1 | code (+ typing) |
| Unusual | T2 | code + typing + face |
| High risk | T3 | code + typing + face + voice |
| (none: a person reviews) | T4 | not configurable |

**When a customer's extra check can't run** (camera blocked, voice not set up): drop that extra and record it in `plan.customerDropped`. Never escalate, because the plan without it already meets policy. Escalating would punish customers for asking for more protection.

---

## Tasks

### Task 1: Policy and storage
- `engine/policy.py`: `CustomerLadder(enabled=False, coolingOffHours=24, maxExtrasPerTier=2)` on `TenantPolicy.customerLadder`. Off by default, so existing banks don't change.
- `core/db.py`: table `customer_ladder` (customer_id PK, `tiers` JSON `{EVERYDAY|UNUSUAL|HIGH: [factor…]}`, `order` JSON, `preferBiometric`, `pending_*` and `pending_from`, `updated_at`), the same shape as `BypassLimit`. Add a schema upgrade entry.
- `core/ladder.py`: `current(row, now)`, `set_ladder(...)`, `view(...)`, a copy of the `bypass.py` pattern:
  - **Adding a check or reordering** takes effect immediately. It can only make things stricter.
  - **Removing a check, or changing the preferred biometric**, needs a consumed `PROFILE_CHANGE` proof (as `bypass.set_limit` does) and waits out `coolingOffHours`. An account thief can't quietly strip the extras and pay out in the same sitting.
  - The first set during sign-up needs no proof. Nothing exists yet to weaken.
- Validation: each factor is in `permittedFactors` and enrolled; at most `maxExtrasPerTier` per tier; each tier's choices are a superset of the tier below (High ⊇ Unusual ⊇ Everyday), so the ladder only ever climbs.

### Task 2: Engine
- `engine/context.py`: `Policy.customerLadder: dict[str, list[Factor]]`, `Policy.customerOrder: list[Factor]`, `Policy.preferBiometric: Optional[Factor]`. On `Plan`: `customerAdded`, `customerDropped`.
- `engine/availability.py`: add `apply_customer_ladder(plan, ctx)`, and give `apply_availability` a preference for the customer's biometric.
- `engine/decide.py`: call it after `apply_org_requirements` in `_decide`, and inside `learning_plan`.
- `enforce_floor`: seed `plan.order` from `customerOrder`. The OTP-first rule stays or goes depending on question 2.
- `engine/rationale.py`: add one line, "you asked for voice on unusual payments".
- `core/context_builder.py`: load the ladder into `Policy`.
- **Tests** in `tests/engine/test_customer_ladder.py`:
  1. No ladder gives the same plan as today, checked by running the persona regression unchanged.
  2. Over random ladders × every scenario, the plan is always ⊇ the no-ladder plan (monotonic).
  3. A face↔voice swap happens only when both are available and the level is unchanged.
  4. An unavailable extra is dropped, not escalated.
  5. T4 still goes to review.
  6. In the learning phase, extras are added on top of the device key.

### Task 3: AMFA tenant API
- `GET /v1/users/{id}/check-ladder` returns `{tiers, order, preferBiometric, pending, bankMinimum: {EVERYDAY: [...], ...}, allowed: [...]}`. The UI uses `bankMinimum` to draw the locked chips.
- `PUT /v1/users/{id}/check-ladder` with `{tiers, order, preferBiometric, txnId?}`. A `txnId` is required only for a weakening change.
- Audit `customer.check_ladder` and add a webhook event, like the bypass limit has.
- Tests in `tests/core/test_check_ladder_api.py`: a weakening without a proof gives 409; a weakening with a proof stays pending until the cooling-off ends; an add is immediate; a factor that isn't enrolled or permitted gives 422.

### Task 4: Demo Bank web (`examples/demo_bank`)
- New flow: **sign-up → Choose your protection → Set up the chosen methods → Home**.
- `screens/protect.js` (new), three short steps:
  1. **Pick your ways.** Email code is always on. Face, voice, typing, authenticator and this phone's fingerprint are toggles. At least one besides the code, for the legal minimum.
  2. **Put them in order.** A list with ↑/↓ buttons (no drag library), plus the "ask me first" note.
  3. **Your ladder.** For each tier, the bank's checks show as locked chips; the customer taps to add extras from their chosen ways. A live example underneath: "₹500 to Mum → code".
- `screens/setup.js`: enrol everything chosen, in one hosted session (`/api/amfa/enrol` already takes a `factors` list). Anything skipped stays "Add later" and is removed from the ladder.
- `screens/security.js`: a "Your check ladder" row opens the same editor. A weakening change runs a `PROFILE_CHANGE` action first, then shows "takes effect in 24 h".
- `bank.py`: `GET/PUT /api/check-ladder` proxies to AMFA; `/api/me` includes the ladder.

### Task 5: Android (`mfa-android`)
- `Screens.kt`: add `ChooseProtectionScreen` between `SignUpScreen` and `SetupScreen`, with the same three steps.
- `SettingsScreen` gets the editor; `Api.kt` gets the two calls; `AppViewModel` gets the state.
- Tests: `AppViewModelTest` for the sign-up flow order; `ApiTest` for the request shape.

### Task 6: Docs and regression
- `docs/decision.md`: new section 2.x ("Letting the customer choose") plus a decision-log entry recording why it's add-only.
- `docs/flow.md`: update the sign-up flow.
- Re-run `amfa/demo/regression.py` and confirm the report is unchanged with the ladder off.

## Review focus
1. A ladder can never make a plan weaker than it would be without one. The property test in Task 2 checks this.
2. Removing an extra check is never immediate and never possible without a fresh proof (Task 3).
3. Customers never see T-levels, scores or thresholds, only the three labels.
4. A customer whose chosen extra can't run is not held for review.

## Open questions
1. **What does the ladder key on?** (a) Threat tier (recommended: it's what actually drives the checks, and amount already feeds into it). (b) The bank's amount bands (Low / Medium / High). (c) Both, with the stricter one winning. (c) is more UI and more to explain.
2. **May customers move the code out of first place?** Today the code always goes first because it's sent when the session starts. Recommended: the code (or device key) stays first, and customers order the rest.
3. **Must everything chosen be set up at sign-up?** Recommended: no. The chosen methods are set up now; anything skipped can be added later and doesn't count until it's set up. This keeps the "progressive setup" principle (decision.md 2.1).
