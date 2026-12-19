"""The customer's own check ladder: it adds checks, orders them and picks face or voice; it never takes a check away."""
import itertools

import pytest

from amfa.engine.context import (Band, BehaviouralCtx, Capability, Context, DeviceCtx, Enrollment, Factor, OrgCtx, Policy,
                                 TransactionCtx, TxnType)
from amfa.engine.decide import decide
from amfa.engine.risk import scorer

CALM = {"amount_log": 8.0, "amount_ratio": 1.0, "payee_seen": 3, "device_seen": 12, "payee_age_days": 90, "history_count": 40,
        "amount_vs_payee_avg": 1.0, "spoof_7d": 0, "failed_factors_24h": 0, "payee_risk_flag": 0,
        "sim_changed_hours": None, "contact_changed_hours": None, "password_reset_hours": None}


def ctx(extras=None, order=None, prefer=None, type=TxnType.TRANSFER, enrolled=None, camera=True, required=None, phase="READY",
        device_key=False):
    return Context(userId="cu_1", transactionId="txn_1",
                   transaction=TransactionCtx(amountBand=Band.MEDIUM, exposureBand=Band.MEDIUM, type=type),
                   device=DeviceCtx(), behavioural=BehaviouralCtx(),
                   enrollment=Enrollment(**(enrolled or {}), deviceKey=device_key), capability=Capability(camera=camera),
                   policy=Policy(customerExtras=extras or {}, customerOrder=order or [], preferBiometric=prefer, phase=phase,
                                 smallPaymentCap=False),
                   org=OrgCtx(required=required or []))


@pytest.fixture
def model_says(monkeypatch):
    def say(level):
        stub = scorer.Result(score=.3, raw=.3, level=level, reasons=[("device_seen", 1.0)], version="stub")
        monkeypatch.setattr(scorer, "active", lambda: type("M", (), {"score": lambda self, f: stub})())
    return say


def test_an_extra_for_this_band_is_added(model_says):
    model_says("T0")
    plan = decide(ctx(extras={"LOW": [Factor.VOICE]}), features=CALM)
    assert Factor.VOICE in plan.required and plan.customerAdded == [Factor.VOICE]
    assert "the customer asked for VOICE" in plan.reasoning


def test_an_extra_for_another_band_is_not(model_says):
    model_says("T0")
    plan = decide(ctx(extras={"HIGH": [Factor.VOICE]}), features=CALM)
    assert Factor.VOICE not in plan.required and plan.customerAdded == []


def test_an_extra_that_cannot_run_is_skipped_not_held(model_says):
    model_says("T0")
    plan = decide(ctx(extras={"LOW": [Factor.FACE]}, camera=False), features=CALM)
    assert Factor.FACE not in plan.required and plan.customerDropped == [Factor.FACE] and plan.escalate is None


@pytest.mark.parametrize("level", ["T0", "T1", "T2", "T3"])
def test_no_ladder_ever_makes_a_plan_weaker(model_says, level):
    """Every check the model or the bank asked for stays, and there are never fewer checks. The one thing that can change is the
    filler the legal minimum adds (typing, at the lowest level): a customer's own extra fills that place instead."""
    model_says(level)
    from amfa.engine.risk.threat import RESPONSE
    base = decide(ctx(), features=CALM)
    asked = set(RESPONSE[level])
    picks = [Factor.UEBA, Factor.FACE, Factor.VOICE]
    for n in range(4):
        for combo in itertools.combinations(picks, n):
            for band in ("LOW", "MEDIUM", "HIGH"):
                for order in ([], list(reversed(picks)) + [Factor.OTP]):
                    plan = decide(ctx(extras={band: list(combo)}, order=order), features=CALM)
                    got = set(plan.required)
                    assert asked <= got and len(got) >= len(base.required) and plan.floorMet, (level, band, combo)
                    assert set(base.required) <= got or base.policyFloorApplied, (level, band, combo)


def test_the_highest_level_still_gets_every_check(model_says):
    model_says("T4")
    plan = decide(ctx(extras={"HIGH": [Factor.VOICE]}, prefer=Factor.VOICE), features=CALM)
    assert {Factor.OTP, Factor.UEBA, Factor.FACE, Factor.VOICE} <= set(plan.required)


def test_the_customers_order_is_followed_with_the_code_first(model_says):
    model_says("T3")
    plan = decide(ctx(order=[Factor.VOICE, Factor.FACE, Factor.UEBA]), features=CALM)
    assert plan.sequence() == [Factor.OTP, Factor.VOICE, Factor.FACE, Factor.UEBA]


def test_voice_instead_of_face_when_the_customer_prefers_it(model_says):
    model_says("T2")
    plan = decide(ctx(prefer=Factor.VOICE), features=CALM)
    assert Factor.VOICE in plan.required and Factor.FACE not in plan.required and plan.substituted == {"FACE": "VOICE"}


def test_no_swap_when_the_preferred_one_is_not_set_up(model_says):
    model_says("T2")
    plan = decide(ctx(prefer=Factor.VOICE, enrolled={"voice": False}), features=CALM)
    assert Factor.FACE in plan.required and not plan.substituted


def test_no_swap_of_a_check_the_bank_itself_requires(model_says):
    model_says("T2")
    plan = decide(ctx(prefer=Factor.VOICE, type=TxnType.ADD_BENEFICIARY, required=[Factor.FACE]), features=CALM)
    assert Factor.FACE in plan.required


def test_extras_apply_while_the_model_is_still_learning_the_customer(model_says):
    model_says("T0")
    plan = decide(ctx(extras={"LOW": [Factor.FACE]}, phase="LEARNING", device_key=True), features=CALM)
    assert plan.source == "learning" and Factor.DEVICE in plan.required and Factor.FACE in plan.required
