"""Each bank chooses where its four amount bands split. Always four bands; only the ranges are the bank's."""
import pytest
from pydantic import ValidationError

from amfa.engine import band_switch
from amfa.engine.context import Band, BehaviouralCtx, Context, DeviceCtx, Enrollment, OrgCtx, Plan, Policy, TransactionCtx, TxnType
from amfa.engine.policy import CollectionPolicy, TenantPolicy
from amfa.engine.risk.collection_bands import (BANDS, DEFAULT_EDGES_MINOR, TOP, band_for_payment, band_of, check_edges, check_shape,
                                               edges_or_default, label, labels, range_of, rupees, top_edge_ceiling_minor)

RUPEE = 100
SMALL_BANK = (2_000_00, 10_000_00, 50_000_00)          # 0-2k, 2k-10k, 10k-50k, 50k+
BANK_A = (5_000_00, 25_000_00, 1_00_000_00)            # 0-5k, 5k-25k, 25k-1 lakh, 1 lakh+
BIG_BANK = (50_000_00, 1_00_000_00, 3_00_000_00)       # 0-50k, 50k-1 lakh, 1-3 lakh, 3 lakh+


# ---- the same amount, each bank's own band -------------------------------------------------------------------------------------

@pytest.mark.parametrize("rupees_, default, small, a, big", [
    (0, 0, 0, 0, 0),
    (1_999, 0, 0, 0, 0),
    (4_999, 1, 1, 0, 0),
    (5_000, 1, 1, 1, 0),
    (24_999, 2, 2, 1, 0),
    (49_999, 2, 2, 2, 0),
    (50_000, 2, 3, 2, 1),
    (99_999, 2, 3, 2, 1),
    (1_00_000, 3, 3, 3, 2),
    (2_99_999, 3, 3, 3, 2),
    (3_00_000, 3, 3, 3, 3),
    (50_00_000, 3, 3, 3, 3),
])
def test_one_amount_falls_in_each_banks_own_band(rupees_, default, small, a, big):
    m = rupees_ * RUPEE
    assert band_of(m) == band_of(m, DEFAULT_EDGES_MINOR) == default
    assert (band_of(m, SMALL_BANK), band_of(m, BANK_A), band_of(m, BIG_BANK)) == (small, a, big)


@pytest.mark.parametrize("edges", [SMALL_BANK, BANK_A, BIG_BANK])
def test_every_bank_has_exactly_four_bands_and_an_edge_belongs_to_the_band_above(edges):
    assert BANDS == (0, 1, 2, 3) and TOP == 3
    assert [band_of(e, edges) for e in edges] == [1, 2, 3]
    assert [band_of(e - 1, edges) for e in edges] == [0, 1, 2]


@pytest.mark.parametrize("edges", [SMALL_BANK, BANK_A, BIG_BANK])
@pytest.mark.parametrize("bad", [None, -1, 1.5, "2000", True])
def test_an_unreadable_amount_is_the_top_band_at_every_bank(edges, bad):
    assert band_of(bad, edges) == TOP


def test_splitting_never_lowers_the_band_at_the_banks_own_edges():
    # Bank A: Rs 20,000 sent as two Rs 10,000 payments: the second carries the day's Rs 20,000 (still band 1); Rs 30,000 is band 2
    assert band_for_payment(10_000 * RUPEE, 20_000 * RUPEE, BANK_A) == 1
    assert band_for_payment(15_000 * RUPEE, 30_000 * RUPEE, BANK_A) == 2
    assert band_for_payment(500 * RUPEE, None, BIG_BANK) == TOP


@pytest.mark.parametrize("stored", [None, [], [1, 2], [3, 2, 1], [0, 5, 9], ["a", "b", "c"], [True, 2, 3], 7, "x"])
def test_unreadable_stored_edges_are_the_default_never_something_looser(stored):
    assert edges_or_default(stored) == DEFAULT_EDGES_MINOR


def test_the_ranges_and_words_follow_the_banks_edges():
    assert labels() == ("₹0–2,000", "₹2,000–10,000", "₹10,000–1 lakh", "₹1 lakh and above")      # unchanged for every bank today
    assert labels(BANK_A) == ("₹0–5,000", "₹5,000–25,000", "₹25,000–1 lakh", "₹1 lakh and above")
    assert labels(BIG_BANK) == ("₹0–50,000", "₹50,000–1 lakh", "₹1 lakh–3 lakh", "₹3 lakh and above")
    assert label(3, SMALL_BANK) == "₹50,000 and above"
    assert [range_of(b, BANK_A) for b in BANDS] == [(0, 5_000_00), (5_000_00, 25_000_00), (25_000_00, 1_00_000_00), (1_00_000_00, None)]
    assert (rupees(7_300_00), rupees(2_50_000_00), rupees(1_00_00_000_00), rupees(12_34_567_00)) == \
        ("₹7,300", "₹2.5 lakh", "₹1 crore", "₹12,34,567")


# ---- what a bank may choose ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("edges", [SMALL_BANK, BANK_A, BIG_BANK, DEFAULT_EDGES_MINOR, (2_000_00, 2_001_00, 5_00_000_00),
                                   (7_300_00, 18_250_00, 2_75_000_00)])
def test_any_whole_rupee_edges_within_the_floor_and_ceiling_are_allowed(edges):
    assert check_edges(edges) == edges
    assert TenantPolicy.model_validate({"collection": {"edgesMinor": list(edges)}}).collection.edges() == edges


@pytest.mark.parametrize("edges, why", [
    ((1_999_00, 10_000_00, 1_00_000_00), "below ₹2,000"),          # the lowest band would be too thin
    ((2_000_00, 10_000_00), "exactly 3"),                         # always four bands
    ((2_000_00, 10_000_00, 50_000_00, 1_00_000_00), "exactly 3"),
    ((10_000_00, 2_000_00, 1_00_000_00), "go up"),
    ((5_000_00, 5_000_00, 1_00_000_00), "go up"),
    ((5_000_50, 10_000_00, 1_00_000_00), "whole number of rupees"),
    ((5_000.0, 10_000_00, 1_00_000_00), "whole number of paise"),
    ((True, 10_000_00, 1_00_000_00), "whole number of paise"),
])
def test_edges_a_bank_may_not_choose_are_refused_in_plain_words(edges, why):
    with pytest.raises(ValueError, match=why):
        check_shape(edges)
    with pytest.raises(ValidationError):
        CollectionPolicy(edgesMinor=list(edges))


def test_the_top_band_may_not_start_above_the_platforms_ceiling():
    assert top_edge_ceiling_minor() == 5_00_000_00
    check_edges((2_000_00, 10_000_00, 5_00_000_00))
    with pytest.raises(ValueError, match="₹5 lakh"):
        check_edges((2_000_00, 10_000_00, 5_00_001_00))


def test_the_ceiling_is_the_platforms_and_an_unreadable_one_is_the_default(monkeypatch):
    monkeypatch.setenv("AMFA_BAND_TOP_CEILING_MINOR", str(10_00_000_00))
    check_edges((2_000_00, 10_000_00, 10_00_000_00))
    monkeypatch.setenv("AMFA_BAND_TOP_CEILING_MINOR", str(3_00_000_00))
    with pytest.raises(ValueError, match="₹3 lakh"):
        check_edges(BANK_A[:2] + (4_00_000_00,))
    for unreadable in ("lots", "-5", "0", "100"):
        monkeypatch.setenv("AMFA_BAND_TOP_CEILING_MINOR", unreadable)
        assert top_edge_ceiling_minor() == 5_00_000_00


def test_a_lower_ceiling_later_never_makes_a_stored_policy_unreadable(monkeypatch):
    stored = TenantPolicy.model_validate({"collection": {"edgesMinor": list(BIG_BANK)}}).model_dump(mode="json")
    monkeypatch.setenv("AMFA_BAND_TOP_CEILING_MINOR", str(2_00_000_00))
    assert TenantPolicy.model_validate(stored).collection.edges() == BIG_BANK      # its bands keep working
    with pytest.raises(ValueError):
        check_edges(BIG_BANK)                                                       # its next change must fit


def test_every_bank_starts_on_the_default_edges_and_an_older_policy_loads_with_them():
    assert TenantPolicy().collection.edges() == DEFAULT_EDGES_MINOR
    stored = TenantPolicy().model_dump(mode="json")
    del stored["collection"]["edgesMinor"]
    assert TenantPolicy.model_validate(stored).collection.edges() == DEFAULT_EDGES_MINOR


def test_the_edges_survive_a_save_and_load():
    p = TenantPolicy(collection=CollectionPolicy(enabled=True, edgesMinor=list(BANK_A)))
    assert TenantPolicy.model_validate(p.model_dump(mode="json")).collection.edges() == BANK_A


# ---- a payment is decided in its band at the bank's edges ------------------------------------------------------------------------

def ctx(exposure, edges=None):
    return Context(userId="cu_1", transactionId="txn_1",
                   transaction=TransactionCtx(amountBand=Band.LOW, exposureMinor=exposure, type=TxnType.TRANSFER),
                   device=DeviceCtx(deviceKnown=True, locationKnown=True), behavioural=BehaviouralCtx(),
                   enrollment=Enrollment(otp=True, face=True, voice=True, keystroke=True), org=OrgCtx(),
                   policy=Policy(bandSwitch=True, bandEdgesMinor=None if edges is None else list(edges)))


@pytest.mark.parametrize("exposure, default, big", [(30_000_00, 2, 0), (1_50_000_00, 3, 2), (None, 3, 3)])
def test_the_payments_band_is_at_the_banks_edges(exposure, default, big):
    plan = Plan(source="model", threatLevel="T1")
    assert band_switch.view(ctx(exposure), plan, {})["band"] == default
    v = band_switch.view(ctx(exposure, BIG_BANK), plan, {})
    assert v["band"] == big and v["edges"] == list(BIG_BANK)


@pytest.mark.parametrize("exposure", [1_500_00, 30_000_00, 1_50_000_00, 4_00_000_00, None])
def test_what_the_rules_ask_for_never_depends_on_where_the_bank_put_its_edges(exposure):
    plan = Plan(source="model", threatLevel="T1")
    levels = {band_switch.view(ctx(exposure, e), plan, {})["rulesLevel"] for e in (None, SMALL_BANK, BANK_A, BIG_BANK)}
    assert len(levels) == 1
