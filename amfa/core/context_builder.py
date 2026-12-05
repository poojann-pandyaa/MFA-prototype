from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import select

from amfa.common import crypto, geo
from amfa.common.contract import FAILED, SPOOF_DETECTED
from amfa.common.crypto import keyed_hash
from amfa.core import bypass, db, factors, helpers, ladder, payee_reputation, peers, phase
from amfa.engine.context import (Band, BehaviouralCtx, Capability, Context, DeviceCtx, Enrollment,
                                 Policy, Segment, TransactionCtx, TxnType)
from amfa.engine.policy import TenantPolicy
from amfa.engine.risk import declared
from amfa.engine.risk import features as risk_features
from amfa.engine.risk.collection_bands import band_of
from amfa.engine.risk.threat import is_routine

HOUR_HISTORY_MIN = 8
HOUR_DEVIATION_UNUSUAL = 3.0


@dataclass
class TxnInput:
    type: TxnType
    amount_minor: int
    currency: str
    payee_ref: str
    channel: str
    device_id: str
    ip: str
    payee_created_at: Optional[float] = None
    device_first_seen: Optional[float] = None
    capability: Optional[dict] = None
    session: Optional[dict] = None
    account_events: Optional[dict] = None
    at: float = field(default_factory=time.time)


@dataclass
class Assembled:
    ctx: Context
    preview: dict
    facts: dict
    derived: dict
    policy: TenantPolicy
    features: dict = field(default_factory=dict)


def device_key(tenant_id: str, device_id: str) -> str:
    return keyed_hash(f"{tenant_id}|{device_id}", "device")


def payee_key(tenant_id: str, payee_ref: str) -> str:
    return keyed_hash(f"{tenant_id}|{payee_ref}", "payee")


def _hour_deviation(hour: int, histogram: list[int]) -> float:
    total = sum(histogram)
    if total == 0:
        return 0.0
    mx = sum(n * math.cos(2 * math.pi * h / 24) for h, n in enumerate(histogram)) / total
    my = sum(n * math.sin(2 * math.pi * h / 24) for h, n in enumerate(histogram)) / total
    conc = math.hypot(mx, my)
    if conc < 1e-9:
        return 0.0
    mean = math.atan2(my, mx)
    this = 2 * math.pi * hour / 24
    diff = abs(math.atan2(math.sin(this - mean), math.cos(this - mean)))
    return diff * 24 / (2 * math.pi) * conc


def contact_channel(customer: db.Customer) -> Optional[str]:
    """"email" or "sms" for the address or number the bank gave, None if it gave none."""
    if not customer.contact_sealed:
        return None
    try:
        return json.loads(crypto.open_(customer.contact_sealed, f"contact|{customer.id}", "contact")).get("channel")
    except Exception:
        return None


def otp_route(s, customer: db.Customer, policy: TenantPolicy) -> Optional[str]:
    """How this customer's one-time code is produced under the bank's policy: "totp" (an authenticator app they
    confirmed), "delivered" (sent to the contact the bank gave) or None (the bank allows neither for them)."""
    methods = {m.value for m in policy.otpMethods}
    cred = s.get(db.TotpCredential, customer.id)
    if cred is not None and cred.confirmed and "authenticator" in methods:
        return "totp"
    if contact_channel(customer) in methods:
        return "delivered"
    return None


def enrollment_of(s, customer: db.Customer, policy: Optional[TenantPolicy] = None) -> Enrollment:
    rows = {e.factor: e for e in s.execute(select(db.Enrollment).where(
        db.Enrollment.customer_id == customer.id, db.Enrollment.status == "ENROLLED")).scalars()}
    ueba = rows.get("UEBA")
    d = (ueba.detail or {}) if ueba else {}
    # Enrolments from before touch support have no "inputs" and are the keyboard set.
    inputs = d.get("inputs", ["keyboard"]) if ueba else []
    shapes = d.get("shapeInputs", ["keyboard"] if d.get("shape") else [])
    return Enrollment(
        otp=(otp_route(s, customer, policy) is not None) if policy is not None else ("OTP" in rows or bool(customer.contact_sealed)),
        face="FACE" in rows,
        voice="VOICE" in rows,
        keystroke="keyboard" in inputs,
        shape="keyboard" in shapes,
        keystrokeTouch="touch" in inputs,
        shapeTouch="touch" in shapes,
    )


def assemble(s, tenant: db.Tenant, customer: db.Customer, txn_id: str, t: TxnInput) -> Assembled:
    policy = TenantPolicy.model_validate(tenant.policy)
    derived: dict = {}
    now = t.at

    band = policy.band_for(t.amount_minor, t.currency)
    dkey = device_key(tenant.id, t.device_id)
    pkey = payee_key(tenant.id, t.payee_ref)
    place = geo.locate(t.ip)

    dev = s.execute(select(db.Device).where(db.Device.customer_id == customer.id,
                                            db.Device.device_key == dkey)).scalars().first()
    trust_s = policy.deviceTrustDays * 86_400
    ours = bool(dev and dev.verified_count >= 1 and now - dev.first_seen >= trust_s)
    bank = bool(t.device_first_seen and now - t.device_first_seen >= max(trust_s, 86_400))
    helper_keys = helpers.active_keys(s, customer.id, now) if policy.familyHelpers.enabled else frozenset()
    helper_device = dkey in helper_keys
    device_known = ours or bank or helper_device   # a family member's phone the customer chose is not a stranger's
    derived["device"] = {"registered": dev is not None, "verifiedUses": dev.verified_count if dev else 0,
                         "ageDays": round((now - dev.first_seen) / 86_400, 1) if dev else None,
                         "bankRegistry": t.device_first_seen is not None, "known": device_known, "helper": helper_device,
                         "keyBound": bool(dev and dev.public_jwk)}

    nets = s.execute(select(db.KnownNetwork).where(db.KnownNetwork.customer_id == customer.id)).scalars().all()
    same_net = any(n.network == place.network for n in nets)
    same_place = place.place_key is not None and any(n.place_key == place.place_key for n in nets)
    location_known = same_net or same_place
    derived["location"] = {"geoip": geo.geoip_available(), "country": place.country,
                           "knownNetwork": same_net, "knownPlace": same_place,
                           "privateAddress": place.private}

    local = datetime.fromtimestamp(now, tz=timezone.utc).astimezone(ZoneInfo(policy.timezone))
    hist = customer.hour_histogram or [0] * 24
    if sum(hist) >= HOUR_HISTORY_MIN:
        dev_h = _hour_deviation(local.hour, hist)
        hour_unusual = dev_h >= HOUR_DEVIATION_UNUSUAL
        derived["hour"] = {"basis": "personal", "localHour": local.hour, "deviation": round(dev_h, 2)}
    else:
        hour_unusual = policy.quietHours.contains(local.hour)
        derived["hour"] = {"basis": "bank quiet hours", "localHour": local.hour}

    if t.payee_created_at is not None:
        age_days = int(max(0.0, now - t.payee_created_at) // 86_400)
        basis = "bank registry"
    else:
        kp = s.execute(select(db.KnownPayee).where(db.KnownPayee.customer_id == customer.id,
                                                   db.KnownPayee.payee_key == pkey)).scalars().first()
        age_days = int((now - kp.first_seen) // 86_400) if kp else 0
        basis = "authorised history" if kp else "never paid before"
    new_payee = age_days < policy.newPayeeDays if t.type in (TxnType.TRANSFER, TxnType.PAYMENT,
                                                             TxnType.ADD_BENEFICIARY) else False
    declared_row = s.get(db.CustomerProfile, customer.id)
    if new_payee and declared_row is not None and pkey in (declared_row.regular_payees or []) and t.type is not TxnType.ADD_BENEFICIARY:
        # a payee the customer named at sign-up and the bank vouched for: known from day one. It never softens a hard sign or a
        # reported payee (those are judged separately); it only stops it counting as a stranger.
        new_payee, basis = False, "declared at sign-up"
    derived["payee"] = {"basis": basis, "ageDays": age_days, "new": new_payee}

    dormant = bool(customer.last_verified_at and
                   now - customer.last_verified_at > policy.dormancyDays * 86_400)

    location_key = place.place_key or f"net:{place.network}"
    facts = {"tenantId": tenant.id, "userId": customer.id, "action": _ueba_action(t.type),
             "amount": t.amount_minor / 100.0, "payeeKey": pkey, "deviceKey": dkey,
             "locationKey": location_key, "channel": t.channel,
             "occurredAt": datetime.fromtimestamp(now, tz=timezone.utc).isoformat()}
    body = dict(facts)
    if t.session:
        body["session"] = t.session
    raw = factors.ueba("/risk/preview", body)
    if raw is None:
        preview = {"band": "HIGH", "status": "UNAVAILABLE", "source": "unavailable",
                   "dimensionsUsed": [], "latencyMs": 0}
    else:
        preview = {**raw, "source": "live"}
    status = preview.get("status", "OK")
    pband = Band(preview.get("band", "HIGH"))
    if status == "INSUFFICIENT_DATA":
        pband = policy.coldStartBehaviouralBand
    behavioural = BehaviouralCtx(band=pband, score=None if preview.get("riskScore") is None
                                 else round(1 - float(preview["riskScore"]), 4),
                                 status=status, dimensionsUsed=preview.get("dimensionsUsed", []),
                                 source=preview.get("source", "live"),
                                 latencyMs=int(preview.get("latencyMs", 0)), dormant=dormant)

    cap = t.capability or {}
    capability = Capability(camera=bool(cap.get("camera", True)),
                            microphone=bool(cap.get("microphone", True)),
                            pointer=bool(cap.get("pointer", t.channel != "MOBILE")),
                            touch=bool(cap.get("touch", False)))

    segment = Segment(customer.segment)
    floor, org = policy.derive(t.type, band, t.amount_minor, t.currency, segment, new_payee)

    ctx = Context(
        userId=customer.id, transactionId=txn_id,
        transaction=TransactionCtx(amountBand=band, isNewBeneficiary=new_payee,
                                   beneficiaryAgeDays=age_days, type=t.type),
        device=DeviceCtx(deviceKnown=device_known, locationKnown=location_known,
                         hourUnusual=hour_unusual, channel=t.channel),
        behavioural=behavioural,
        enrollment=enrollment_of(s, customer, policy).model_copy(update={"deviceKey": bool(dev and dev.public_jwk)}),
        capability=capability,
        policy=Policy(actionFloor=floor, guidance=policy.agent.guidance if policy.agent.enabled else None,
                      smallPaymentCap=policy.smallPaymentCap, lowTouch=policy.lowTouch,
                      smallPaymentEstablishedPayeeFromMinor=policy.smallPaymentEstablishedPayeeFromMinor,
                      phase=phase.current(s, customer, policy, now),
                      learningDailyMinor=policy.learning.dailyLimitMinor if policy.learning.enabled else None,
                      learningNewPayeeMinor=policy.learning.newPayeeLimitMinor if policy.learning.enabled else None),
        org=org,
    )
    facts["network"] = place.network
    facts["placeKey"] = place.place_key

    ev = t.account_events or {}
    cur = risk_features.Event(at=now, hour=local.hour, amount=t.amount_minor / 100.0, type=t.type.value,
                              channel=t.channel, payee=pkey, device=dkey, network=place.network,
                              place=place.place_key, country=place.country)
    rep = None
    if policy.payeeReputation.enabled and t.type.value in risk_features.PAYEE_TYPES:
        rep = payee_reputation.evaluate(s, tenant.id, policy, customer.id, t.payee_ref, pkey, now, t.payee_created_at)
        derived["payeeReputation"] = rep
    profile = risk_features.Profile(
        segment=customer.segment, account_created_at=customer.created_at,
        enrolled_factors=_factors_enrolled(ctx.enrollment),
        device_key_bound=derived["device"]["keyBound"],
        ueba_risk=None if preview.get("riskScore") is None else float(preview["riskScore"]),
        sim_changed_at=ev.get("simChangedAt"), contact_changed_at=ev.get("contactChangedAt"),
        password_reset_at=ev.get("passwordResetAt"),
        payee_risk_flag=bool(ev.get("payeeRiskFlag")) or bool(rep and rep["flag"]),
        declared_typical=declared.typical_of(declared_row.typical_band) if declared_row else None,
        declared_month=declared.month_of(declared_row.month_band) if declared_row else None,
        peer=peers.prior(s, tenant.id, declared_row), helpers=helper_keys)
    history = risk_history(s, customer, now, ZoneInfo(policy.timezone))
    features = risk_features.build(cur, history, profile)
    if policy.routineEasesHighValue and band is Band.HIGH and not new_payee and is_routine(features):
        floor, org = policy.derive(t.type, Band.MEDIUM, t.amount_minor, t.currency, segment, new_payee)
        ctx.policy.actionFloor, ctx.org = floor, org
        derived["routine"] = True
    mine = ladder.for_engine(s, customer.id, policy, now)
    if mine:
        ctx.policy.customerExtras, ctx.policy.customerOrder = mine["extras"], mine["order"]
        ctx.policy.preferBiometric = mine["preferBiometric"]
    exposure = risk_features.exposure_24h(cur, history)
    ctx.transaction.exposureBand = policy.band_for(int(round(exposure * 100)), t.currency)
    ctx.transaction.exposureMinor = int(round(exposure * 100))
    if t.type in (TxnType.TRANSFER, TxnType.PAYMENT, TxnType.CARD_NOT_PRESENT):
        ctx.policy.customerBypassMinor = bypass.limit_for(s, customer.id, policy, t.currency, now)
        if policy.collection.enabled:            # the band switch: the state of this payment's band, read fail-closed
            from amfa.core import band_gate
            edges = policy.collection.edges()
            ctx.policy.bandSwitch, ctx.policy.bandEdgesMinor = True, list(edges)
            ctx.policy.bandState, ctx.policy.bandModelVersion = band_gate.decision_state(
                s, tenant.id, band_of(ctx.transaction.exposureMinor, edges), now)
    return Assembled(ctx=ctx, preview=preview, facts=facts, derived=derived, policy=policy, features=features)


def _factors_enrolled(e: Enrollment) -> int:
    """OTP, face, voice and behaviour (typing or shape) count as one factor each, as in the training data."""
    return int(e.otp) + int(e.face) + int(e.voice) + int(e.keystroke or e.shape)


# a payment whose checks passed: AUTHORIZED until the bank consumes the proof, CONSUMED once it has applied it
VERIFIED = ("AUTHORIZED", "CONSUMED")


def risk_history(s, customer: db.Customer, now: float, tz: ZoneInfo) -> list[risk_features.Event]:
    """The customer's recent transactions as risk-model events, with failed/spoofed attempts."""
    since = now - risk_features.HISTORY_DAYS * 86_400
    txns = s.execute(select(db.Transaction).where(db.Transaction.customer_id == customer.id,
                                                  db.Transaction.created_at >= since)
                     .order_by(db.Transaction.created_at)).scalars().all()
    sessions = [t.session_id for t in txns if t.session_id]
    failed: dict[str, int] = {}
    spoofed: set[str] = set()
    if sessions:
        for sid, status in s.execute(select(db.Attempt.session_id, db.Attempt.status)
                                     .where(db.Attempt.session_id.in_(sessions))):
            if status in (FAILED, SPOOF_DETECTED):
                failed[sid] = failed.get(sid, 0) + 1
            if status == SPOOF_DETECTED:
                spoofed.add(sid)
    out = []
    for t in txns:
        f = t.facts or {}
        place = f.get("placeKey")
        out.append(risk_features.Event(
            at=t.created_at, hour=datetime.fromtimestamp(t.created_at, tz=timezone.utc).astimezone(tz).hour,
            amount=t.amount_minor / 100.0, type=t.type, channel=t.channel, payee=f.get("payeeKey", ""),
            device=f.get("deviceKey", ""), network=f.get("network", ""), place=place,
            country=place.split(":")[0] if place else None, authorized=t.status in VERIFIED,
            failed_factors=failed.get(t.session_id, 0), spoof=t.session_id in spoofed))
    return out


def _ueba_action(t: TxnType) -> str:
    return {TxnType.TRANSFER: "TRANSFER", TxnType.PAYMENT: "PAYMENT",
            TxnType.CARD_NOT_PRESENT: "PAYMENT", TxnType.ADD_BENEFICIARY: "ADD_BENEFICIARY",
            TxnType.CHANGE_LIMIT: "CHANGE_LIMIT"}.get(t, "LOGIN")
