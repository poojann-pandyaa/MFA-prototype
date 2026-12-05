"""A bank's own band edges, from the core's side: what the console shows, what the band switch reports, and that nobody alone can move
an edge (not a plain policy save, not the relaxing request: an edge change has its own two-person change)."""
import time
import uuid

import pytest
from sqlalchemy import select

from amfa.core import band_gate, db
from amfa.core.api_tenant import apply_policy
from amfa.common.web import ApiError
from amfa.engine.policy import BandGate, CollectionPolicy, TenantPolicy

VERSION = "risk-test-v1"
SMALL_GATE = BandGate(minGenuine=2_000, minFraud=50, minWeeks=4, passingEvaluations=4)
BIG_BANK = [50_000_00, 1_00_000_00, 3_00_000_00]


@pytest.fixture(autouse=True)
def one_model_decides(monkeypatch):
    monkeypatch.setattr(band_gate, "active_version", lambda: VERSION)


def _policy(edges=None, enabled=True):
    kw = {} if edges is None else {"edgesMinor": edges}
    return TenantPolicy(collection=CollectionPolicy(enabled=enabled, gate=SMALL_GATE, topGate=SMALL_GATE, **kw))


def _bank(edges=None):
    db.migrate()
    with db.session() as s:
        t = db.Tenant(id=f"tn_{uuid.uuid4().hex[:12]}", name="E", slug=f"e{uuid.uuid4().hex[:8]}",
                      policy=_policy(edges).model_dump(mode="json"))
        s.add(t)
    return t.id


def _stored(tid) -> TenantPolicy:
    with db.session() as s:
        return TenantPolicy.model_validate(s.get(db.Tenant, tid).policy)


# ---- the console and what the band switch reports ------------------------------------------------------------------------------

def test_the_console_shows_each_band_at_the_banks_own_edges():
    tid = _bank(BIG_BANK)
    with db.session() as s:
        v = band_gate.view(s, tid, _stored(tid))
    assert [b["label"] for b in v] == ["₹0–50,000", "₹50,000–1 lakh", "₹1 lakh–3 lakh", "₹3 lakh and above"]
    assert [(b["fromMinor"], b["belowMinor"]) for b in v] == [(0, 50_000_00), (50_000_00, 1_00_000_00),
                                                              (1_00_000_00, 3_00_000_00), (3_00_000_00, None)]


def test_a_bank_on_the_defaults_reads_exactly_as_before():
    tid = _bank()
    with db.session() as s:
        v = band_gate.view(s, tid, _stored(tid))
    assert [b["label"] for b in v] == ["₹0–2,000", "₹2,000–10,000", "₹10,000–1 lakh", "₹1 lakh and above"]


def test_the_band_switch_names_the_banks_own_band_when_it_sends_one_back():
    tid = _bank(BIG_BANK)
    now = time.time()
    with db.session() as s:
        band_gate.evaluate(s, tid, _stored(tid), now)          # grading tells the band data which edges it is sorted by
        st = s.get(db.BandGateState, (tid, 3))
        st.state, st.model_version = "MODEL", VERSION
    with db.session() as s:
        assert band_gate.fallback(s, tid, 3, "a test", now)
    with db.session() as s:
        msg = s.execute(select(db.SecurityEvent.message).where(db.SecurityEvent.tenant_id == tid,
                                                                db.SecurityEvent.kind == "BAND_SWITCH_FALLBACK")).scalar_one()
    assert msg.startswith("₹3 lakh and above: back to the rules")


# ---- nobody alone moves an edge -----------------------------------------------------------------------------------------------

def test_a_plain_policy_save_cannot_move_an_edge_not_even_for_a_platform_operator():
    tid = _bank()
    moved = _policy(BIG_BANK)
    for platform in (False, True):
        with pytest.raises(ApiError) as e:
            apply_policy(tid, moved, "test", None, platform=platform)
        assert e.value.status_code == 409 and e.value.code == "BAND_EDGES_TWO_PERSON"
    assert _stored(tid).collection.edges() == (2_000_00, 10_000_00, 1_00_000_00)


def test_a_policy_save_that_keeps_the_edges_goes_through():
    tid = _bank(BIG_BANK)
    p = _policy(BIG_BANK)
    p.collection.dailyRowsPerCustomer = 5                     # not relaxing: fewer rows a day
    apply_policy(tid, p, "test", None)
    stored = _stored(tid)
    assert stored.collection.dailyRowsPerCustomer == 5 and list(stored.collection.edgesMinor) == BIG_BANK


def test_the_relaxing_request_cannot_carry_an_edge_change():
    tid = _bank()
    relaxed = _policy(BIG_BANK, enabled=False).collection.model_dump(mode="json")
    with db.session() as s:
        with pytest.raises(band_gate.GateError) as e:
            band_gate.request_policy(s, tid, relaxed, "op_1")
    assert e.value.code == "EDGES_CHANGE"
