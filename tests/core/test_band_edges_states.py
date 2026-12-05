"""What an edge change does to the bands themselves, inside the core and through the band service alike.

  - a band whose range is the same holds exactly the same rows: it keeps its state, streak and approvals (the model's and a
    candidate's), and its pending requests stay
  - a band whose range changed holds other payments: it goes back to the rules at once (a band on MODEL raises a security event), its
    pending requests are void, a candidate's approval in it is gone
  - then its weekly gradings are replayed on the rows as they are sorted now, so the evidence already collected counts: enough
    passing weeks in a row and it is ELIGIBLE again; never MODEL, which still needs two people
  - the replay is graded exactly as the nightly grading is, and the nightly grading continues the replayed streak

The edge change used throughout: the default (2k, 10k, 1 lakh) to (2k, 10k, 50k). Bands 0 and 1 keep their ranges; band 2 shrinks
from 10k-1L to 10k-50k (its old rows are split, so without their payments they cannot be placed); band 3 grows from 1L+ to 50k+
(its old rows all fit). The rows here have no payment behind them, so they are placed by their old range alone."""
import secrets
import time
import uuid
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select

from amfa.bands import db as bdb
from amfa.bands import engine
from amfa.core import band_gate, db
from amfa.engine.policy import BandGate, CollectionPolicy, TenantPolicy
from amfa.engine.risk import scorer
from amfa.engine.risk.collection_bands import DEFAULT_EDGES_MINOR
from tests.core import bands_remote as R

IST = ZoneInfo("Asia/Kolkata")
DAY, WEEK = 86_400.0, 7 * 86_400.0
NOW = datetime(2026, 11, 18, 14, 30, tzinfo=IST).timestamp()           # a Wednesday
V1, V2, V0 = "risk-20261117-v1", "risk-20261201-v2", "risk-20260901-v0"
MIN = BandGate(minGenuine=2_000, minFraud=50, minWeeks=4, passingEvaluations=4)
DEFAULT = DEFAULT_EDGES_MINOR
SMALL = (2_000_00, 10_000_00, 50_000_00)


@pytest.fixture(autouse=True)
def models(monkeypatch):
    """V1 decides; no candidate unless a test installs one."""
    monkeypatch.setattr(band_gate, "active_version", lambda: V1)
    monkeypatch.setattr(scorer, "candidate_version", lambda *a: None)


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


def _policy(edges=DEFAULT):
    return TenantPolicy(timezone="Asia/Kolkata",
                        collection=CollectionPolicy(enabled=True, gate=MIN, topGate=MIN, edgesMinor=list(edges)))


@pytest.fixture
def bank():
    db.migrate()
    with db.session() as s:
        t = db.Tenant(id=f"tn_{uuid.uuid4().hex[:12]}", name="S", slug=f"s{uuid.uuid4().hex[:8]}",
                      policy=_policy().model_dump(mode="json"))
        s.add(t)
        s.flush()
        s.add(db.Customer(id=f"cu_{t.id}", tenant_id=t.id, external_ref=f"ref{uuid.uuid4().hex[:10]}"))
    return t.id


def _monday_ts(week: str) -> float:
    return datetime.fromisoformat(week).replace(hour=12, tzinfo=IST).timestamp()


def _reported_payment(s, tenant_id, week, reported_at, source="bank_ops"):
    """A fraud payment as the core holds it (Rs 2 lakh: the top band at either edges) and the bank's report of it, which arrived
    at [reported_at]. Returns its row's link."""
    from amfa.core.learning_store import link_of
    at = _monday_ts(week)
    tid = f"txn_{uuid.uuid4().hex[:16]}"
    s.add(db.Transaction(id=tid, tenant_id=tenant_id, customer_id=f"cu_{tenant_id}", external_id=f"e{tid}", idempotency_key=tid,
                         request_hash="x", type="TRANSFER", amount_minor=2_00_000_00, currency="INR", payee_ref="P",
                         payee_display="P", channel="MOBILE", status="AUTHORIZED", created_at=at))
    s.add(db.Decision(plan_id="p", tenant_id=tenant_id, transaction_id=tid, customer_id=f"cu_{tenant_id}",
                      context={"transaction": {"exposureMinor": 2_00_000_00}}, preview={}, plan={"bandView": {"band": 3}},
                      source="model", floor="L2", floor_applied=False, risk_band="HIGH", reasoning="", counterfactual="",
                      latency_ms=1, policy_version=1, decided_at=at))
    s.add(db.RiskLabel(tenant_id=tenant_id, transaction_id=tid, label="FRAUD", source=source, reported_at=reported_at))
    return link_of(tid)


ON_TIME = "on_time"         # each fraud reported the week after the payment, as banks usually do
TODAY = "today"             # every fraud reported only now, long after the gradings being replayed
UNKNOWN = None              # the core no longer holds the payments, so when they were reported is not known


def seed(where, tenant_id, band, *, weeks, genuine=300, fraud=8, version=V1, candidate=None, model_misses=False, reported=ON_TIME):
    """[weeks] weeks of rows in [band], the newest in the latest gradable week of NOW: [genuine] honest payments a week (the
    model asked less of them than the rules) and [fraud] reported frauds (both caught them, unless [model_misses]), reported
    as [reported] says."""
    last = date.fromisoformat(band_gate.window(NOW, IST, 8)[1])
    rows, links = [], {}
    if reported is not UNKNOWN:
        with db.session() as s:
            for w in range(weeks):
                week = (last - timedelta(weeks=w)).isoformat()
                when = NOW if reported == TODAY else _monday_ts(week) + 8 * DAY
                links[week] = [_reported_payment(s, tenant_id, week, when) for _ in range(fraud)]
    for w in range(weeks):
        week = (last - timedelta(weeks=w)).isoformat()
        for i in range(genuine + fraud):
            bad = i >= genuine
            link = links[week][i - genuine] if bad and links else None
            rows.append(engine.LearningRow(
                id=uuid.uuid4().hex, tenant_id=tenant_id, band=band, band_vs_usual="SAME", payee_kind="KNOWN", device_kind="KNOWN",
                hour_bucket="MORNING", hard_sign=False, rules_level="T2",
                model_level=("T0" if model_misses else "T2") if bad else "T1",
                model_version=version, candidate_level=("T2" if bad else "T1") if candidate else None, candidate_version=candidate,
                mode="COLLECTING", outcome="COMPLETED", label="FRAUD" if bad else "UNKNOWN", label_source="bank_ops" if bad else None,
                week_start=week, link=link, link_expires_at=NOW + 60 * DAY if link else None))
    with where.session() as bs:
        bs.add_all(rows)


def set_band(where, tenant_id, band, state, streak=6, version=V1):
    with where.session() as bs:
        st = bs.get(engine.BandGateState, (tenant_id, band)) or engine.BandGateState(tenant_id=tenant_id, band=band, figures={},
                                                                                     changed_at=NOW)
        st.state, st.model_version, st.streak, st.evaluated_at = state, version, streak, NOW
        st.figures = {"genuine": 1234, "switchedWeek": "2026-10-05"} if state == "MODEL" else {"genuine": 1234}
        bs.merge(st)


def state(where, tenant_id, band):
    with where.session() as bs:
        st = bs.get(engine.BandGateState, (tenant_id, band))
        return None if st is None else SimpleNamespace(state=st.state, streak=st.streak, version=st.model_version,
                                                       figures=dict(st.figures or {}), counted_week=st.counted_week)


def candidate(where, tenant_id, band):
    with where.session() as bs:
        bc = bs.get(engine.BandCandidate, (tenant_id, band))
        return None if bc is None else SimpleNamespace(state=bc.state, streak=bc.streak, version=bc.version,
                                                       approved_by=bc.approved_by)


def change(tenant_id, old=DEFAULT, new=SMALL, now=NOW):
    with db.session() as s:
        out = band_gate.resort(s, tenant_id, old, new, actor="test", now=now, policy=_policy(old))
        t = s.get(db.Tenant, tenant_id)
        t.policy = _policy(new).model_dump(mode="json")
    return out


def security(tenant_id, kind="BAND_EDGES_CHANGED"):
    with db.session() as s:
        return s.execute(select(db.SecurityEvent).where(db.SecurityEvent.tenant_id == tenant_id,
                                                        db.SecurityEvent.kind == kind)).scalars().all()


# ---- a band whose range did not change ------------------------------------------------------------------------------------------

def test_bands_whose_range_did_not_change_keep_everything(where, bank):
    set_band(where, bank, 0, "MODEL", streak=9)
    set_band(where, bank, 1, "ELIGIBLE", streak=5)
    before = (state(where, bank, 0), state(where, bank, 1))
    out = change(bank)
    assert (state(where, bank, 0), state(where, bank, 1)) == before
    assert set(out["bands"]) == {"2", "3"}                        # only the bands whose range changed were touched
    assert not security(bank)


# ---- a band whose range changed ------------------------------------------------------------------------------------------------

def test_a_changed_band_on_the_model_goes_back_to_the_rules_at_once_and_says_so(where, bank):
    set_band(where, bank, 2, "MODEL")
    set_band(where, bank, 3, "MODEL")
    change(bank)
    # band 2's old rows were split by the new 50k edge, so it has nothing to replay: back to collecting from scratch
    assert (state(where, bank, 2).state, state(where, bank, 2).streak) == ("COLLECTING", 0)
    assert state(where, bank, 3).state == "COLLECTING"
    assert "switchedWeek" not in state(where, bank, 3).figures
    sev = {e.message.split(":")[0]: e.severity for e in security(bank)}
    assert sev == {"₹10,000–50,000": "MEDIUM", "₹50,000 and above": "HIGH"}


def test_the_evidence_already_collected_is_replayed_so_a_band_that_earned_it_is_eligible_again_not_on_the_model(where, bank):
    seed(where, bank, 3, weeks=16)                                # 1 lakh+ rows: they all fit the new 50k+ band
    set_band(where, bank, 3, "MODEL")
    out = change(bank)
    st = state(where, bank, 3)
    assert st.state == "ELIGIBLE" and st.streak >= MIN.passingEvaluations
    assert out["bands"]["3"] == {"from": "MODEL", "to": "ELIGIBLE", "streak": st.streak}
    assert st.figures["passes"] is True and st.figures["genuine"] == 8 * 300 and st.figures["fraud"] == 8 * 8


def test_the_replayed_streak_counts_only_the_weeks_that_would_have_passed(where, bank):
    # 9 weeks of rows: this week's window holds 8 full weeks, the week before 8, then 7 (2,100 genuine, still enough), then 6
    # (1,800: not enough). So three passing weeks in a row: one short of eligible
    seed(where, bank, 3, weeks=9)
    change(bank)
    st = state(where, bank, 3)
    assert (st.state, st.streak) == ("COLLECTING", 3)
    assert st.counted_week == band_gate.this_week(NOW, IST)


def test_the_nightly_grading_continues_the_replayed_streak_instead_of_starting_again(where, bank):
    seed(where, bank, 3, weeks=9)
    change(bank)
    with db.session() as s:                                       # later the same week: the week already counted
        band_gate.evaluate(s, bank, _policy(SMALL), NOW + 3600)
    assert state(where, bank, 3).streak == 3
    seed_next_week(where, bank)
    with db.session() as s:                                       # a week on: the fourth pass in a row
        band_gate.evaluate(s, bank, _policy(SMALL), NOW + WEEK)
    assert (state(where, bank, 3).state, state(where, bank, 3).streak) == ("ELIGIBLE", 4)


def seed_next_week(where, tenant_id):
    nxt = date.fromisoformat(band_gate.window(NOW + WEEK, IST, 8)[1])
    with where.session() as bs:
        for i in range(308):
            bad = i >= 300
            bs.add(engine.LearningRow(
                id=uuid.uuid4().hex, tenant_id=tenant_id, band=3, band_vs_usual="SAME", payee_kind="KNOWN", device_kind="KNOWN",
                hour_bucket="MORNING", hard_sign=False, rules_level="T2", model_level="T2" if bad else "T1", model_version=V1,
                candidate_level=None, candidate_version=None, mode="COLLECTING", outcome="COMPLETED",
                label="FRAUD" if bad else "UNKNOWN", label_source="bank_ops" if bad else None, week_start=nxt.isoformat(),
                link=None, link_expires_at=None))


def test_the_replay_grades_exactly_as_the_nightly_grading_does(where, bank):
    seed(where, bank, 3, weeks=16)
    change(bank)
    replayed = state(where, bank, 3)
    with db.session() as s:
        band_gate.evaluate(s, bank, _policy(SMALL), NOW + 60)
    nightly = state(where, bank, 3)
    keep = ("genuine", "fraud", "weeks", "model_caught", "rules_caught", "model_false", "rules_false", "passes", "windowFrom",
            "windowTo")
    assert {k: nightly.figures[k] for k in keep} == {k: replayed.figures[k] for k in keep}
    assert (nightly.state, nightly.streak) == (replayed.state, replayed.streak)


def test_a_model_that_missed_fraud_the_rules_caught_does_not_get_its_band_back(where, bank):
    seed(where, bank, 3, weeks=16, model_misses=True)
    set_band(where, bank, 3, "MODEL")
    change(bank)
    st = state(where, bank, 3)
    assert (st.state, st.streak) == ("COLLECTING", 0)
    assert "the model missed more fraud than the rules" in st.figures["missing"]


def test_rows_another_model_version_scored_never_count_in_the_replay(where, bank):
    seed(where, bank, 3, weeks=16, version=V0)
    change(bank)
    assert (state(where, bank, 3).state, state(where, bank, 3).streak) == ("COLLECTING", 0)


def test_with_no_model_to_grade_a_changed_band_just_goes_back_to_the_rules(where, bank, monkeypatch):
    seed(where, bank, 3, weeks=16)
    set_band(where, bank, 3, "MODEL")
    monkeypatch.setattr(band_gate, "active_version", lambda: None)
    change(bank)
    assert (state(where, bank, 3).state, state(where, bank, 3).streak) == ("COLLECTING", 0)


# ---- two-person requests and a candidate's approval ------------------------------------------------------------------------------

def test_pending_requests_for_a_changed_band_are_void_and_the_others_stay(where, bank):
    with db.session() as s:
        keep = band_gate._request(s, bank, "BAND_TO_MODEL", 1, {"modelVersion": V1}, "op_a", NOW).id
        void = band_gate._request(s, bank, "BAND_TO_MODEL", 3, {"modelVersion": V1}, "op_a", NOW).id
        void_c = band_gate._request(s, bank, "CANDIDATE_FOR_BAND", 2, {"candidateVersion": V2}, "op_a", NOW).id
    change(bank)
    with db.session() as s:
        assert s.get(db.BandSwitchRequest, keep).status == "PENDING"
        assert s.get(db.BandSwitchRequest, void).status == "CANCELLED"
        assert s.get(db.BandSwitchRequest, void_c).status == "CANCELLED"


def _approved(where, tenant_id, band, version=V2):
    with where.session() as bs:
        bs.merge(engine.BandCandidate(tenant_id=tenant_id, band=band, version=version, state="APPROVED", streak=6, figures={},
                                      changed_at=NOW, approved_by="op_a,op_b", approved_at=NOW))


def test_a_candidates_approval_survives_only_where_the_range_did_not_change(where, bank, monkeypatch):
    monkeypatch.setattr(scorer, "candidate_version", lambda *a: V2)
    _approved(where, bank, 1)
    _approved(where, bank, 3)
    change(bank)
    assert (candidate(where, bank, 1).state, candidate(where, bank, 1).approved_by) == ("APPROVED", "op_a,op_b")
    c = candidate(where, bank, 3)
    assert (c.state, c.approved_by, c.streak) == ("COLLECTING", None, 0)


def test_a_candidates_own_evidence_is_replayed_too_but_its_approval_never_comes_back_by_itself(where, bank, monkeypatch):
    monkeypatch.setattr(scorer, "candidate_version", lambda *a: V2)
    seed(where, bank, 3, weeks=16, candidate=V2)
    _approved(where, bank, 3)
    change(bank)
    c = candidate(where, bank, 3)
    assert c.state == "ELIGIBLE" and c.approved_by is None and c.streak >= MIN.passingEvaluations


# ---- recorded ----------------------------------------------------------------------------------------------------------------------

def test_every_changed_band_is_in_the_audit_log_with_its_old_and_new_range(where, bank):
    set_band(where, bank, 3, "MODEL")
    change(bank)
    with db.session() as s:
        entries = {e.target: e.detail for e in s.execute(select(db.AuditLog).where(
            db.AuditLog.tenant_id == bank, db.AuditLog.action == "band_gate.edges_changed")).scalars()}
    assert set(entries) == {f"{bank}:2", f"{bank}:3"}
    top = entries[f"{bank}:3"]
    assert (top["from"], top["to"], top["oldRange"], top["range"]) == ("MODEL", "COLLECTING", [1_00_000_00, None], [50_000_00, None])


def test_the_rows_move_and_the_bands_settle_together_or_not_at_all(bank, monkeypatch):
    db.migrate()
    R.start(monkeypatch)
    try:
        where = SimpleNamespace(mode="remote", session=bdb.session)
        seed(where, bank, 3, weeks=4)
        set_band(where, bank, 3, "MODEL")
        real = engine.edges_changed

        def boom(*a, **kw):
            raise RuntimeError("fails after the rows moved")
        monkeypatch.setattr(engine, "edges_changed", boom)
        with db.session() as s:
            with pytest.raises(Exception):
                band_gate.resort(s, bank, DEFAULT, SMALL, now=NOW, policy=_policy())
        monkeypatch.setattr(engine, "edges_changed", real)
        assert state(where, bank, 3).state == "MODEL"
        with where.session() as bs:
            assert engine.edges_of(bs, bank) == DEFAULT
    finally:
        R.stop()


# ---- strictly no looser: a replayed week counts a report only if it had arrived by then -------------------------------------------

def test_reports_that_arrived_only_now_do_not_make_past_weeks_pass(where, bank):
    # the same 16 weeks that earn the band back when frauds were reported on time; reported only today, the past gradings would
    # have seen no fraud reports at all, so only this week's grading passes
    seed(where, bank, 3, weeks=16, reported=TODAY)
    change(bank)
    st = state(where, bank, 3)
    assert (st.state, st.streak) == ("COLLECTING", 1)
    assert st.figures["fraud"] == 64 and st.figures["passes"] is True       # this week itself sees every report


def test_when_it_is_not_known_when_reports_arrived_past_weeks_get_no_credit_for_them(where, bank):
    seed(where, bank, 3, weeks=16, reported=UNKNOWN)
    change(bank)
    assert (state(where, bank, 3).state, state(where, bank, 3).streak) == ("COLLECTING", 1)


def test_late_reports_of_fraud_the_model_missed_still_count_against_it(where, bank):
    # reported only today, so the past gradings would not have seen them; the replay may not use that to make the model look better
    seed(where, bank, 3, weeks=16, model_misses=True, reported=TODAY)
    change(bank)
    assert (state(where, bank, 3).state, state(where, bank, 3).streak) == ("COLLECTING", 0)


def _row(label="UNKNOWN", source=None, outcome="COMPLETED", model="T1", rules="T2", week="2026-09-07", link=None):
    return SimpleNamespace(label=label, label_source=source, outcome=outcome, model_level=model, rules_level=rules, model_version=V1,
                           candidate_level=None, candidate_version=None, week_start=week, link=link)


def test_a_label_counts_in_a_past_grading_only_if_it_arrived_before_that_day():
    day = 20_400
    fraud = _row("FRAUD", "chargeback", model="T2", rules="T2", link="a" * 64)
    before = engine.grade_as_of([fraud], V1, day, {"a" * 64: [[day - 1, "FRAUD", "chargeback"]]})
    after = engine.grade_as_of([fraud], V1, day, {"a" * 64: [[day + 1, "FRAUD", "chargeback"]]})
    assert (before.fraud, before.genuine) == (1, 0)
    assert (after.fraud, after.genuine) == (0, 1)        # then it was an unreported completed payment, so counted as genuine


def test_a_report_on_the_day_of_the_grading_is_taken_whichever_way_is_worse_for_the_model():
    # the grading may have run before or after it arrived that day: as a fraud count it may not have counted yet, as a fraud the
    # model let through where the rules would not have, it may have
    day = 20_400
    missed = _row("FRAUD", "chargeback", model="T0", rules="T2", link="c" * 64)
    g = engine.grade_as_of([missed], V1, day, {"c" * 64: [[day, "FRAUD", "chargeback"]]})
    assert (g.fraud, g.model_only_missed, g.genuine) == (0, 1, 0)


def test_a_genuine_report_never_hides_a_fraud_report_that_came_first():
    day = 20_400
    r = _row("FRAUD", "bank_ops", model="T2", rules="T2", link="b" * 64)
    hist = {"b" * 64: [[day - 5, "FRAUD", "bank_ops"], [day - 2, "GENUINE", "bank_ops"]]}
    assert engine.grade_as_of([r], V1, day, hist).fraud == 1


def _truth(row, day, history):
    """What the real grading on [day] saw: the row with the labels that had arrived before that day."""
    st = SimpleNamespace(label="UNKNOWN", label_source=None)
    for d, lab, src in history:
        if d < day:
            engine.apply_to_row(st, lab, src)
    return SimpleNamespace(**(vars(row) | {"label": st.label, "label_source": st.label_source}))


@pytest.mark.parametrize("all_known", [False, True])
@pytest.mark.parametrize("seed_", range(30))
def test_a_replayed_grading_is_never_kinder_to_the_model_than_the_real_one_was(seed_, all_known):
    """Random rows and random report histories, some known, some not, some reported on the day of the grading itself. Every figure
    the gate wants high is at most what the real grading saw, every figure it wants low at least, and so it never passes where
    the real one failed. Where every history is known and none falls on that day, it is exactly the real grading."""
    import random
    rnd = random.Random(seed_)
    day = 20_400
    rows, hist, truth, exact = [], {}, [], True
    for i in range(400):
        link = f"{i:064x}"
        outcome = rnd.choice(["COMPLETED"] * 4 + ["DECLINED", "EXPIRED"])
        entries = []
        for _ in range(rnd.choice([0, 0, 1, 1, 2])):
            entries.append([day + rnd.choice([-20, -3, -1, 1, 9] if all_known else [-20, -3, -1, 0, 1, 9]),
                            rnd.choice(["FRAUD", "GENUINE"]),
                            rnd.choice(["bank_ops", "chargeback", "review_verdict", "customer_report"])])
        entries.sort(key=lambda h: h[0])
        st = SimpleNamespace(label="UNKNOWN", label_source=None)
        for _, lab, src in entries:
            engine.apply_to_row(st, lab, src)
        row = _row(st.label, st.label_source, outcome, rnd.choice(["T0", "T1", "T2", "T3"]), rnd.choice(["T0", "T1", "T2", "T4"]),
                   rnd.choice(["2026-08-31", "2026-09-07", "2026-09-14"]), link)
        rows.append(row)
        truth.append(_truth(row, day, entries))
        if all_known or rnd.random() < 0.8:
            hist[link] = entries
            exact = exact and all(h[0] != day for h in entries)
        elif st.label != "UNKNOWN":
            exact = False
    real, replay = engine.grade(truth, V1), engine.grade_as_of(rows, V1, day, hist)
    for f in ("genuine", "fraud", "rules_only_missed", "rules_false"):
        assert getattr(replay, f) <= getattr(real, f), f
    for f in ("model_only_missed", "model_false"):
        assert getattr(replay, f) >= getattr(real, f), f
    assert replay.weeks <= real.weeks
    small = BandGate.model_construct(minGenuine=50, minFraud=5, minWeeks=1, passingEvaluations=4)   # small enough to pass at times
    for top in (False, True):
        if engine.passes(replay, small, top)[0]:
            assert engine.passes(real, small, top)[0]
    assert exact == all_known
    if exact:
        assert replay == real


def test_the_band_service_takes_a_label_history_only_in_its_one_shape(monkeypatch):
    db.migrate()
    client = R.start(monkeypatch)
    try:
        from tests.core.test_bands_service import _signed
        bad = ([[1, "FRAUD"]], [["1", "FRAUD", "bank_ops"]], [[1, "FRAUD", "simulator"]], [[1, "MAYBE", "bank_ops"]],
               [[-1, "FRAUD", "bank_ops"]], [[1, "FRAUD", "bank_ops", 12_345_00]], [[1, "FRAUD", "bank_ops"]] * 21, "x")
        for history in bad:
            raw, h = _signed("/v1/resort/stage", {"tenantId": "t", "job": "c" * 32, "pairs": [["a" * 64, 1, history]]})
            assert client.post("/v1/resort/stage", content=raw, headers=h).status_code == 422, history
    finally:
        R.stop()
