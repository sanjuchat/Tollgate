"""Tollgate engine: evaluates versioned rules against an architecture manifest.

Rule outcomes : PASS, FAIL, EXCEPTION, INSUFFICIENT_INFORMATION (plus NOT_APPLICABLE for scoping).
Gate decisions: PROCEED, PROCEED_WITH_CONDITIONS, NEEDS_INFORMATION, BLOCKED.
Decisions are deterministic: no AI is involved in pass/fail.
"""
import hashlib
import json
import os
import uuid
from datetime import date, datetime, timezone

import yaml

ENGINE_VERSION = "0.1.0"
MISSING = object()

# Controlled vocabularies: teams cannot invent categories.
VOCAB = {
    "data.classification": ["public", "internal", "confidential", "restricted"],
    "tier": [1, 2, 3],
    "exposure": ["internet", "internal"],
}
REQUIRED_TOP_LEVEL = ["solution_id", "owner"]


# ---------- hashing ----------
def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# ---------- loading ----------
def load_yaml(path):
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------- field access ----------
def get_path(data, path):
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return MISSING
    return cur


def is_missing(value):
    # False and 0 are real answers, not missing.
    return value is MISSING or value is None or (isinstance(value, (str, list)) and len(value) == 0)


def fields_in(cond):
    if "all" in cond:
        return [f for c in cond["all"] for f in fields_in(c)]
    if "any" in cond:
        return [f for c in cond["any"] for f in fields_in(c)]
    return [cond["field"]]


# ---------- condition evaluation ----------
def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def eval_cond(cond, data):
    if "all" in cond:
        return all(eval_cond(c, data) for c in cond["all"])
    if "any" in cond:
        return any(eval_cond(c, data) for c in cond["any"])
    v = get_path(data, cond["field"])
    if "equals" in cond:
        return v == cond["equals"]
    if "in" in cond:
        return v in cond["in"]
    if "not_in" in cond:
        return v not in cond["not_in"]
    if "subset_of" in cond:
        return isinstance(v, list) and set(v) <= set(cond["subset_of"])
    if "none_of" in cond:
        return isinstance(v, list) and not (set(v) & set(cond["none_of"]))
    if "exists_nonempty" in cond:
        return not is_missing(v)
    if "lte" in cond:
        return _is_number(v) and v <= cond["lte"]
    if "gte" in cond:
        return _is_number(v) and v >= cond["gte"]
    raise ValueError(f"Unknown operator in condition: {cond}")


# ---------- manifest validation ----------
def validate_manifest(manifest):
    errors = []
    for key in REQUIRED_TOP_LEVEL:
        if is_missing(manifest.get(key, MISSING)):
            errors.append(f"Missing required field '{key}'")
    for field, allowed in VOCAB.items():
        v = get_path(manifest, field)
        if v is not MISSING and v not in allowed:
            errors.append(f"Invalid value {v!r} for '{field}'; allowed: {allowed}")
    return errors


# ---------- exceptions ----------
def _as_date(v):
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def find_exception(exceptions, solution_id, rule_id, today):
    """Return (active_exception, expired_exception)."""
    expired = None
    for ex in exceptions:
        if ex.get("solution_id") == solution_id and ex.get("rule_id") == rule_id and ex.get("status") == "approved":
            if _as_date(ex["expires_on"]) >= today:
                return ex, None
            expired = ex
    return None, expired


# ---------- rule evaluation ----------
def evaluate_rule(rule, manifest, gate, exceptions, today):
    base = {
        "rule_id": rule["id"],
        "rule_version": rule["version"],
        "title": rule["title"],
        "severity": rule["severity"],
    }
    if gate not in rule["gates"]:
        return {**base, "outcome": "NOT_APPLICABLE", "reason": f"Rule is not in scope for gate '{gate}'"}

    applies = rule.get("applies_when")
    if applies:
        missing = [f for f in fields_in(applies) if is_missing(get_path(manifest, f))]
        if missing:
            return {**base, "outcome": "INSUFFICIENT_INFORMATION", "missing_fields": missing,
                    "reason": "Cannot determine whether this rule applies"}
        if not eval_cond(applies, manifest):
            return {**base, "outcome": "NOT_APPLICABLE", "reason": "Rule condition not met for this solution"}

    missing = [f for f in dict.fromkeys(fields_in(rule["check"])) if is_missing(get_path(manifest, f))]
    if missing:
        return {**base, "outcome": "INSUFFICIENT_INFORMATION", "missing_fields": missing,
                "reason": "Required input is missing; the rule cannot be evaluated"}

    if eval_cond(rule["check"], manifest):
        result = {**base, "outcome": "PASS", "reason": "Check satisfied"}
    else:
        active, expired = find_exception(exceptions, manifest["solution_id"], rule["id"], today)
        if active:
            result = {**base, "outcome": "EXCEPTION", "exception_id": active["id"],
                      "approved_by": active["approved_by"], "expires_on": str(_as_date(active["expires_on"])),
                      "conditions": active.get("conditions"),
                      "reason": "Check failed but an approved, unexpired exception applies"}
        else:
            reason = "Check failed"
            if expired:
                reason += f"; exception {expired['id']} expired on {_as_date(expired['expires_on'])}"
            result = {**base, "outcome": "FAIL", "reason": reason, "remediation": rule["remediation"],
                      "escalate_to": rule["escalation"]}
    if rule.get("manual_review") and result["outcome"] in ("PASS", "EXCEPTION", "FAIL"):
        result["manual_review"] = rule["manual_review"]
    return result


# ---------- gate decision ----------
def decide(results, validation_errors):
    if validation_errors:
        return "NEEDS_INFORMATION"   # inputs cannot be trusted
    sev = lambda r: r["severity"]
    out = lambda r: r["outcome"]
    if any(out(r) == "FAIL" and sev(r) == "blocking" for r in results):
        return "BLOCKED"
    if any(out(r) == "INSUFFICIENT_INFORMATION" and sev(r) == "blocking" for r in results):
        return "NEEDS_INFORMATION"
    if any(out(r) == "EXCEPTION" for r in results):
        return "PROCEED_WITH_CONDITIONS"
    if any(out(r) in ("FAIL", "INSUFFICIENT_INFORMATION") and sev(r) == "major" for r in results):
        return "PROCEED_WITH_CONDITIONS"
    return "PROCEED"   # advisory findings are reported but do not change the decision


# ---------- assessment ----------
def assess(manifest, gate, ruleset, exceptions, today):
    errors = validate_manifest(manifest)
    results = [evaluate_rule(r, manifest, gate, exceptions, today) for r in ruleset["rules"]]
    decision = decide(results, errors)
    escalations = []
    for r in results:
        if r["outcome"] == "FAIL":
            escalations.append({"rule_id": r["rule_id"], "to": r["escalate_to"], "why": "Failed rule"})
        elif r["outcome"] == "INSUFFICIENT_INFORMATION":
            escalations.append({"rule_id": r["rule_id"], "to": f"owner:{manifest.get('owner', 'unknown')}",
                                "why": "Information requested: " + ", ".join(r["missing_fields"])})
    manual = [{"rule_id": r["rule_id"], "check": r["manual_review"]} for r in results if r.get("manual_review")]
    return {"validation_errors": errors, "results": results, "gate_decision": decision,
            "escalations": escalations, "manual_review_required": manual}


# ---------- evidence (append-only, hash-chained) ----------
def _last_hash(path):
    if not os.path.exists(path):
        return "GENESIS"
    last = None
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                last = line
    return json.loads(last)["record_hash"] if last else "GENESIS"


def write_evidence(path, manifest, gate, assessment, ruleset, rules_path, exceptions_path, now=None):
    record = {
        "run_id": str(uuid.uuid4()),
        "timestamp_utc": (now or datetime.now(timezone.utc)).isoformat(),
        "engine_version": ENGINE_VERSION,
        "gate": gate,
        "solution_id": manifest.get("solution_id"),
        "manifest_sha256": sha256_text(canonical(manifest)),
        "ruleset_version": ruleset["ruleset_version"],
        "ruleset_sha256": sha256_file(rules_path),
        "exceptions_register_sha256": sha256_file(exceptions_path),
        **assessment,
        "prev_hash": _last_hash(path),
    }
    record["record_hash"] = sha256_text(canonical(record))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, sort_keys=True) + "\n")
    return record


def verify_chain(path):
    if not os.path.exists(path):
        return False, "Evidence file not found"
    prev = "GENESIS"
    n = 0
    with open(path, "r", encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if not line.strip():
                continue
            rec = json.loads(line)
            claimed = rec.pop("record_hash")
            if rec["prev_hash"] != prev:
                return False, f"Chain broken at record {i}: prev_hash mismatch"
            if sha256_text(canonical(rec)) != claimed:
                return False, f"Record {i} has been altered (hash mismatch)"
            prev = claimed
            n += 1
    return True, f"Evidence chain intact: {n} records verified"
