"""The showcase accounts and the day of decisions the admin console starts with (`scripts/seed_demo.py --showcase`), through the real
decision path with a trained risk model. The behaviour service is the regression's stand-in."""
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from amfa.core import db, factors
from amfa.demo import activity as A
from amfa.demo import personas as P
from amfa.demo import regression as R
from amfa.demo.evaluate import evaluate
from amfa.engine.policy import TenantPolicy
from amfa.engine.risk import scorer, train


def daytime() -> float:
    """The most recent 11:00 in the bank's time zone, so the result does not depend on when the suite runs."""
    local = datetime.now(P.TZ)
    at = local.replace(hour=11, minute=0, second=0, microsecond=0)
    return (at - timedelta(days=1) if at > local else at).timestamp()


@pytest.fixture(scope="module")
def showcase():
    try:
        scorer.active()
    except Exception:
        train.run(customers=3000, search=[train.SEARCH[0]], seeds=1, force=True)
        scorer._load.cache_clear()
    db.migrate()
    with db.session() as s:
        pol = TenantPolicy().model_dump(mode="json") | {"familyHelpers": {"enabled": True, "coolingOffHours": 0},
                                                         "customerBypass": {"enabled": True, "maxMinor": 5_000_000, "coolingOffHours": 0}}
        tenant = db.Tenant(id=f"tn_{uuid.uuid4().hex[:12]}", name="Showcase Bank", slug=f"s{uuid.uuid4().hex[:8]}", policy=pol)
        s.add(tenant)
        s.flush()
        R.learn_known(s, tenant)
        original, everyone, now = factors.ueba, P.PERSONAS + P.SHOWCASE, daytime()
        factors.ueba = R.stub_behaviour()
        try:
            for p in everyone:
                P.seed_amfa(s, tenant, p, now=now)
            yield s, tenant, A.seed_activity(s, tenant, everyone, now=now), now
        finally:
            factors.ueba = original
            s.rollback()


def test_the_console_starts_with_held_payments_for_two_reviewers_and_settled_ones(showcase):
    s, tenant, out, _ = showcase
    cases = {st: s.execute(select(func.count()).select_from(db.ReviewCase).where(db.ReviewCase.tenant_id == tenant.id, db.ReviewCase.status == st)).scalar_one()
             for st in ("OPEN", "APPROVED", "REJECTED")}
    assert cases == {"OPEN": 2, "APPROVED": 2, "REJECTED": 2}, cases
    assert out["decisions"] >= 30
    statuses = set(s.execute(select(db.Transaction.status).where(db.Transaction.tenant_id == tenant.id, db.Transaction.id.like("txn_act_%"))).scalars())
    assert {"CONSUMED", "REVIEW", "DENIED", "CANCELLED", "EXPIRED"} <= statuses
    assert set(s.execute(select(db.RiskLabel.source).where(db.RiskLabel.tenant_id == tenant.id)).scalars()) == {"customer_report", "review_verdict"}


def test_every_decision_has_its_session_and_the_biometrics_lent_for_the_history_are_gone(showcase):
    s, tenant, _, _ = showcase
    decided = s.execute(select(db.Transaction).where(db.Transaction.tenant_id == tenant.id, db.Transaction.id.like("txn_act_%"))).scalars().all()
    assert decided and all(s.get(db.AuthSession, t.session_id) is not None for t in decided)
    # Scoped to this tenant: other tests in the suite share the database and leave their own enrolments behind.
    lent = (select(func.count()).select_from(db.Enrollment).join(db.Customer, db.Customer.id == db.Enrollment.customer_id)
            .where(db.Customer.tenant_id == tenant.id, db.Enrollment.factor.in_(("FACE", "VOICE"))))
    assert s.execute(lent).scalar_one() == 0


def test_the_same_payment_at_3_am_is_calmer_for_the_night_nurse_than_for_a_day_customer(showcase):
    s, tenant, _, now = showcase
    risk = lambda u: evaluate(s, tenant, P.persona(u), P.Scenario(u, "3 am", 3_000, payee="new", hour=3), now=now).plan.riskScore
    assert risk("nisha") < risk("asha")


def test_a_payee_on_the_mule_list_is_held_for_a_person_and_the_same_payment_to_an_unflagged_payee_is_not(showcase):
    s, tenant, _, now = showcase
    pooja = P.persona("pooja")
    assert evaluate(s, tenant, pooja, P.Scenario("pooja", "mule", 5_000, payee="BEN-POOJA1", events={"payeeRiskFlag": True}), now=now).review
    assert not evaluate(s, tenant, pooja, P.Scenario("pooja", "clean", 5_000, payee="BEN-POOJA1"), now=now).review


def test_the_controls_already_on_are_in_amfa_and_in_the_bank(showcase):
    s, _, _, _ = showcase
    lakshmi = P.persona("lakshmi")
    assert s.get(db.BypassLimit, "cu_demo_lakshmi").limit_minor == 300_000
    assert s.execute(select(func.count()).select_from(db.TrustedHelper).where(db.TrustedHelper.customer_id == "cu_demo_lakshmi")).scalar_one() == 1
    acct = P.bank_account(lakshmi, "cu_demo_lakshmi", "hash")
    assert lakshmi.helper in acct["devices"] and acct["noCheck"]["limit"] == 300_000
    assert any(x["riskFlag"] for x in P.bank_account(P.persona("pooja"), "cu_demo_pooja", "hash")["payees"].values() if "riskFlag" in x)


pytestmark = pytest.mark.slow    # trains a model from scratch: run with  pytest -m slow
