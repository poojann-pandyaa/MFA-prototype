from __future__ import annotations

from .context import (FLOOR_MINIMUM, FRICTION_ORDER, ActionFloor, Band, Context, Factor, Plan, dynamic_factors, strength)

SUBSTITUTES = {
    Factor.FACE: [Factor.VOICE],
    Factor.VOICE: [Factor.FACE],
    Factor.UEBA: [Factor.FACE, Factor.VOICE],
}


def available(f: Factor, ctx: Context) -> bool:
    if f not in ctx.org.permitted:
        return False
    e, c = ctx.enrollment, ctx.capability
    if f is Factor.OTP:
        return e.otp
    if f is Factor.DEVICE:
        return e.deviceKey
    if f is Factor.FACE:
        return e.face and c.camera
    if f is Factor.VOICE:
        return e.voice and c.microphone
    if f is Factor.UEBA:
        # Typing on glass cannot be checked against a keyboard template or the reverse, so UEBA is
        # available only when this kind of device has its own templates.
        return e.keystrokeTouch if c.touch else e.keystroke
    return False


def apply_org_requirements(plan: Plan, ctx: Context) -> Plan:
    for f in ctx.org.required:
        if f not in plan.required:
            plan.required.append(f)
            plan.orgAdded.append(f)
    return plan


OTHER_BIOMETRIC = {Factor.FACE: Factor.VOICE, Factor.VOICE: Factor.FACE}


def apply_customer_ladder(plan: Plan, ctx: Context) -> Plan:
    """The customer's own extras for this risk band, and their pick of face or voice where either would do. Only adds: an extra that
    can't run here is skipped (the plan without it already meets policy), and the swap is between two checks the engine already treats
    as equal (SUBSTITUTES), never of one the bank itself requires."""
    p = ctx.policy
    for f in p.customerExtras.get(plan.riskBand.value, []):
        if f in plan.required:
            continue
        if available(f, ctx):
            plan.required.append(f)
            plan.customerAdded.append(f)
        else:
            plan.customerDropped.append(f)
    pref = p.preferBiometric
    other = OTHER_BIOMETRIC.get(pref)
    if (other in plan.required and pref not in plan.required and other not in ctx.org.required
            and other not in plan.customerAdded and available(pref, ctx)):
        plan.required[plan.required.index(other)] = pref
        plan.substituted[other.value] = pref.value
    return plan


def apply_availability(plan: Plan, ctx: Context) -> Plan:
    resolved: list[Factor] = []
    unmet: list[Factor] = []
    for f in plan.required:
        if f is Factor.OTP and f not in ctx.org.permitted:
            continue
        if available(f, ctx):
            if f not in resolved:
                resolved.append(f)
            continue
        if f is Factor.UEBA and ctx.policy.lowTouch and plan.riskBand is Band.LOW:
            continue   # the quiet typing check can't run: drop it, the floor adds whatever the regulation needs
        alt = next((a for a in SUBSTITUTES.get(f, []) if available(a, ctx)
                    and a not in resolved and a not in plan.required), None)
        if alt is not None:
            resolved.append(alt)
            plan.substituted[f.value] = alt.value
        else:
            unmet.append(f)

    plan.required = resolved
    plan.unmet = unmet
    if unmet and (plan.riskBand is Band.HIGH or ctx.org.reviewOnAnyUnmet):
        plan.escalate, plan.escalateKind = "MANUAL_REVIEW", "UNMET"
        plan.escalateReason = "required factors cannot be assembled: " + \
            ", ".join(f.value for f in unmet)
    return plan


def enforce_floor(plan: Plan, ctx: Context) -> Plan:
    floor = ctx.policy.actionFloor
    plan.floor = floor
    before = len(plan.required)

    dynamic = dynamic_factors(ctx.org.permitted)
    if not any(f in plan.required for f in dynamic):
        pick = next((f for f in dynamic if available(f, ctx)), None)
        if pick is Factor.OTP:
            plan.required.insert(0, pick)
        elif pick is not None:
            plan.required.append(pick)

    candidates = [f for f in FRICTION_ORDER if f not in plan.required and available(f, ctx)]
    needed = FLOOR_MINIMUM[floor]
    if floor is ActionFloor.L4:
        needed = strength(plan.required, ctx.org) + strength(candidates, ctx.org)

    for f in candidates:
        if strength(plan.required, ctx.org) >= needed:
            break
        plan.required.append(f)

    plan.policyFloorApplied = len(plan.required) > before
    plan.floorMet = strength(plan.required, ctx.org) >= min(needed, 4) and any(f in plan.required for f in dynamic)
    if not plan.floorMet and plan.escalate is None:
        plan.escalate, plan.escalateKind = "MANUAL_REVIEW", "FLOOR"
        plan.escalateReason = (f"policy floor {floor.value} needs {needed} factors; only "
                               f"{strength(plan.required, ctx.org)} can run on this device and enrolment")

    first = ctx.policy.customerOrder or plan.order      # the customer's own order wins over the helper's suggestion
    plan.order = [f for f in first if f in plan.required] + [
        f for f in FRICTION_ORDER if f in plan.required and f not in first]
    if Factor.OTP in plan.order:
        plan.order.remove(Factor.OTP)
        plan.order.insert(0, Factor.OTP)
    return plan
