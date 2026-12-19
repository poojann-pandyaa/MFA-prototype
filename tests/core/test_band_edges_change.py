"""Changing a bank's band edges from the admin console: one operator asks, a second, different one approves. On approval the stored
rows are sorted to the new edges, the bands settle, and the bank's policy carries the new edges, as one change. Inside the core and
through the band service alike.

  GET  /admin/api/band-edges                       the edges now, the floor and ceiling, any edge change waiting
  POST /admin/api/band-edges/preview               what a change would do, per band; changes nothing
  POST /admin/api/band-edges/request               first of two people
  POST /admin/api/band-gates/requests/{id}/approve second of two people"""
import time
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from amfa.bands import db as bdb
from amfa.bands import engine, remote
from amfa.core import band_gate, db, learning_store
from amfa.core.app import create_app
from amfa.core.auth import COOKIE, new_operator_session
from amfa.engine.policy import BandGate, CollectionPolicy, TenantPolicy
from amfa.engine.risk.collection_bands import DEFAULT_EDGES_MINOR, band_of
from tests.core import bands_remote as R

DAY = 86_400.0
V1 = "risk-20261117-v1"
MIN = BandGate(minGenuine=2_000, minFraud=50, minWeeks=4, passingEvaluations=4)
DEFAULT = list(DEFAULT_EDGES_MINOR)
BIG = [50_000_00, 1_00_000_00, 3_00_000_00]
BANK_A = [5_000_00, 25_000_00, 1_00_000_00]
RUPEE = 100


@pytest.fixture(autouse=True)
def one_model_decides(monkeypatch):
    monkeypatch.setattr(band_gate, "active_version", lambda: V1)


@pytest.fixture(params=["local", "remote"])
def where(request, monkeypatch):
    db.migrate()
    if request.param == "local":
        yield SimpleNamespace(mode="local", session=db.session)
        return
    R.start(monkeypatch)
    try:
        yield SimpleNamespace(mode="remote", session=bdb.session)
    finally:
        R.stop()


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def _operator(s, tenant_id, role):
    op = db.Operator(id=f"op_{uuid.uuid4().hex[:12]}", tenant_id=tenant_id, email=f"{uuid.uuid4().hex[:10]}@bank.test",
                     password_hash="x", role=role, totp_confirmed=True)
    s.add(op)
    s.flush()
    cookie, csrf = new_operator_session(s, op, "FULL")
    return {"id": op.id, "cookie": cookie, "csrf": csrf}


def _tenant(s):
    t = db.Tenant(id=f"tn_{uuid.uuid4().hex[:12]}", name="E", slug=f"e{uuid.uuid4().hex[:8]}",
                  policy=TenantPolicy(collection=CollectionPolicy(enabled=True, gate=MIN, topGate=MIN, dailyRowsPerCustomer=50))
                  .model_dump(mode="json"))
    s.add(t)
    s.flush()
    s.add(db.Customer(id=f"cu_{t.id}", tenant_id=t.id, external_ref=f"ref{uuid.uuid4().hex[:10]}"))
    s.flush()
    return t.id


@pytest.fixture
def bank():
    db.migrate()
    with db.session() as s:
        tid = _tenant(s)
        other = _tenant(s)
        ops = {"a": _operator(s, tid, "tenant_admin"), "b": _operator(s, tid, "compliance"), "viewer": _operator(s, tid, "analyst"),
               "other_bank": _operator(s, other, "tenant_admin")}
    return tid, ops


def call(client, op, method, path, json=None):
    client.cookies.set(COOKIE, op["cookie"])
    r = client.request(method, f"/admin/api{path}", json=json, headers={"x-csrf-token": op["csrf"]})
    client.cookies.clear()
    return r


def code(r):
    body = r.json()
    return (body.get("error") or body.get("detail") or {}).get("code")


def pay(tenant_id, total_rupees, *, record=True):
    """A payment with this 24-hour total, decided at the bank's edges then, and recorded as a row once it settles."""
    with db.session() as s:
        edges = TenantPolicy.model_validate(s.get(db.Tenant, tenant_id).policy).collection.edges()
    at = time.time() - 3 * DAY
    exposure = total_rupees * RUPEE
    tid = f"txn_{uuid.uuid4().hex[:12]}"
    view = {"band": band_of(exposure, edges), "rulesLevel": "T1", "modelLevel": "T1", "payeeKind": "KNOWN", "deviceKind": "KNOWN",
            "hardSign": False, "mode": "COLLECTING", "modelVersion": V1, "edges": list(edges)}
    with db.session() as s:
        s.add(db.Transaction(id=tid, tenant_id=tenant_id, customer_id=f"cu_{tenant_id}", external_id=f"e{tid}", idempotency_key=tid,
                             request_hash="x", type="TRANSFER", amount_minor=1_000_00, currency="INR", payee_ref="P",
                             payee_display="P", channel="MOBILE", status="AUTHORIZED", created_at=at))
        s.flush()
        s.add(db.Decision(plan_id="p", tenant_id=tenant_id, transaction_id=tid, customer_id=f"cu_{tenant_id}",
                          context={"transaction": {"exposureMinor": exposure}}, preview={}, plan={"bandView": view},
                          source="model", floor="L2", floor_applied=False, risk_band="LOW", reasoning="", counterfactual="",
                          latency_ms=1, policy_version=1, decided_at=at))
        s.flush()
        if record:
            assert learning_store.record(s, s.get(db.Transaction, tid), now=at + 60) is not None
    return tid


def row_band(where, txn_id):
    with where.session() as bs:
        r = bs.execute(select(engine.LearningRow).where(engine.LearningRow.link == learning_store.link_of(txn_id))).scalars().first()
        return None if r is None else r.band


def policy_of(tenant_id):
    with db.session() as s:
        t = s.get(db.Tenant, tenant_id)
        return TenantPolicy.model_validate(t.policy), t.policy_version


def store_edges(where, tenant_id):
    with where.session() as bs:
        return list(engine.edges_of(bs, tenant_id))


def set_state(where, tenant_id, band, state_):
    with where.session() as bs:
        st = bs.get(engine.BandGateState, (tenant_id, band)) or engine.BandGateState(tenant_id=tenant_id, band=band, figures={},
                                                                                     changed_at=time.time())
        st.state, st.model_version, st.streak, st.evaluated_at = state_, V1, 6, time.time()
        bs.merge(st)


def state_of(where, tenant_id, band):
    with where.session() as bs:
        st = bs.get(engine.BandGateState, (tenant_id, band))
        return None if st is None else st.state


def ask(client, op, edges):
    return call(client, op, "POST", "/band-edges/request", {"edgesMinor": edges})


def approve(client, op, request_id):
    return call(client, op, "POST", f"/band-gates/requests/{request_id}/approve")


# ---- seeing the edges, and a preview -------------------------------------------------------------------------------------------

def test_the_console_shows_the_edges_what_may_be_chosen_and_nothing_waiting(client, bank):
    tid, ops = bank
    r = call(client, ops["viewer"], "GET", "/band-edges")
    assert r.status_code == 200
    body = r.json()
    assert body["edgesMinor"] == DEFAULT and body["labels"] == ["₹0–2,000", "₹2,000–10,000", "₹10,000–1 lakh", "₹1 lakh and above"]
    assert (body["floorMinor"], body["topCeilingMinor"], body["pending"]) == (2_000_00, 5_00_000_00, None)


def test_the_preview_says_per_band_what_would_happen_and_changes_nothing(client, bank, where):
    tid, ops = bank
    for total in (1_500, 7_500, 30_000, 75_000, 1_50_000, 4_00_000):
        pay(tid, total)
    set_state(where, tid, 3, "MODEL")
    _, version = policy_of(tid)
    r = call(client, ops["viewer"], "POST", "/band-edges/preview", {"edgesMinor": BIG})
    assert r.status_code == 200, r.text
    bands = r.json()["bands"]
    assert [b["after"] for b in bands] == ["₹0–50,000", "₹50,000–1 lakh", "₹1 lakh–3 lakh", "₹3 lakh and above"]
    assert [b["changed"] for b in bands] == [True, True, True, True]
    assert [b["losesModel"] for b in bands] == [False, False, False, True]
    assert [b["payments"] for b in bands] == ["<10"] * 4                 # small figures are never shown
    # nothing moved
    assert policy_of(tid) == (policy_of(tid)[0], version) and policy_of(tid)[0].collection.edges() == tuple(DEFAULT)
    assert store_edges(where, tid) == DEFAULT and state_of(where, tid, 3) == "MODEL"


def test_the_preview_shows_which_bands_keep_their_state(client, bank):
    tid, ops = bank
    bands = call(client, ops["a"], "POST", "/band-edges/preview", {"edgesMinor": [2_000_00, 10_000_00, 50_000_00]}).json()["bands"]
    assert [b["changed"] for b in bands] == [False, False, True, True]
    assert [b["stateAfter"] for b in bands][:2] == ["kept", "kept"]


@pytest.mark.parametrize("edges, status, err", [
    ([1_000_00, 10_000_00, 1_00_000_00], 422, "EDGES_INVALID"),            # under the Rs 2,000 floor
    ([2_000_00, 10_000_00, 6_00_000_00], 422, "EDGES_INVALID"),            # above the platform's Rs 5 lakh ceiling
    ([10_000_00, 2_000_00, 1_00_000_00], 422, "EDGES_INVALID"),            # not going up
    ([2_000_50, 10_000_00, 1_00_000_00], 422, "EDGES_INVALID"),            # not whole rupees
    (DEFAULT, 409, "EDGES_UNCHANGED"),
])
def test_edges_that_may_not_be_chosen_are_refused_in_plain_words(client, bank, edges, status, err):
    tid, ops = bank
    for path in ("/band-edges/preview", "/band-edges/request"):
        r = call(client, ops["a"], "POST", path, {"edgesMinor": edges})
        assert (r.status_code, code(r)) == (status, err), (path, r.text)


@pytest.mark.parametrize("edges", [[2_000_00, 10_000_00], [2_000_00, 10_000_00, 50_000_00, 1_00_000_00]])
def test_always_four_bands(client, bank, edges):
    tid, ops = bank
    assert call(client, ops["a"], "POST", "/band-edges/request", {"edgesMinor": edges}).status_code == 422


# ---- two people --------------------------------------------------------------------------------------------------------------------

def test_one_asks_a_second_approves_and_then_the_rows_bands_and_policy_all_change_together(client, bank, where):
    tid, ops = bank
    paid = {t: pay(tid, t) for t in (1_500, 7_500, 30_000, 75_000, 1_50_000, 4_00_000)}
    set_state(where, tid, 0, "MODEL")
    _, before = policy_of(tid)
    r = ask(client, ops["a"], BIG)
    assert r.status_code == 200 and r.json()["edgesMinor"] == BIG
    rid = r.json()["id"]
    assert call(client, ops["viewer"], "GET", "/band-edges").json()["pending"]["edgesMinor"] == BIG
    # asking is not doing
    assert policy_of(tid)[0].collection.edges() == tuple(DEFAULT) and store_edges(where, tid) == DEFAULT
    r = approve(client, ops["b"], rid)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "APPROVED" and r.json()["result"]["moved"] >= 1
    policy, after = policy_of(tid)
    assert policy.collection.edges() == tuple(BIG) and after == before + 1
    assert store_edges(where, tid) == BIG
    assert {t: row_band(where, x) for t, x in paid.items()} == {t: band_of(t * RUPEE, BIG) for t in paid}
    assert state_of(where, tid, 0) == "COLLECTING"                     # its range changed: back to the rules
    assert call(client, ops["viewer"], "GET", "/band-edges").json()["pending"] is None
    with db.session() as s:
        upd = s.execute(select(db.AuditLog).where(db.AuditLog.tenant_id == tid, db.AuditLog.action == "policy.update")
                        .order_by(db.AuditLog.id.desc())).scalars().first()
    assert upd.detail["twoPerson"] is True and upd.detail["edges"] == {"from": DEFAULT, "to": BIG}
    assert ops["a"]["id"] in upd.actor and ops["b"]["id"] in upd.actor


def test_the_same_operator_cannot_approve_their_own_request(client, bank, where):
    tid, ops = bank
    rid = ask(client, ops["a"], BIG).json()["id"]
    r = approve(client, ops["a"], rid)
    assert (r.status_code, code(r)) == (409, "FOUR_EYES")
    assert policy_of(tid)[0].collection.edges() == tuple(DEFAULT) and store_edges(where, tid) == DEFAULT


def test_an_operator_who_may_only_read_cannot_ask(client, bank):
    tid, ops = bank
    assert ask(client, ops["viewer"], BIG).status_code == 403


def test_another_banks_operator_can_neither_ask_for_nor_approve_this_banks_change(client, bank):
    tid, ops = bank
    r = call(client, ops["other_bank"], "POST", f"/band-edges/request?tenant={tid}", {"edgesMinor": BIG})
    assert r.status_code in (403, 404)
    assert call(client, ops["other_bank"], "GET", f"/band-edges?tenant={tid}").status_code in (403, 404)
    rid = ask(client, ops["a"], BIG).json()["id"]
    assert approve(client, ops["other_bank"], rid).status_code in (403, 404)
    assert policy_of(tid)[0].collection.edges() == tuple(DEFAULT)


def test_asking_again_replaces_the_waiting_change(client, bank):
    tid, ops = bank
    first = ask(client, ops["a"], BIG).json()["id"]
    second = ask(client, ops["a"], BANK_A).json()["id"]
    assert (approve(client, ops["b"], first).status_code, code(approve(client, ops["b"], first))) == (409, "REQUEST_CLOSED")
    assert approve(client, ops["b"], second).status_code == 200
    assert policy_of(tid)[0].collection.edges() == tuple(BANK_A)


def test_a_change_asked_for_from_edges_that_have_since_changed_is_void(client, bank):
    tid, ops = bank
    stale = ask(client, ops["a"], BIG).json()["id"]
    with db.session() as s:                                   # another edge change went through meanwhile
        r = band_gate.request_edges(s, tid, BANK_A, "op_x")
        r2 = s.get(db.BandSwitchRequest, stale)
        r2.status = "PENDING"                                 # (as if it had been asked for in parallel, not replaced)
    with db.session() as s:
        band_gate.approve(s, r.id, "op_y")
    r = approve(client, ops["b"], stale)
    assert (r.status_code, code(r)) == (409, "EDGES_CHANGED")
    assert policy_of(tid)[0].collection.edges() == tuple(BANK_A)


def test_edges_the_platform_no_longer_allows_by_approval_time_are_refused(client, bank, monkeypatch):
    tid, ops = bank
    rid = ask(client, ops["a"], BIG).json()["id"]
    monkeypatch.setenv("AMFA_BAND_TOP_CEILING_MINOR", str(2_00_000_00))
    r = approve(client, ops["b"], rid)
    assert (r.status_code, code(r)) == (422, "EDGES_INVALID")
    assert policy_of(tid)[0].collection.edges() == tuple(DEFAULT)


def test_a_plain_policy_save_still_cannot_move_an_edge(client, bank):
    tid, ops = bank
    pol, version = policy_of(tid)
    p = pol.model_dump(mode="json")
    p["collection"]["edgesMinor"] = BIG
    r = call(client, ops["a"], "PUT", "/policy", {"policy": p, "expectedVersion": version})
    assert (r.status_code, code(r)) == (409, "BAND_EDGES_TWO_PERSON"), r.text
    assert policy_of(tid)[0].collection.edges() == tuple(DEFAULT)


# ---- nothing half-applied --------------------------------------------------------------------------------------------------------

def test_if_the_band_service_is_down_at_approval_nothing_changes_and_it_can_be_approved_later(client, bank, monkeypatch):
    db.migrate()
    svc = R.start(monkeypatch)
    try:
        where = SimpleNamespace(mode="remote", session=bdb.session)
        tid, ops = bank
        x = pay(tid, 75_000)
        rid = ask(client, ops["a"], BIG).json()["id"]
        remote.mount(R.Down())
        r = approve(client, ops["b"], rid)
        assert (r.status_code, code(r)) == (503, "BANDS_UNAVAILABLE")
        assert policy_of(tid)[0].collection.edges() == tuple(DEFAULT)
        remote.mount(svc)
        assert store_edges(where, tid) == DEFAULT and row_band(where, x) == 2
        assert call(client, ops["viewer"], "GET", "/band-edges").json()["pending"]["id"] == rid
        assert approve(client, ops["b"], rid).status_code == 200
        assert store_edges(where, tid) == BIG and row_band(where, x) == 1
    finally:
        R.stop()


def test_if_saving_the_policy_fails_after_the_band_service_moved_the_core_catches_up(client, bank, monkeypatch):
    """The band service applied the re-sort but the core's own save failed: the band data is ahead of the policy. The next time
    the core looks (a row, or the nightly grading), it sorts the data back to the edges the bank really has."""
    db.migrate()
    R.start(monkeypatch)
    try:
        where = SimpleNamespace(mode="remote", session=bdb.session)
        tid, ops = bank
        x = pay(tid, 75_000)
        with db.session() as s:
            band_gate.resort(s, tid, DEFAULT, BIG)                    # the service moved; the policy was never saved
        assert store_edges(where, tid) == BIG
        y = pay(tid, 75_000)                                          # recorded at the bank's real (default) edges
        assert store_edges(where, tid) == DEFAULT
        assert (row_band(where, x), row_band(where, y)) == (2, 2)
    finally:
        R.stop()


def test_catching_up_reads_the_banks_edges_as_saved_never_a_stale_copy(where, bank):
    tid, _ = bank
    stale = policy_of(tid)[0]                                         # read before the change
    with db.session() as s:
        r = band_gate.request_edges(s, tid, BIG, "op_x")
    with db.session() as s:
        band_gate.approve(s, r.id, "op_y")
    with db.session() as s:
        assert band_gate.ensure_sorted(s, tid, stale) is None         # it does not sort the data back to the stale edges
    assert store_edges(where, tid) == BIG


# ---- after the change ------------------------------------------------------------------------------------------------------------

def test_after_the_change_new_payments_and_payments_in_flight_land_in_their_new_bands(client, bank, where):
    tid, ops = bank
    in_flight = pay(tid, 75_000, record=False)                        # decided at the default edges (band 2), not settled yet
    rid = ask(client, ops["a"], BIG).json()["id"]
    assert approve(client, ops["b"], rid).status_code == 200
    with db.session() as s:
        assert learning_store.record(s, s.get(db.Transaction, in_flight), now=time.time()) is not None
    new = pay(tid, 75_000)                                            # decided at the new edges
    assert (row_band(where, in_flight), row_band(where, new)) == (1, 1)


def test_the_change_is_in_the_audit_log_with_both_operators(client, bank, where):
    tid, ops = bank
    pay(tid, 75_000)
    rid = ask(client, ops["a"], BIG).json()["id"]
    approve(client, ops["b"], rid)
    with db.session() as s:
        actions = {e.action: e for e in s.execute(select(db.AuditLog).where(db.AuditLog.tenant_id == tid)).scalars()}
    assert {"band_switch.request", "band_edges.resort", "band_edges.resorted", "policy.update"} <= set(actions)
    assert actions["band_switch.request"].detail["kind"] == "EDGES"
    assert ops["a"]["id"] in actions["band_edges.resort"].actor and ops["b"]["id"] in actions["band_edges.resort"].actor
