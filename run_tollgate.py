"""Run the tollgate over one manifest or all manifests, writing results and evidence."""
import argparse
import glob
import json
import os
import sys
from datetime import date

from tollgate import engine

HERE = os.path.dirname(os.path.abspath(__file__))
RULES = os.path.join(HERE, "rules", "rules.yaml")
EXCEPTIONS = os.path.join(HERE, "exceptions", "exceptions.yaml")
MANIFESTS = os.path.join(HERE, "manifests")
OUT = os.path.join(HERE, "outputs")
EVIDENCE = os.path.join(OUT, "evidence.jsonl")


def main():
    p = argparse.ArgumentParser(description="Architecture tollgate POC")
    p.add_argument("--gate", default="design", choices=["design", "pre-build", "pre-prod"])
    p.add_argument("--manifest", help="Path to one manifest (default: all in manifests/)")
    p.add_argument("--today", help="Override today's date (YYYY-MM-DD) for reproducible runs")
    p.add_argument("--reset", action="store_true", help="Clear previous evidence before running")
    p.add_argument("--verify", action="store_true", help="Verify the evidence chain and exit")
    a = p.parse_args()

    if a.verify:
        ok, msg = engine.verify_chain(EVIDENCE)
        print(msg)
        sys.exit(0 if ok else 1)

    today = date.fromisoformat(a.today) if a.today else date.today()
    ruleset = engine.load_yaml(RULES)
    exceptions = engine.load_yaml(EXCEPTIONS)["exceptions"]
    if a.reset and os.path.exists(EVIDENCE):
        os.remove(EVIDENCE)
    os.makedirs(os.path.join(OUT, "results"), exist_ok=True)

    paths = [a.manifest] if a.manifest else sorted(glob.glob(os.path.join(MANIFESTS, "*.yaml")))
    print(f"Ruleset {ruleset['ruleset_version']} | gate: {a.gate} | date: {today}\n")
    print(f"{'SOLUTION':<14}{'DECISION':<26}{'PASS':>5}{'FAIL':>6}{'EXC':>5}{'INFO':>6}{'N/A':>5}")
    for path in paths:
        manifest = engine.load_yaml(path)
        assessment = engine.assess(manifest, a.gate, ruleset, exceptions, today)
        record = engine.write_evidence(EVIDENCE, manifest, a.gate, assessment, ruleset, RULES, EXCEPTIONS)
        with open(os.path.join(OUT, "results", f"{manifest['solution_id']}.json"), "w") as f:
            json.dump(record, f, indent=2, sort_keys=True)
        c = {k: 0 for k in ("PASS", "FAIL", "EXCEPTION", "INSUFFICIENT_INFORMATION", "NOT_APPLICABLE")}
        for r in assessment["results"]:
            c[r["outcome"]] += 1
        print(f"{manifest['solution_id']:<14}{assessment['gate_decision']:<26}{c['PASS']:>5}{c['FAIL']:>6}"
              f"{c['EXCEPTION']:>5}{c['INSUFFICIENT_INFORMATION']:>6}{c['NOT_APPLICABLE']:>5}")
        for r in assessment["results"]:
            if r["outcome"] in ("FAIL", "EXCEPTION", "INSUFFICIENT_INFORMATION"):
                extra = r.get("remediation") or ("missing: " + ", ".join(r["missing_fields"]) if r.get("missing_fields") else r.get("conditions", ""))
                print(f"    {r['outcome']:<25}{r['rule_id']:<10}{r['reason']}")
                if extra:
                    print(f"{'':<39}-> {extra}")
        for m in assessment["manual_review_required"]:
            print(f"    MANUAL REVIEW            {m['rule_id']:<10}{m['check']}")
        for e in assessment["validation_errors"]:
            print(f"    INVALID INPUT: {e}")
    print(f"\nEvidence written to {os.path.relpath(EVIDENCE, HERE)}  (verify: python run_tollgate.py --verify)")


if __name__ == "__main__":
    main()
