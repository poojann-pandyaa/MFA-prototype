"""Give the operator console a past: the last day of decisions, check attempts, held payments and what the operators and customers did.

    seed_activity(s, tenant, personas, now=...)      # after seed_amfa; `scripts/seed_demo.py --showcase` does both

Every row comes from the real decision path (the same assemble + decide the API runs, with the customer's seeded history), so the
threat levels, checks and reasons in the console are what AMFA would have decided, not made-up numbers. What the customer then did
(passed, mistyped a code, walked away) and what a reviewer decided is scripted in STORIES and the routine payments below.
Dev and demo only: it writes straight into the database, like personas.seed_amfa.
"""
from __future__ import annotations

import math
import random
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, select

from amfa.core import context_builder, db, orchestrator
from amfa.demo.evaluate import txn_input
from amfa.demo.personas import TZ, Persona, Scenario
from amfa.engine.decide import decide
from amfa.engine.policy import TenantPolicy

REVIEWERS = ("op_demo_reviewer_1", "op_demo_reviewer_2")
HOUR = 3600.0


@dataclass(frozen=True)
class Story:
    user: str
    sc: Scenario
    outcome: str = "ok"      # ok, retry, declined, cancelled, expired, fraud_report, review_open, review_approved, review_rejected
    ago: float = 1.0         # hours before the seed ...
    hour: Optional[int] = None   # ... or the latest moment (at least an hour ago) at this local hour
    note: str = ""           # the reviewer's note, or the customer's reason for a fraud report


def story(user, name, amount, outcome="ok", *, ago=1.0, hour=None, note="", **kw) -> Story:
    return Story(user, Scenario(user, name, amount, **kw), outcome, ago, hour, note)


STORIES: tuple[Story, ...] = (
    story("nisha", "3 am payment, as every night", 700, hour=3),
    story("asha", "3 am payment to someone new", 3_000, "cancelled", hour=3, payee="new"),
    story("rohan", "stolen password, wrong codes", 25_000, "declined", ago=19, payee="new", device="new", network="other", fraud=True),
    story("rohan", "new phone, usual payment", 400, "retry", ago=15, device="new"),
    story("lakshmi", "inside her no-extra-checks limit", 2_400, ago=2.5, payee="BEN-LAKSH1"),
    story("lakshmi", "'KYC update' call, did not make it", 2_500, "fraud_report", ago=13, payee="new",
      note="A caller said my KYC had expired and read me a code."),
    story("kiran", "a lakh to a regular payee", 100_000, "cancelled", ago=11, payee="BEN-KIRAN1"),
    story("kiran", "ten thousand to a regular payee", 10_000, ago=4, payee="BEN-KIRAN1"),
    story("anil", "five lakh to the wholesaler", 500_000, ago=9, payee="BEN-ANIL1"),
    story("farhan", "payroll amount to a stranger", 31_000, "expired", ago=6, payee="new", fraud=True),
    story("suresh", "coached scam payment", 150_000, "review_rejected", ago=8, payee="new", fraud=True,
      note="Called Suresh back on his registered number: a caller posing as bank staff told him to move his savings. Rejected."),
    story("meera", "contact changed, then a big payment", 90_000, "review_approved", ago=5, payee="new", events={"contactChangedAt": 3600},
      note="Called Meera back on the number on file: the deposit for her new flat. Approved."),
    story("pooja", "tailor flagged earlier today", 12_000, "review_rejected", ago=9, payee="BEN-POOJA1", events={"payeeRiskFlag": True}, fraud=True,
          note="The bank's fraud desk confirmed the tailor's account is a mule account. Rejected."),
    story("vikram", "contact changed, then a big payment", 300_000, "review_approved", ago=7, payee="new", events={"contactChangedAt": 3600},
          note="Called Vikram back on the number on file: the deposit on a flat. Approved."),
    story("vikram", "account takeover", 450_000, "review_open", ago=3, payee="new", device="new", network="other", fraud=True,
      events={"simChangedAt": 1200, "contactChangedAt": 900}),
    story("pooja", "payee on the mule list", 18_000, "review_open", ago=1.2, payee="BEN-POOJA1", events={"payeeRiskFlag": True}),
)


def _at(now: float, st: Story) -> float:
    if st.hour is None:
        return now - st.ago * HOUR
    local = datetime.fromtimestamp(now - HOUR, TZ).replace(hour=st.hour, minute=15, second=0, microsecond=0)
    return (local if local.timestamp() <= now - HOUR else local - timedelta(days=1)).timestamp()


def routine(p: Persona, now: float, rng: random.Random) -> list[Story]:
    """A few payments in the last day, as the customer always pays: usual payee, usual amount, usual hours."""
    refs = [x for x in p.payees if not x.risk_flag and x.weight > 0]
    if not refs or not p.typing:       # a customer with only a code is held for a person on every payment: left out of the routine mix
        return []
    out = []
    for _ in range(max(1, min(4, round(p.per_week / 3)))):
        for _try in range(50):
            at = now - rng.uniform(1.5, 22) * HOUR
            if (datetime.fromtimestamp(at, TZ).hour - p.hours[0]) % 24 < p.hours[1] - p.hours[0]:
                break
        payee = rng.choices(refs, [x.weight for x in refs])[0]
        out.append(Story(p.username, Scenario(p.username, "routine", max(20.0, round(rng.lognormvariate(math.log(p.median), p.sigma))),
                                              payee=payee.ref), "ok", (now - at) / HOUR))
    return out


def _attempt(s, sess, factor, status, at, reason=None):
    ok = status == "PASSED"
    s.add(db.Attempt(session_id=sess.id, factor=factor, status=status, score=1.0 if ok else 0.0, threshold=1.0 if factor == "OTP" else 0.6,
                     reason=reason, model_version="delivered-otp" if factor == "OTP" else "demo", latency_ms=40, at=at))


def _walk(s, sess, at, *, upto: Optional[int] = None, retry: bool = False) -> None:
    """The customer does the checks in the plan: each passes (the first after one wrong try when `retry`), the rest are left alone."""
    items = [dict(i) for i in sess.checklist]
    for k, item in enumerate(items[:upto]):
        t = at + 20 * (k + 1)
        if retry and k == 0:
            _attempt(s, sess, item["factor"], "FAILED", t - 8, "OTP_INVALID")
            item["attempts"] = 1
        _attempt(s, sess, item["factor"], "PASSED", t)
        item.update(status="PASSED", attempts=item["attempts"] + 1,
                    result={"status": "PASSED", "score": 1.0, "threshold": 1.0, "failureReason": None, "latencyMs": 40})
    sess.checklist = items


def _consumed(s, txn, sess, at: float) -> None:
    """The bank asked for the proof and acted on it."""
    txn.status, txn.updated_at = "CONSUMED", at
    s.add(db.Proof(jti=f"jti_{uuid.uuid4().hex[:20]}", tenant_id=txn.tenant_id, session_id=sess.id, transaction_id=txn.id,
                   issued_at=at, expires_at=at + 120, consumed_at=at + 2, consumed_by="bank:demo"))


def _end(txn, sess, txn_status: str, session_status: str, resolution: str, at: float) -> None:
    txn.status, txn.updated_at = txn_status, at
    sess.status, sess.resolution, sess.resolved_at = session_status, resolution, at


def record(s, tenant: db.Tenant, p: Persona, st: Story, at: float, n: int, *, now: float, home_ip: str) -> db.Transaction:
    """Decide one payment as of `at` and write it down with the outcome the story gives it."""
    customer = s.get(db.Customer, f"cu_demo_{p.username}")
    policy = TenantPolicy.model_validate(tenant.policy)
    t = txn_input(p, st.sc, now=now, home_ip=home_ip, at=at)
    txn_id = f"txn_act_{p.username}_{n:03d}"
    a = context_builder.assemble(s, tenant, customer, txn_id, t)
    plan = decide(a.ctx, agent=None, features=a.features)
    named = next((x.display for x in p.payees if x.ref == t.payee_ref), None)
    txn = db.Transaction(id=txn_id, tenant_id=tenant.id, customer_id=customer.id, external_id=f"demo-act-{p.username}-{n}", idempotency_key=f"demo-act-{p.username}-{n}",
                         request_hash="demo", type=t.type.value, amount_minor=t.amount_minor, currency="INR", payee_ref=t.payee_ref,
                         payee_display=named or "New payee", channel="MOBILE", status="PENDING_AUTH", facts=dict(a.facts),
                         created_at=at, updated_at=at)
    s.add(txn)
    s.flush()
    s.add(db.Decision(plan_id=plan.planId, tenant_id=tenant.id, transaction_id=txn.id, customer_id=customer.id,
                      context=a.ctx.model_dump(mode="json") | {"_derived": a.derived, "_features": a.features},
                      preview={k: v for k, v in a.preview.items() if k != "userId"}, plan=plan.model_dump(mode="json"), source=plan.source,
                      agent_name=plan.agentName or None, agent_error=plan.agentError, floor=plan.floor.value, floor_applied=plan.policyFloorApplied,
                      risk_band=plan.riskBand.value, escalate=plan.escalate, reasoning=plan.reasoning, counterfactual=plan.counterfactual,
                      latency_ms=plan.latencyMs, policy_version=tenant.policy_version, decided_at=at))
    sess, _ = orchestrator.create_session(s, tenant=tenant, txn=txn, customer=customer, ctx=a.ctx, plan=plan, policy=policy)
    sess.created_at, sess.expires_at, txn.session_id = at, at + 300, sess.id
    s.flush()
    held = plan.escalate == "MANUAL_REVIEW"
    out = st.outcome
    if held and not out.startswith("review"):
        out = "review_open"                 # the engine, not the story, decides that a person looks
    if out.startswith("review") and not held:
        raise ValueError(f"{p.username} / {st.sc.name}: the story says a person reviews it, the engine did not ask for one")

    if held:
        if sess.status != orchestrator.REVIEW:      # the customer does the checks they can, then it goes to the queue
            _walk(s, sess, at)
            passed = ", ".join(i["factor"] for i in sess.checklist if i["status"] == "PASSED")
            sess.status, sess.resolved_at, sess.resolution = orchestrator.REVIEW, at + 90, "REVIEW_AFTER_CHECKS"
            orchestrator._open_review(s, sess, txn, f"{sess.review_reason}; customer passed {passed}")
        txn.status = "REVIEW"
        s.flush()
        case = s.execute(select(db.ReviewCase).where(db.ReviewCase.session_id == sess.id)).scalars().one()
        case.created_at = at + 90
        for ev in s.execute(select(db.SecurityEvent).where(db.SecurityEvent.session_id == sess.id)).scalars():
            ev.at = at + 90
        if out != "review_open":
            ok = out == "review_approved"
            case.status, case.first_approver, case.first_approved_at = "APPROVED" if ok else "REJECTED", REVIEWERS[0], at + 600
            case.resolved_by, case.resolved_at, case.resolution_note = REVIEWERS[1 if ok else 0], at + 900, st.note
            if ok:
                _consumed(s, txn, sess, at + 900)
            else:
                txn.status, txn.updated_at = "DENIED", at + 900
            s.add(db.RiskLabel(tenant_id=tenant.id, transaction_id=txn.id, label="GENUINE" if ok else "FRAUD", source="review_verdict",
                               reason=st.note[:280] or None, reported_at=at + 900))
    elif out in ("ok", "retry", "fraud_report"):
        _walk(s, sess, at, retry=out == "retry")
        _end(txn, sess, "CONSUMED", orchestrator.VERIFIED, None, at + 20 * (len(sess.checklist) + 1))
        _consumed(s, txn, sess, at + 20 * (len(sess.checklist) + 1))
        if out == "fraud_report":
            s.add(db.RiskLabel(tenant_id=tenant.id, transaction_id=txn.id, label="FRAUD", source="customer_report", reason=st.note[:280] or None,
                               reported_at=at + 3 * HOUR))
            s.add(db.SecurityEvent(tenant_id=tenant.id, customer_id=customer.id, session_id=sess.id, severity="HIGH", kind="FRAUD_REPORTED",
                                   message=f"customer_report: transaction {txn.external_id} reported as fraud", at=at + 3 * HOUR))
    elif out == "declined":                 # the checks were failed to the end of their tries
        items = [dict(i) for i in sess.checklist]
        for k in range(2):
            _attempt(s, sess, items[0]["factor"], "FAILED", at + 15 * (k + 1), "OTP_INVALID")
        items[0].update(status="FAILED", attempts=2, result={"status": "FAILED", "score": 0.0, "threshold": 1.0, "failureReason": "OTP_INVALID", "latencyMs": 40})
        sess.checklist = items
        _end(txn, sess, "DENIED", orchestrator.BLOCKED, "FACTOR_FAILED", at + 40)
    elif out == "cancelled":                # the customer did the first check and walked away
        _walk(s, sess, at, upto=1)
        _end(txn, sess, "CANCELLED", orchestrator.BLOCKED, "CANCELLED", at + 60)
    elif out == "expired":
        _end(txn, sess, "EXPIRED", orchestrator.EXPIRED, "TIMEOUT", at + 300)
    else:
        raise ValueError(f"unknown outcome {out!r}")
    s.flush()
    return txn


LENT_DETAIL = {"UEBA": {"inputs": ["touch"], "shapeInputs": ["touch"], "shape": False}}


def seed_activity(s, tenant: db.Tenant, personas: tuple[Persona, ...], *, now: Optional[float] = None, home_ip: str = "127.0.0.1",
                  lend: Optional[tuple[str, ...]] = None) -> dict:
    """Write the day's decisions for these (already seeded) customers, oldest first so each one sees the ones before it.

    A face or voice check can't be faked into a live demo, so the demo customers have no template. For the history only, the customers the
    regression matrix gives a face or voice are treated as having them while the day is decided, then put back: the console shows
    step-ups with those checks, and a live payment by the same customer asks for what they really have. `lend` names the checks to lend
    to everyone instead (the presenter will enrol their own typing, face and voice, so the history shows the full ladder)."""
    now = now or time.time()
    by = {p.username: p for p in personas}
    rng = random.Random("activity")
    stories = [(st, _at(now, st)) for st in STORIES if st.user in by]
    stories += [(st, now - st.ago * HOUR) for p in personas for st in routine(p, now, rng)]
    lent = []
    for p in personas:
        have = {e.factor for e in s.execute(select(db.Enrollment).where(db.Enrollment.customer_id == f"cu_demo_{p.username}")).scalars()}
        wanted = lend if lend is not None else tuple(f for on, f in ((p.face, "FACE"), (p.voice, "VOICE")) if on)
        lent += [db.Enrollment(customer_id=f"cu_demo_{p.username}", factor=f, detail=LENT_DETAIL.get(f, {"model": "history-only"}))
                 for f in wanted if f not in have]
    s.add_all(lent)
    s.flush()
    out = {"decisions": 0, "held": 0}
    try:
        for n, (st, at) in enumerate(sorted(stories, key=lambda x: x[1])):
            txn = record(s, tenant, by[st.user], st, at, n, now=now, home_ip=home_ip)
            out["decisions"] += 1
            out["held"] += txn.status == "REVIEW"
    finally:
        for e in lent:
            s.delete(e)
        s.flush()
    # the last day is now told by the decisions above; the plain history rows of that day would only be a second, emptier copy in the console
    s.execute(delete(db.Transaction).where(db.Transaction.customer_id.in_([f"cu_demo_{u}" for u in by]), db.Transaction.id.like("txn_demo_%"),
                                           db.Transaction.created_at > now - 24 * HOUR))
    return out
