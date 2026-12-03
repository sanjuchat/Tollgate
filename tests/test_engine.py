import copy
import json
import os
from datetime import date

import pytest

from tollgate import engine

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.path.join(HERE, "rules", "rules.yaml")
EXC = os.path.join(HERE, "exceptions", "exceptions.yaml")
TODAY = date(2026, 12, 3)


@pytest.fixture
def ruleset():
    return engine.load_yaml(RULES)


@pytest.fixture
def exceptions():
    return engine.load_yaml(EXC)["exceptions"]


def manifest(name):
    return engine.load_yaml(os.path.join(HERE, "manifests", f"{name}.yaml"))


def outcome(assessment, rule_id):
    return next(r["outcome"] for r in assessment["results"] if r["rule_id"] == rule_id)


def run(m, ruleset, exceptions, gate="design", today=TODAY):
    return engine.assess(m, gate, ruleset, exceptions, today)


# ----- the four outcomes -----
def test_clean_solution_proceeds(ruleset, exceptions):
    a = run(manifest("orders-api"), ruleset, exceptions)
    assert a["gate_decision"] == "PROCEED"
    assert outcome(a, "SEC-001") == "PASS"


def test_blocking_failures_block(ruleset, exceptions):
    a = run(manifest("payments-hub"), ruleset, exceptions)
    assert a["gate_decision"] == "BLOCKED"
    assert outcome(a, "SEC-001") == "FAIL"
    assert outcome(a, "SEC-002") == "FAIL"


def test_missing_information_is_never_a_pass(ruleset, exceptions):
    a = run(manifest("crm-lite"), ruleset, exceptions)
    assert outcome(a, "SEC-001") == "INSUFFICIENT_INFORMATION"
    assert a["gate_decision"] == "NEEDS_INFORMATION"
    assert any(e["to"] == "owner:crm-team" for e in a["escalations"])


def test_approved_exception_gives_conditions(ruleset, exceptions):
    a = run(manifest("loyalty-app"), ruleset, exceptions)
    assert outcome(a, "DATA-001") == "EXCEPTION"
    assert a["gate_decision"] == "PROCEED_WITH_CONDITIONS"


# ----- exception handling edge cases -----
def test_expired_exception_does_not_apply(ruleset, exceptions):
    a = run(manifest("loyalty-app"), ruleset, exceptions, today=date(2027, 4, 1))
    assert outcome(a, "DATA-001") == "FAIL"
    assert a["gate_decision"] == "BLOCKED"
    reason = next(r["reason"] for r in a["results"] if r["rule_id"] == "DATA-001")
    assert "expired" in reason


def test_exception_is_specific_to_solution_and_rule(ruleset, exceptions):
    m = copy.deepcopy(manifest("loyalty-app"))
    m["solution_id"] = "other-app"
    a = run(m, ruleset, exceptions)
    assert outcome(a, "DATA-001") == "FAIL"


# ----- scoping and data handling -----
def test_rule_scoped_to_gate(ruleset, exceptions):
    design = run(manifest("orders-api"), ruleset, exceptions, gate="design")
    prebuild = run(manifest("orders-api"), ruleset, exceptions, gate="pre-build")
    assert outcome(design, "OPS-001") == "NOT_APPLICABLE"
    assert outcome(prebuild, "OPS-001") == "INSUFFICIENT_INFORMATION"


def test_advisory_gap_does_not_change_decision(ruleset, exceptions):
    a = run(manifest("orders-api"), ruleset, exceptions, gate="pre-build")
    assert outcome(a, "OPS-001") == "INSUFFICIENT_INFORMATION"
    assert a["gate_decision"] == "PROCEED"


def test_false_is_a_real_answer_not_missing(ruleset, exceptions):
    m = copy.deepcopy(manifest("orders-api"))
    m["data"]["encryption_at_rest"] = False
    a = run(m, ruleset, exceptions)
    assert outcome(a, "SEC-001") == "FAIL"      # not INSUFFICIENT_INFORMATION


def test_declared_no_pii_is_cross_checked_against_api_fields(ruleset, exceptions):
    a = run(manifest("payments-hub"), ruleset, exceptions)
    assert outcome(a, "DATA-002") == "FAIL"


def test_invalid_vocabulary_value_needs_information(ruleset, exceptions):
    m = copy.deepcopy(manifest("orders-api"))
    m["data"]["classification"] = "kinda-secret"
    a = run(m, ruleset, exceptions)
    assert a["validation_errors"]
    assert a["gate_decision"] == "NEEDS_INFORMATION"


def test_manual_review_flagged_where_automation_is_insufficient(ruleset, exceptions):
    a = run(manifest("loyalty-app"), ruleset, exceptions)
    assert [m["rule_id"] for m in a["manual_review_required"]] == ["ARCH-001"]


def test_assessment_is_deterministic(ruleset, exceptions):
    m = manifest("payments-hub")
    assert run(m, ruleset, exceptions) == run(m, ruleset, exceptions)


# ----- evidence -----
def _write(path, name, ruleset, exceptions):
    m = manifest(name)
    a = run(m, ruleset, exceptions)
    return engine.write_evidence(str(path), m, "design", a, ruleset, RULES, EXC)


def test_evidence_records_inputs_and_versions(tmp_path, ruleset, exceptions):
    rec = _write(tmp_path / "e.jsonl", "orders-api", ruleset, exceptions)
    for key in ("manifest_sha256", "ruleset_version", "ruleset_sha256", "exceptions_register_sha256",
                "results", "gate_decision", "timestamp_utc", "prev_hash", "record_hash"):
        assert key in rec


def test_evidence_chain_verifies(tmp_path, ruleset, exceptions):
    p = tmp_path / "e.jsonl"
    for n in ("orders-api", "payments-hub", "crm-lite"):
        _write(p, n, ruleset, exceptions)
    ok, msg = engine.verify_chain(str(p))
    assert ok, msg


def test_tampering_is_detected(tmp_path, ruleset, exceptions):
    p = tmp_path / "e.jsonl"
    for n in ("orders-api", "payments-hub"):
        _write(p, n, ruleset, exceptions)
    lines = p.read_text().splitlines()
    rec = json.loads(lines[1])
    rec["gate_decision"] = "PROCEED"           # someone edits a blocked decision
    lines[1] = json.dumps(rec, sort_keys=True)
    p.write_text("\n".join(lines) + "\n")
    ok, msg = engine.verify_chain(str(p))
    assert not ok and "altered" in msg
