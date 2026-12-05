"""Sorting a bank's stored rows again when its band edges change, so collecting continues from the data already collected instead of
starting again. Inside the core and through the band service alike.

What must hold:
  - a row whose payment the core still holds goes to the band its 24-hour total falls in at the new edges, worked out exactly as at
    decision time; only (link, band) pairs leave the core, never an amount
  - a row whose payment is gone keeps counting only if its whole old range lies in one new band; otherwise it is deleted, never
    guessed into a band
  - labels still reach their rows afterwards; the rows' other fields are untouched
  - nothing is half-applied: the band data is either all at the old edges or all at the new
  - a payment decided before the change but settling after it lands in its band at the new edges
  - a row sorted by other edges than the band data's is never stored as it is; the core sorts the data and sends it again
  - rows waiting in the outbox are sorted too"""
import time
import uuid
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from amfa.bands import db as bdb
from amfa.bands import engine, remote
from amfa.bands import store as band_store
from amfa.core import band_gate, db, learning_store
from amfa.engine.policy import BandGate, CollectionPolicy, TenantPolicy
from amfa.engine.risk.collection_bands import DEFAULT_EDGES_MINOR, band_of
from tests.core import bands_remote as R

IST = ZoneInfo("Asia/Kolkata")
DAY = 86_400.0
NOW = datetime(2026, 11, 18, 14, 30, tzinfo=IST).timestamp()
V1 = "risk-20261117-v1"
MIN = BandGate(minGenuine=2_000, minFraud=50, minWeeks=4, passingEvaluations=4)
DEFAULT = DEFAULT_EDGES_MINOR                              # 2k, 10k, 1 lakh
BIG = (50_000_00, 1_00_000_00, 3_00_000_00)                # 0-50k, 50k-1L, 1L-3L, 3L+
SMALL = (2_000_00, 10_000_00, 50_000_00)                   # 0-2k, 2k-10k, 10k-50k, 50k+
RUPEE = 100
# the 24-hour totals of the payments in these tests, in rupees: one or more in every band at every set of edges
TOTALS = [500, 1_999, 2_000, 7_500, 10_000, 30_000, 49_999, 50_000, 75_000, 99_999, 1_00_000, 2_00_000, 3_00_000, 8_00_000]


@pytest.fixture(autouse=True)
def one_model_decides(monkeypatch):
    monkeypatch.setattr(band_gate, "active_version", lambda: V1)


@pytest.fixture(params=["local", "remote"])
def where(request, monkeypatch):
    """Where the band data lives: the core's own database, or the band service's own database behind signed calls."""
    db.migrate()
    if request.param == "local":
        yield SimpleNamespace(mode="local", session=db.session)
        return
    R.start(monkeypatch)
    try:
        yield SimpleNamespace(mode="remote", session=bdb.session)
    finally:
        R.stop()


def _policy(edges=DEFAULT):
    return TenantPolicy(collection=CollectionPolicy(enabled=True, gate=MIN, topGate=MIN, edgesMinor=list(edges),
                                                    dailyRowsPerCustomer=50))


@pytest.fixture
def bank():
    db.migrate()
    with db.session() as s:
        t = db.Tenant(id=f"tn_{uuid.uuid4().hex[:12]}", name="R", slug=f"r{uuid.uuid4().hex[:8]}",
                      policy=_policy().model_dump(mode="json"))
        s.add(t)
        s.flush()
        c = db.Customer(id=f"cu_{uuid.uuid4().hex[:12]}", tenant_id=t.id, external_ref=f"ref{uuid.uuid4().hex[:10]}")
        s.add(c)
    return t.id, c.id


def pay(tenant_id, cust_id, total_rupees, *, edges=DEFAULT, at=None, record=True, status="AUTHORIZED", held=False):
    """A payment decided with this 24-hour total at [edges], as the core stores it; recorded as a row once settled (if [record])."""
    at = at or time.time() - 3 * DAY
    exposure = None if total_rupees is None else total_rupees * RUPEE
    view = {"band": band_of(exposure, edges), "rulesLevel": "T1", "modelLevel": "T1", "payeeKind": "KNOWN", "deviceKind": "KNOWN",
            "hardSign": False, "mode": "COLLECTING", "modelVersion": V1, "edges": list(edges)}
    tid = f"txn_{uuid.uuid4().hex[:12]}"
    with db.session() as s:
        s.add(db.Transaction(id=tid, tenant_id=tenant_id, customer_id=cust_id, external_id=f"ext-{tid}", idempotency_key=tid,
                             request_hash="x", type="TRANSFER", amount_minor=min(exposure or 1_000_00, 1_000_00), currency="INR",
                             payee_ref="P", payee_display="P", channel="MOBILE", status=status, created_at=at))
        s.flush()
        s.add(db.Decision(plan_id="p", tenant_id=tenant_id, transaction_id=tid, customer_id=cust_id,
                          context={"transaction": {"exposureMinor": exposure}}, preview={}, plan={"bandView": view},
                          source="model", floor="L2", floor_applied=False, risk_band="LOW", reasoning="", counterfactual="",
                          latency_ms=1, policy_version=1, decided_at=at))
        s.flush()
        if record:
            row = learning_store.record(s, s.get(db.Transaction, tid), now=at + 60)
            assert (row is None) if held else (row is not None)
    return tid


def row_of(where, txn_id):
    with where.session() as bs:
        return bs.execute(select(engine.LearningRow).where(engine.LearningRow.link == learning_store.link_of(txn_id))).scalars().first()


def rows(where, tenant_id):
    with where.session() as bs:
        return bs.execute(select(engine.LearningRow).where(engine.LearningRow.tenant_id == tenant_id)).scalars().all()


def store_edges(where, tenant_id):
    with where.session() as bs:
        return engine.edges_of(bs, tenant_id)


def set_policy_edges(tenant_id, edges):
    """The bank's policy now carries [edges] (the two-person edge change writes it this way, in the same transaction)."""
    with db.session() as s:
        t = s.get(db.Tenant, tenant_id)
        t.policy = TenantPolicy.model_validate(t.policy | {"collection": t.policy["collection"] | {"edgesMinor": list(edges)}}) \
            .model_dump(mode="json")


def change_edges(tenant_id, old, new):
    with db.session() as s:
        out = band_gate.resort(s, tenant_id, old, new, actor="test")
    set_policy_edges(tenant_id, new)
    return out


def payments(tenant_id, cust_id):
    return {total: pay(tenant_id, cust_id, total) for total in TOTALS}


# ---- rows whose payment the core still holds ------------------------------------------------------------------------------------

@pytest.mark.parametrize("new", [BIG, SMALL])
def test_every_row_goes_to_the_band_its_payment_falls_in_at_the_new_edges(where, bank, new):
    tid, cid = bank
    paid = payments(tid, cid)
    assert {t: row_of(where, x).band for t, x in paid.items()} == {t: band_of(t * RUPEE) for t in TOTALS}
    out = change_edges(tid, DEFAULT, new)
    assert {t: row_of(where, x).band for t, x in paid.items()} == {t: band_of(t * RUPEE, new) for t in TOTALS}
    assert out["dropped"] == 0 and out["fitted"] == 0 and out["moved"] + out["kept"] == len(TOTALS)
    assert store_edges(where, tid) == new


def test_an_unknown_day_total_stays_in_the_top_band(where, bank):
    tid, cid = bank
    x = pay(tid, cid, None)
    assert row_of(where, x).band == 3
    change_edges(tid, DEFAULT, BIG)
    assert row_of(where, x).band == 3


def test_everything_else_about_a_row_is_untouched_and_labels_still_reach_it(where, bank):
    tid, cid = bank
    x = pay(tid, cid, 75_000)
    before = row_of(where, x)
    change_edges(tid, DEFAULT, BIG)
    after = row_of(where, x)
    keep = ("id", "band_vs_usual", "payee_kind", "device_kind", "hour_bucket", "hard_sign", "rules_level", "model_level",
            "model_version", "mode", "outcome", "label", "week_start", "link", "link_expires_at")
    assert {k: getattr(after, k) for k in keep} == {k: getattr(before, k) for k in keep}
    assert (before.band, after.band) == (2, 1)
    with db.session() as s:
        assert learning_store.apply_label(s, x, "FRAUD", "chargeback")
    assert (row_of(where, x).label, row_of(where, x).label_source) == ("FRAUD", "chargeback")


def test_the_edges_can_change_again_and_again_without_losing_a_row_the_core_can_place(where, bank):
    tid, cid = bank
    paid = payments(tid, cid)
    for old, new in ((DEFAULT, BIG), (BIG, SMALL), (SMALL, DEFAULT)):
        change_edges(tid, old, new)
    assert len(rows(where, tid)) == len(TOTALS)
    assert {t: row_of(where, x).band for t, x in paid.items()} == {t: band_of(t * RUPEE) for t in TOTALS}


def test_other_banks_rows_never_move(where, bank):
    tid, cid = bank
    db.migrate()
    with db.session() as s:
        other = db.Tenant(id=f"tn_{uuid.uuid4().hex[:12]}", name="O", slug=f"o{uuid.uuid4().hex[:8]}",
                          policy=_policy().model_dump(mode="json"))
        s.add(other)
        s.flush()
        oc = db.Customer(id=f"cu_{uuid.uuid4().hex[:12]}", tenant_id=other.id, external_ref=f"ref{uuid.uuid4().hex[:10]}")
        s.add(oc)
    theirs = pay(other.id, oc.id, 75_000)
    pay(tid, cid, 75_000)
    change_edges(tid, DEFAULT, BIG)
    assert row_of(where, theirs).band == 2 and store_edges(where, other.id) == DEFAULT


# ---- rows whose payment is gone ------------------------------------------------------------------------------------------------

def _forget_payments(tid):
    """The core no longer holds these payments' decisions (past retention), so it cannot place their rows."""
    with db.session() as s:
        for d in s.execute(select(db.Decision).where(db.Decision.tenant_id == tid)).scalars():
            s.delete(d)


@pytest.mark.parametrize("new, expected", [
    # old band -> new band, or None (deleted): 0-2k and 2k-10k fit in 0-50k; 10k-1L and 1L+ are split by the new edges
    (BIG, {0: 0, 1: 0, 2: None, 3: None}),
    # 0-2k, 2k-10k stay as they are; 10k-1L is split at 50k; 1L+ fits in 50k+
    (SMALL, {0: 0, 1: 1, 2: None, 3: 3}),
])
def test_a_row_that_cannot_be_placed_counts_only_if_its_whole_old_range_fits_one_new_band(where, bank, new, expected):
    tid, cid = bank
    by_band = {0: pay(tid, cid, 500), 1: pay(tid, cid, 7_500), 2: pay(tid, cid, 30_000), 3: pay(tid, cid, 2_00_000)}
    _forget_payments(tid)
    out = change_edges(tid, DEFAULT, new)
    got = {b: (r.band if (r := row_of(where, x)) is not None else None) for b, x in by_band.items()}
    assert got == expected
    assert out["dropped"] == sum(v is None for v in expected.values())


def test_a_row_whose_link_has_expired_is_placed_the_same_way(where, bank):
    tid, cid = bank
    x = pay(tid, cid, 7_500)
    with where.session() as bs:
        engine.expire_links(bs, time.time() + 400 * DAY)
    with where.session() as bs:
        n = bs.execute(select(engine.LearningRow).where(engine.LearningRow.tenant_id == tid)).scalars().all()
        assert len(n) == 1 and n[0].link is None
    change_edges(tid, DEFAULT, BIG)
    with where.session() as bs:
        assert [r.band for r in bs.execute(select(engine.LearningRow).where(engine.LearningRow.tenant_id == tid)).scalars()] == [0]
    assert x


# ---- nothing half-applied ------------------------------------------------------------------------------------------------------

def test_a_resort_from_edges_the_data_is_not_in_is_refused_and_changes_nothing(where, bank):
    tid, cid = bank
    x = pay(tid, cid, 75_000)
    with db.session() as s:
        with pytest.raises(band_gate.GateError) as e:
            band_gate.resort(s, tid, SMALL, BIG)
    assert e.value.code == "EDGES_CHANGED"
    assert row_of(where, x).band == 2 and store_edges(where, tid) == DEFAULT


def test_if_the_band_service_goes_down_midway_nothing_moves(bank, monkeypatch):
    db.migrate()
    R.start(monkeypatch)
    try:
        where = SimpleNamespace(mode="remote", session=bdb.session)
        tid, cid = bank
        x = pay(tid, cid, 75_000)
        real = remote.call

        def down_at_apply(path, body, timeout=10.0):
            if path == "/v1/resort/apply":
                raise remote.BandsUnavailable("down")
            return real(path, body, timeout)
        monkeypatch.setattr(remote, "call", down_at_apply)
        with db.session() as s:
            with pytest.raises(remote.BandsUnavailable):
                band_gate.resort(s, tid, DEFAULT, BIG)
        monkeypatch.setattr(remote, "call", real)
        assert row_of(where, x).band == 2 and store_edges(where, tid) == DEFAULT
        # asked again, it goes through: an unfinished re-sort is simply replaced
        change_edges(tid, DEFAULT, BIG)
        assert row_of(where, x).band == 1 and store_edges(where, tid) == BIG
    finally:
        R.stop()


def test_a_stale_or_foreign_resort_job_cannot_be_applied(where, bank):
    tid, cid = bank
    pay(tid, cid, 75_000)
    with db.session() as s:
        store = band_store.for_session(s)
        assert store.resort_begin(tid, "a" * 32, DEFAULT, BIG, time.time()) is None
        assert store.resort_begin(tid, "b" * 32, DEFAULT, SMALL, time.time()) is None       # replaces the first
        assert store.resort_stage(tid, "a" * 32, [("d" * 64, 1)]) == "NO_RESORT"
        result, _ = store.resort_apply(tid, "a" * 32, time.time())
        assert result == {"error": "NO_RESORT"}


# ---- payments still in flight, and rows sorted by other edges --------------------------------------------------------------------

def test_a_payment_decided_before_the_change_and_settled_after_lands_in_its_new_band(where, bank):
    tid, cid = bank
    x = pay(tid, cid, 75_000, record=False)                  # decided at the default edges: band 2
    change_edges(tid, DEFAULT, BIG)
    with db.session() as s:
        assert learning_store.record(s, s.get(db.Transaction, x), now=time.time()) is not None
    assert row_of(where, x).band == 1                        # 50k-1L at the new edges


def test_a_row_sorted_by_other_edges_is_refused_by_the_band_data(where, bank):
    tid, cid = bank
    pay(tid, cid, 500)
    change_edges(tid, DEFAULT, BIG)
    from tests.core.test_bands_service import fields
    with db.session() as s:
        row, events = band_store.for_session(s).add_row(fields(tid, band=2), time.time(), DEFAULT)
    assert row is None and any(e.get("kind") == engine.STALE_EDGES for e in events)
    with db.session() as s:
        row, events = band_store.for_session(s).add_row(fields(tid, band=2), time.time(), BIG)
    assert row is not None


def test_if_the_band_data_is_behind_the_banks_edges_the_core_sorts_it_before_storing_or_grading(where, bank):
    # the edge change was saved in the core, but its re-sort never reached the band data
    tid, cid = bank
    old = pay(tid, cid, 75_000)
    set_policy_edges(tid, BIG)
    assert store_edges(where, tid) == DEFAULT
    new = pay(tid, cid, 75_000, edges=BIG)                   # recorded: the store refuses it, the core sorts, sends it again
    assert store_edges(where, tid) == BIG
    assert (row_of(where, old).band, row_of(where, new).band) == (1, 1)


def test_grading_never_runs_on_rows_sorted_by_other_edges(where, bank):
    tid, cid = bank
    old = pay(tid, cid, 75_000)
    set_policy_edges(tid, BIG)
    with db.session() as s:
        band_gate.evaluate(s, tid, _policy(BIG), time.time())        # sorts first, then grades
    assert store_edges(where, tid) == BIG and row_of(where, old).band == 1
    with where.session() as bs:                                      # and the band data itself refuses to grade out of step
        assert engine.evaluate(bs, tid, _policy(SMALL).collection, "Asia/Kolkata", V1, None, time.time(), engine.Events()) == {}


# ---- the band service, and the outbox --------------------------------------------------------------------------------------------

def test_rows_waiting_in_the_outbox_are_sorted_too(bank, monkeypatch):
    db.migrate()
    client = R.start(monkeypatch)
    try:
        where = SimpleNamespace(mode="remote", session=bdb.session)
        tid, cid = bank
        with db.session() as s:
            for it in s.execute(select(db.BandOutbox)).scalars():
                s.delete(it)
        remote.mount(R.Down())
        held = {t: pay(tid, cid, t, held=True) for t in (7_500, 75_000, 2_00_000)}
        with db.session() as s:
            assert len(s.execute(select(db.BandOutbox)).scalars().all()) == 3
        remote.mount(client)
        out = change_edges(tid, DEFAULT, BIG)
        assert out["outbox"] == {"moved": 3, "dropped": 0}
        with db.session() as s:
            remote.flush_outbox(s, now=time.time() + 3600)
        assert {t: row_of(where, x).band for t, x in held.items()} == {7_500: 0, 75_000: 1, 2_00_000: 2}
    finally:
        R.stop()


def test_the_band_service_takes_only_links_and_band_numbers(monkeypatch):
    db.migrate()
    client = R.start(monkeypatch)
    try:
        from tests.core.test_bands_service import _signed
        for pairs in ([["not-a-link", 1]], [["a" * 64, 4]], [["a" * 64, 1, 12_345_00]]):
            raw, h = _signed("/v1/resort/stage", {"tenantId": "t", "job": "c" * 32, "pairs": pairs})
            assert client.post("/v1/resort/stage", content=raw, headers=h).status_code == 422
        raw, h = _signed("/v1/resort/stage", {"tenantId": "t", "job": "c" * 32, "pairs": [], "amountMinor": 5})
        assert client.post("/v1/resort/stage", content=raw, headers=h).status_code == 422
    finally:
        R.stop()


def test_the_resort_is_in_the_audit_log(where, bank):
    tid, cid = bank
    pay(tid, cid, 75_000)
    change_edges(tid, DEFAULT, BIG)
    with db.session() as s:
        entries = s.execute(select(db.AuditLog).where(db.AuditLog.tenant_id == tid,
                                                      db.AuditLog.action.in_(("band_edges.resort", "band_edges.resorted")))).scalars().all()
    assert {e.action for e in entries} == {"band_edges.resort", "band_edges.resorted"}
    core = next(e for e in entries if e.action == "band_edges.resort").detail
    assert core["from"] == list(DEFAULT) and core["to"] == list(BIG) and core["moved"] == 1


# ---- the point of it: grading continues from the evidence already collected ---------------------------------------------------------

def test_after_the_change_the_nights_grading_counts_the_evidence_already_collected_in_the_new_bands(where, bank):
    """Weeks of payments collected at the default edges, some reported as fraud. After the bank moves to new edges, the very next
    grading counts every one of them in the band it belongs to now: nothing starts from zero."""
    tid, cid = bank
    now = time.time()
    expect = {b: {"genuine": 0, "fraud": 0} for b in range(4)}
    for i in range(84):
        total = TOTALS[i % len(TOTALS)]
        x = pay(tid, cid, total, at=now - (38 + i % 35) * DAY)          # spread over five weeks, all old enough to be graded
        fraud = i % 6 == 0
        if fraud:
            with db.session() as s:
                assert learning_store.apply_label(s, x, "FRAUD", "chargeback", now=now)
        expect[band_of(total * RUPEE, BIG)]["fraud" if fraud else "genuine"] += 1
    change_edges(tid, DEFAULT, BIG)
    with db.session() as s:
        band_gate.evaluate(s, tid, _policy(BIG), now)
    with where.session() as bs:
        got = {b: {k: (bs.get(engine.BandGateState, (tid, b)).figures or {}).get(k, 0) for k in ("genuine", "fraud")}
               for b in range(4)}
    assert got == expect
    assert sum(v["genuine"] + v["fraud"] for v in got.values()) == 84
