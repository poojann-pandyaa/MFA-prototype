"""A customer's own check ladder: extra checks for each risk band, the order they are asked in, and face or voice where either would
do (engine/availability.apply_customer_ladder applies it). It can only make a plan stricter, but taking an extra away, or switching
face and voice, is what a fraudster who has taken over the account would want, so:
 * adding an extra or changing the order is immediate and needs only a signed-in customer;
 * removing an extra or changing face/voice needs a PROFILE_CHANGE transaction that passed its checks and whose proof the bank has
   consumed, used once, and starts only after the bank's cooling-off. The additions in the same change start at once;
 * a customer who has never verified a transaction is still signing up and may change it freely: there is nothing to protect yet,
   and the first verified transaction ends this.
"""
from __future__ import annotations

from typing import Optional

from amfa.common.web import ApiError
from amfa.core import db
from amfa.engine.context import Factor
from amfa.engine.policy import TenantPolicy
from amfa.engine.risk.threat import RESPONSE

BANDS = ("LOW", "MEDIUM", "HIGH")
EXTRAS = (Factor.DEVICE, Factor.UEBA, Factor.FACE, Factor.VOICE)
# what the bank asks for at least, per band, for the customer's screen; the model's real plan can ask for more
BANK_MINIMUM = {"LOW": RESPONSE["T0"], "MEDIUM": RESPONSE["T2"], "HIGH": RESPONSE["T3"]}
EMPTY = {"extras": {b: [] for b in BANDS}, "order": [], "preferBiometric": None}


def allowed(policy: TenantPolicy) -> list[str]:
    return [f.value for f in EXTRAS if f in policy.permittedFactors]


def normalise(raw: dict, policy: TenantPolicy) -> dict:
    """Check a ladder the customer sent, and make each band include the one below it (the ladder only climbs)."""
    ok = set(allowed(policy))
    extras, below = {}, []
    for b in BANDS:
        mine = list(dict.fromkeys((raw.get("extras") or {}).get(b) or []))
        bad = [f for f in mine if f not in ok]
        if bad:
            raise ApiError(422, "LADDER_FACTOR", f"this bank does not offer {', '.join(bad)} as an extra check")
        below = list(dict.fromkeys(below + mine))
        if len(below) > policy.customerLadder.maxExtrasPerBand:
            raise ApiError(422, "LADDER_TOO_MANY", f"at most {policy.customerLadder.maxExtrasPerBand} extra checks on each level")
        extras[b] = below
    order = list(dict.fromkeys(raw.get("order") or []))
    if any(f not in ok | {Factor.OTP.value} for f in order):
        raise ApiError(422, "LADDER_ORDER", "the order may only name checks this bank offers")
    pref = raw.get("preferBiometric")
    if pref not in (None, Factor.FACE.value, Factor.VOICE.value) or (pref and pref not in ok):
        raise ApiError(422, "LADDER_BIOMETRIC", "preferBiometric is FACE, VOICE or empty")
    return {"extras": extras, "order": order, "preferBiometric": pref}


def weakens(old: dict, new: dict) -> bool:
    return (old.get("preferBiometric") != new.get("preferBiometric")
            or any(not set(old["extras"].get(b, [])) <= set(new["extras"].get(b, [])) for b in BANDS))


def current(row: Optional[db.CheckLadder], now: float) -> dict:
    if row is None:
        return EMPTY
    if row.pending is not None and row.pending_from is not None and now >= row.pending_from:
        return row.pending
    return row.settings or EMPTY


def for_engine(s, customer_id: str, policy: TenantPolicy, now: float) -> Optional[dict]:
    """What the engine uses; None when the bank has it off or the customer set none."""
    if not policy.customerLadder.enabled:
        return None
    row = s.get(db.CheckLadder, customer_id)
    if row is None:
        return None
    ok = set(allowed(policy))      # the bank may have stopped offering a check since the customer chose it
    cur = current(row, now)
    return {"extras": {b: [Factor(f) for f in cur["extras"].get(b, []) if f in ok] for b in BANDS},
            "order": [Factor(f) for f in cur["order"] if f in ok | {Factor.OTP.value}],
            "preferBiometric": Factor(cur["preferBiometric"]) if cur.get("preferBiometric") in ok else None}


def view(s, customer_id: str, policy: TenantPolicy, now: float) -> dict:
    row = s.get(db.CheckLadder, customer_id)
    cur = current(row, now)
    waiting = row is not None and row.pending is not None and row.pending_from is not None and now < row.pending_from
    cl = policy.customerLadder
    return {"enabled": cl.enabled, **cur, "pending": row.pending if waiting else None,
            "pendingFrom": int(row.pending_from) if waiting else None,
            "bankMinimum": {b: [f.value for f in BANK_MINIMUM[b] if f in policy.permittedFactors] for b in BANDS},
            "allowed": allowed(policy), "maxExtrasPerBand": cl.maxExtrasPerBand, "coolingOffHours": cl.coolingOffHours}


def set_ladder(s, customer: db.Customer, policy: TenantPolicy, raw: dict, txn: Optional[db.Transaction], now: float) -> dict:
    cl = policy.customerLadder
    if not cl.enabled:
        raise ApiError(409, "LADDER_DISABLED", "this bank does not let customers choose their own checks")
    new = normalise(raw, policy)
    row = s.get(db.CheckLadder, customer.id)
    in_force = current(row, now)
    first = not customer.verified_count
    if row is None:
        row = db.CheckLadder(customer_id=customer.id, settings=EMPTY)
        s.add(row)
    if first or not weakens(in_force, new):
        row.settings, row.pending, row.pending_from = new, None, None
    else:
        sess = s.get(db.AuthSession, txn.session_id) if txn is not None and txn.session_id else None
        if (txn is None or txn.customer_id != customer.id or txn.type != "PROFILE_CHANGE" or txn.status != "CONSUMED"
                or (txn.facts or {}).get("ladderUsed") or sess is None
                or now - (sess.resolved_at or 0) > policy.proofTtlSeconds * 5):
            raise ApiError(409, "LADDER_NOT_AUTHORISED", "removing a check needs a fresh, verified profile-change transaction "
                           "for this customer, used once")
        txn.facts = {**(txn.facts or {}), "ladderUsed": True}
        # what only adds starts now; what takes away waits
        row.settings = {"extras": {b: list(dict.fromkeys(in_force["extras"].get(b, []) + new["extras"][b])) for b in BANDS},
                        "order": new["order"], "preferBiometric": in_force.get("preferBiometric")}
        if cl.coolingOffHours == 0:
            row.settings, row.pending, row.pending_from = new, None, None
        else:
            row.pending, row.pending_from = new, now + cl.coolingOffHours * 3600
    row.updated_at = now
    s.flush()
    return view(s, customer.id, policy, now)
