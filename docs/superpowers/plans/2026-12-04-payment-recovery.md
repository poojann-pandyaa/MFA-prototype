# Payment Recovery and Duplicate Submissions: Plan

**Goal:** when the demo bank loses the core's reply, or restarts, while settling an approved action, it never applies
the action twice and finishes it on the next check if it is still valid. A fingerprint confirmation sent twice
advances the MFA session once, and the second request gets a clear 409.

**Status:** built (2026-12-04), after review the same day. Both tests fail without their fix and pass with it.

**Scope:** the demo bank's `settle` and its two clients' status display; one exception handler in the core's
`orchestrator.submit`; two tests. No change to the core's API or the SDK.

---

## What happens today

### Payments

1. `_start` saves the action as `AWAITING_VERIFICATION` before MFA begins (`examples/demo_bank/bank.py`, `_start`).
   The bank already has a durable record of the action.
2. After MFA, `settle` fetches the proof, verifies it offline, then asks the core to consume it (`verify_proof`,
   `consume=True`). The core marks the proof used and the transaction `CONSUMED`.
3. Only then does the bank run the action's `apply` and save.

The gap lies between steps 2 and 3. If the core consumes the proof but the bank never gets the reply (a dropped
connection, a timeout, or the bank process stopping), `apply` never runs:

- `/complete`, the request the clients wait on right after MFA, fails with a 500. The network error from `httpx` is
  not an `AmfaError`, so nothing catches it.
- On the next check, the core reports `CONSUMED`. `settle` expects only `AUTHORIZED`, so it marks the action `FAILED`
  with "unexpected state CONSUMED".

**Result today:** the customer approved ₹500, no money moved, and the app says it didn't go through. This is not a
double debit. The system already fails safe, and the gap is that it never finishes.

### Duplicate submissions

`AuthSession` and `Transaction` use SQLAlchemy's version check (`version_id_col` in `amfa/core/db.py`), so every update
is `UPDATE … WHERE version = N`. When two submissions race, the second one's update of the session matches no row and
raises `StaleDataError`, and the database session rolls back. No double transition can be saved. This holds on
Postgres and SQLite, and for cancel and the expiry sweep too.

The gap is in how a lost race is reported. `submit` catches `StaleDataError` only around its final `s.flush()`
(`amfa/core/orchestrator.py`). The ORM flushes pending writes automatically before any query. Several steps write to
the session and then query before that point: setting `device_checked`, the factor checks, and `_resolve`, which
issues the proof and records learning data. A lost race in any of those surfaces as an unhandled 500 instead of
409 `CONCURRENT_SUBMISSION`. The rollback is still correct.

There is also no test that proves any of this.

---

## The plan

### Fix 1: Finish a consumed action instead of failing it (demo bank)

In `settle`, for every action kind:

1. After the offline proof check passes, set the action to `SETTLING`, store the checks the proof names
   (`confirmedWith`, from the verified claims' `amr`), and **save to the state file**. Only then call the core to
   consume the proof.
2. If the consume call raises (a network error, or an error response from the core), its outcome is unknown. Return
   the saved `SETTLING` action instead of raising, so `/complete` answers 200 with `SETTLING`.
3. When the core reports `CONSUMED` and the action is `SETTLING`, run `apply` under the existing bank lock, set `DONE`
   (or `FAILED` with `apply`'s reason), and save. The local effect and the final status are written together in one
   atomic file replace.
4. When the core reports `CONSUMED` and the action is **not** `SETTLING`, keep today's behaviour: `FAILED`.
5. When the action is `SETTLING` and the core still reports `AUTHORIZED` (the consume never reached the core), carry
   on as normal: fetch a fresh proof and consume it.

In `/api/activity`:

6. Re-settle every `SETTLING` action, not only those among the 10 newest. The 10-newest refresh stays as it is for
   other unfinished actions.
7. Widen its `except AmfaError` to also catch `httpx.HTTPError`, so the screen still loads while the core is
   unreachable.

In the clients:

8. **Web:** add `SETTLING: ["Finishing", "warn"]` to `STATUS` in `static/js/ui.js`. On the result screen, show
   "Finishing your payment" and poll it the same way `UNDER_REVIEW` is polled. The poll loads `/api/activity`, which
   re-settles it, so the screen moves to Done as soon as the core answers.
9. **Android:** add a `SETTLING` case to `outcomeFor` and the status label in `logic/Logic.kt`: "Finishing. Check
   Activity in a moment." The result screen does not poll; the customer sees the outcome in Activity, which
   re-settles on load.

### Fix 2: Report a lost race as 409, and prove it (core)

10. Move the `StaleDataError` handler in `orchestrator.submit` so it covers the whole submission, not only the final
    flush: put today's body in `_submit`, and have `submit` call it and flush inside one
    `try … except StaleDataError` that raises 409 `CONCURRENT_SUBMISSION`. The `ApiError` then leaves the
    `db.session()` block, which rolls back.
11. Add the regression test below.

No row lock.

---

## What this guarantees

- **No action is applied twice.** It is either `DONE` on disk with its effect, or not applied.
- **It finishes on the next check, if it is still valid.** The next check is the result screen's poll, the home or
  Activity screen loading, or the webhook. Still valid means `apply` accepts it then: for a transfer or bill there
  must still be enough balance and daily limit left. Otherwise the action ends `FAILED` with the reason, and the
  customer is not charged.
- **How strong that is depends on where the effect happens:**

| Kinds | Where `apply` acts | Guarantee |
|---|---|---|
| transfer, bill, payee, limit, password, device | only the bank's own state | exactly once: the effect and `DONE` are written in the same file replace |
| contact | bank state, then a core update that can safely repeat (PATCH) | exactly once for the bank; the repeated core update is harmless |
| nocheck, helper, ladder | a separate core call that accepts each approved transaction only once (`bypassUsed`, `helperUsed`, `ladderUsed`) | at most once, enforced by the core. One edge: if the core accepted the call but the bank stopped before saving, the retry gets 409 and the action ends `FAILED`, though the change exists at the core (for a helper, the code is lost and the customer removes and re-adds the helper). Today the same crash gives the same result. |

---

## Why this way

**Why a `SETTLING` marker, saved before consuming.** It is a record of intent, written before the one step that
cannot be undone. On recovery, `CONSUMED` alone says "someone used this proof". `CONSUMED` + `SETTLING` says "this
bank decided to settle it and asked for the proof to be used". The bank then finishes only what it chose to finish.

**Why recover every kind, not only transfers and bills.** A review suggested limiting recovery to transfers and bills,
because some kinds call the core from `apply` and a separate call can't share the bank's file write. That is true of
the *guarantee*, so the table above states it per kind. But restricting *recovery* would make things worse:

- Payee, limit, password and device changes are as local as a debit, so they get the full exactly-once guarantee.
- For nocheck, helper and ladder, the likeliest failure is a lost consume reply, where `apply` never ran. Recovering
  them finishes them correctly. Leaving them out keeps today's `FAILED` for an action the customer approved.
- In the rare crash after the core accepted the call, the core's one-use check stops a second effect, and the result
  is the same as today.
- It needs no per-kind branch in `settle`.

**Why `/complete` returns `SETTLING` instead of an error.** The clients wait on `/complete` before showing a result.
When the consume outcome is unknown, `SETTLING` is the truth: the bank has saved its intent and will finish on the
next check. An error would tell the customer the payment failed while it may be about to complete.

**Why `SETTLING` is checked apart from the 10-newest limit.** A stuck action can sit below newer ones if the customer
starts other payments while the core is unreachable. Recovery must not depend on its position in the list.

**Why widen the 409 handler instead of adding a row lock.** The version check already prevents the double transition.
The only defect is that a lost race can surface as a 500. One wider `try` fixes that for every factor. A row lock
would need a Postgres-only test setup (the suite runs on SQLite, where row locks do nothing), would hold a lock through
slow face and voice checks, and could deadlock with cancel and the expiry sweep.

### Alternatives considered

| Option | Why not |
|---|---|
| Make consume idempotent in the core, so a second consume by the same bank returns valid | Weakens the single-use proof for every bank that integrates, and that is the product's core guarantee. Moves deduplication onto each bank. |
| Debit first, consume second, reverse the debit if consume fails | Needs reversals written and tested, and a debit visible before approval is final. More code, more ways to fail. |
| No marker: finish any action the core reports as `CONSUMED` | Simpler, but the bank would apply actions it never recorded deciding to settle, trusting that nothing else ever uses its key. The marker is about five lines. |
| Recover only transfers and bills | See above: worse outcomes for the other kinds, and more code. |
| A database or outbox table in the demo bank | The state file is already written atomically and the bank runs as one process. Revisit only if the bank runs as several processes. |
| A Postgres row lock on factor submission | See above. |

---

## Tests

1. **Lost reply, restart, retry** (`tests/core/test_customer_app.py`). Approve a ₹500 transfer. Patch
   `bank.AMFA.verify_proof` to call the real one and then raise `httpx.ReadTimeout`, so the core consumes the proof
   but the bank never hears back. Assert `/complete` returns 200 with status `SETTLING` and the balance unchanged.
   Point the bank at a temporary state file, then rebuild `CUSTOMERS` and `ACTIONS` from it, as at startup. Load
   `/api/activity` twice. Expect the action `DONE`, `confirmedWith` filled in, and the balance down by exactly ₹500.
2. **Lost race on the same fingerprint challenge** (core test). Open two database sessions. In each, load the
   `AuthSession` and the `Challenge` *before either submits*, so the second really races the first; otherwise it
   would only find the challenge already used and never reach the version check. Hold a reference to each
   session's challenge: the identity map keeps rows weakly, and a dropped one is read again, fresh. The session is
   set to a single `DEVICE` step and the phone's signature check is stubbed; neither is under test. Submit it in the
   first and commit. Submit the same challenge in the second. Assert that it raises 409 `CONCURRENT_SUBMISSION`, and
   that the saved checklist shows the step passed once, with one attempt.

---

## Out of scope

- The bank keeps the 100 newest actions per customer. If 100 newer actions arrive while one is stuck in `SETTLING`,
  it is dropped. That is not realistic for the demo.
- Tenant cancel has no `StaleDataError` handler, so a cancel that loses a race returns 500. The rollback is correct
  and no state is wrong.
- Running the demo bank as more than one process. That would need shared storage, which this plan does not add.

---

## Review notes (2026-12-04)

| Review point | Outcome |
|---|---|
| 1. Limit recovery to transfers and bills | Partly taken. The guarantee is now stated per kind. Recovery stays on for every kind, for the reasons above. |
| 2. Decide what the customer sees when the reply is lost | Taken. `/complete` returns the saved `SETTLING` action; the web result screen shows "Finishing" and polls; Android shows "Finishing" and the outcome appears in Activity. |
| 3. Qualify "always completes exactly once"; the 10-newest limit | Taken. The goal and guarantee are reworded, and `SETTLING` actions are re-settled whatever their position. |
| 4. Fix the duplicate-submission claims and test | Taken. The first draft's wording ("the device-key branch returns early") meant the unproven-device-key escalation inside `submit`, not the `DEVICE` factor; it was ambiguous and is gone. The real gap is that automatic flushes before the handler, including in `_resolve`, surface a lost race as a 500. The handler now covers the whole submission, and the test preloads both rows in both sessions. |
