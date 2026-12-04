"""The five-account presentation seed (`scripts/seed_demo.py --presentation`): a past and a day of console data, but nothing the presenter
enrols themselves (typing, face, voice, authenticator)."""
import uuid
from dataclasses import replace
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from amfa.core import db, factors
from amfa.demo import activity as A
from amfa.demo import personas as P
from amfa.demo import regression as R
from amfa.engine.policy import TenantPolicy
from amfa.engine.risk import scorer, train


def daytime() -> float:
    local = datetime.now(P.TZ)
    at = local.replace(hour=11, minute=0, second=0, microsecond=0)
    return (at - timedelta(days=1) if at > local else at).timestamp()


@pytest.fixture(scope="module")
def seeded():
    try:
        scorer.active()
    except Exception:
        train.run(customers=3000, search=[train.SEARCH[0]], seeds=1, force=True)
        scorer._load.cache_clear()
    db.migrate()
    with db.session() as s:
        tenant = db.Tenant(id=f"tn_{uuid.uuid4().hex[:12]}", name="Presentation Bank", slug=f"p{uuid.uuid4().hex[:8]}",
                           policy=TenantPolicy().model_dump(mode="json"))
        s.add(tenant)
        s.flush()
        R.learn_known(s, tenant)
        original, now = factors.ueba, daytime()
        factors.ueba = R.stub_behaviour()
        try:
            seen = tuple(P.persona(u) for u in P.PRESENTATION)
            for p in seen:
                P.seed_amfa(s, tenant, replace(p, typing=False, authenticator=False), now=now)
            out = A.seed_activity(s, tenant, seen, now=now, lend=("UEBA", "FACE", "VOICE"))
            yield s, tenant, out
        finally:
            factors.ueba = original
            s.rollback()


def test_the_console_has_two_cases_to_decide_and_two_already_decided(seeded):
    s, tenant, out = seeded
    by = {st: sorted(c.customer_id for c in s.execute(select(db.ReviewCase).where(db.ReviewCase.tenant_id == tenant.id, db.ReviewCase.status == st)).scalars())
          for st in ("OPEN", "APPROVED", "REJECTED")}
    assert by["OPEN"] == ["cu_demo_pooja", "cu_demo_vikram"], by
    assert by["APPROVED"] and by["REJECTED"]
    assert out["decisions"] >= 12


def test_nothing_is_enrolled_that_the_presenter_is_to_enrol_themselves(seeded):
    s, tenant, _ = seeded
    # Scoped to this tenant: other tests in the suite share the database and leave their own enrolments behind.
    mine = lambda m: select(func.count()).select_from(m).join(db.Customer, db.Customer.id == m.customer_id).where(db.Customer.tenant_id == tenant.id)
    assert s.execute(mine(db.Enrollment)).scalar_one() == 0
    assert s.execute(mine(db.TotpCredential)).scalar_one() == 0


def test_the_history_shows_the_full_ladder_of_checks(seeded):
    s, tenant, _ = seeded
    asked = set(s.execute(select(db.Attempt.factor).join(db.AuthSession, db.AuthSession.id == db.Attempt.session_id)
                          .where(db.AuthSession.tenant_id == tenant.id)).scalars())
    assert {"OTP", "UEBA", "FACE", "VOICE"} <= asked


pytestmark = pytest.mark.slow    # trains a model from scratch: run with  pytest -m slow
