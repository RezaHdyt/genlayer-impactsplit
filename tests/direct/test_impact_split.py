"""Direct-mode tests for ImpactSplit (web + LLM mocked)."""

import json
from datetime import datetime, timedelta, timezone

GEN = 10**18
CRITERIA = (
    "Fund public-good documentation: score documented reach, quality of "
    "evidence, and maintenance. Placeholder pages score zero."
)


def llm_json(obj) -> str:
    return json.dumps(obj)


def _warp_past(vm, seconds=7200):
    target = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    vm.warp(target.strftime("%Y-%m-%dT%H:%M:%SZ"))


def _round(vm, contract, funder, pool=GEN, duration=3600, cap_bps=4000):
    vm.sender = funder
    vm.value = pool
    round_id = contract.create_round("Docs grant", CRITERIA, duration, cap_bps)
    vm.value = 0
    return round_id


def _apply(vm, contract, applicant, round_id, slug):
    vm.sender = applicant
    vm.value = 0
    contract.apply(round_id, f"Project {slug}", f"https://example.com/{slug}")


def _mock_judging(vm, scores):
    vm.mock_web(
        r".*example\.com/.*",
        {"status": 200, "body": "Documented impact report with usage numbers."},
    )
    vm.mock_llm(
        r".*judging a grant round.*",
        llm_json({"scores": scores, "rationale": "Scored on documented impact."}),
    )


def test_create_apply_and_views(
    direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    _apply(direct_vm, contract, direct_charlie, round_id, "beta")

    r = contract.get_round(round_id)
    assert r["status"] == "OPEN"
    assert r["pool"] == GEN
    assert r["cap_bps"] == 4000
    assert r["applicant_count"] == 2
    assert r["deadline"] > r["created_at"]
    assert contract.get_count() == 1

    page1 = contract.get_applications(round_id, 0, 1)
    page2 = contract.get_applications(round_id, 1, 1)
    assert len(page1) == 1 and len(page2) == 1
    assert page1[0]["evidence_url"] == "https://example.com/alpha"
    assert page2[0]["evidence_url"] == "https://example.com/beta"


def test_create_validation(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy("contracts/impact_split.py")
    direct_vm.sender = direct_alice
    direct_vm.value = 0
    with direct_vm.expect_revert("pool (value) must be positive"):
        contract.create_round("T", CRITERIA, 3600, 4000)
    direct_vm.value = GEN
    with direct_vm.expect_revert("cap_bps must be"):
        contract.create_round("T", CRITERIA, 3600, 50)
    with direct_vm.expect_revert("duration_seconds must be"):
        contract.create_round("T", CRITERIA, 10, 4000)
    direct_vm.value = 0


def test_duplicate_and_funder_application_rejected(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    with direct_vm.expect_revert("duplicate application"):
        _apply(direct_vm, contract, direct_bob, round_id, "alpha-2")
    with direct_vm.expect_revert("funder cannot apply"):
        _apply(direct_vm, contract, direct_alice, round_id, "self")


def test_late_application_rejected(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice, duration=3600)
    _warp_past(direct_vm)
    with direct_vm.expect_revert("deadline has passed"):
        _apply(direct_vm, contract, direct_bob, round_id, "late")


def test_judge_before_deadline_rejected(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    with direct_vm.expect_revert("judging before the deadline"):
        contract.judge_round(round_id)


def test_proportional_split_no_cap(
    direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice, cap_bps=10000)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    _apply(direct_vm, contract, direct_charlie, round_id, "beta")
    _warp_past(direct_vm)
    _mock_judging(direct_vm, [60, 40])
    contract.judge_round(round_id)

    apps = contract.get_applications(round_id, 0, 10)
    assert [a["score"] for a in apps] == [60, 40]
    assert [a["payout"] for a in apps] == [6 * GEN // 10, 4 * GEN // 10]
    r = contract.get_round(round_id)
    assert r["status"] == "JUDGED"
    assert r["returned_to_funder"] == 0


def test_cap_and_redistribution(
    direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie,
    direct_accounts,
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice, cap_bps=4000)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    _apply(direct_vm, contract, direct_charlie, round_id, "beta")
    _apply(direct_vm, contract, direct_accounts[4], round_id, "gamma")
    _warp_past(direct_vm)
    # Raw shares 81.8/9.1/9.1 -> alpha pinned at 40% cap, excess split
    # evenly between the two equal-score applicants: 40/30/30.
    _mock_judging(direct_vm, [90, 10, 10])
    contract.judge_round(round_id)

    apps = contract.get_applications(round_id, 0, 10)
    assert [a["payout"] for a in apps] == [4 * GEN // 10, 3 * GEN // 10, 3 * GEN // 10]
    assert contract.get_round(round_id)["returned_to_funder"] == 0


def test_cap_leftover_returns_to_funder(
    direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice, cap_bps=4000)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    _apply(direct_vm, contract, direct_charlie, round_id, "beta")
    _warp_past(direct_vm)
    _mock_judging(direct_vm, [100, 0])
    contract.judge_round(round_id)

    apps = contract.get_applications(round_id, 0, 10)
    assert [a["payout"] for a in apps] == [4 * GEN // 10, 0]
    assert contract.get_round(round_id)["returned_to_funder"] == 6 * GEN // 10


def test_all_zero_scores_refund_pool(
    direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    _apply(direct_vm, contract, direct_charlie, round_id, "beta")
    _warp_past(direct_vm)
    _mock_judging(direct_vm, [0, 0])
    contract.judge_round(round_id)

    apps = contract.get_applications(round_id, 0, 10)
    assert [a["payout"] for a in apps] == [0, 0]
    r = contract.get_round(round_id)
    assert r["status"] == "JUDGED"
    assert r["returned_to_funder"] == GEN


def test_no_applicants_judging_refunds_and_double_judge_rejected(
    direct_vm, direct_deploy, direct_alice
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice)
    _warp_past(direct_vm)
    contract.judge_round(round_id)
    r = contract.get_round(round_id)
    assert r["status"] == "JUDGED"
    assert r["returned_to_funder"] == GEN
    with direct_vm.expect_revert("already judged or cancelled"):
        contract.judge_round(round_id)


def test_double_judge_rejected_after_payout(
    direct_vm, direct_deploy, direct_alice, direct_bob
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice, cap_bps=10000)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    _warp_past(direct_vm)
    _mock_judging(direct_vm, [50])
    contract.judge_round(round_id)
    assert contract.get_round(round_id)["status"] == "JUDGED"
    with direct_vm.expect_revert("already judged or cancelled"):
        contract.judge_round(round_id)


def test_cancel_rules(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract = direct_deploy("contracts/impact_split.py")
    empty_id = _round(direct_vm, contract, direct_alice)
    direct_vm.sender = direct_bob
    with direct_vm.expect_revert("only the funder can cancel"):
        contract.cancel_round(empty_id)
    direct_vm.sender = direct_alice
    contract.cancel_round(empty_id)
    r = contract.get_round(empty_id)
    assert r["status"] == "CANCELLED"
    assert r["returned_to_funder"] == GEN

    busy_id = _round(direct_vm, contract, direct_alice)
    _apply(direct_vm, contract, direct_bob, busy_id, "alpha")
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("cannot cancel after applications"):
        contract.cancel_round(busy_id)


def test_validator_tolerance_band(
    direct_vm, direct_deploy, direct_alice, direct_bob, direct_charlie
):
    contract = direct_deploy("contracts/impact_split.py")
    round_id = _round(direct_vm, contract, direct_alice, cap_bps=10000)
    _apply(direct_vm, contract, direct_bob, round_id, "alpha")
    _apply(direct_vm, contract, direct_charlie, round_id, "beta")
    _warp_past(direct_vm)
    _mock_judging(direct_vm, [60, 40])
    contract.judge_round(round_id)

    # Validator independently scoring within +/-15 agrees...
    direct_vm.clear_mocks()
    _mock_judging(direct_vm, [70, 30])
    assert direct_vm.run_validator() is True
    # ...scoring outside the band disagrees.
    direct_vm.clear_mocks()
    _mock_judging(direct_vm, [95, 5])
    assert direct_vm.run_validator() is False
