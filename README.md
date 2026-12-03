# Architecture Tollgate POC (Challenges 2, 3 and 4, thin slice)

A small, deterministic tollgate that applies version-controlled architecture rules to a solution's
architecture manifest and produces tamper-evident evidence. All data is synthetic.

## Run it (Python 3.9+)
```
pip install -r requirements.txt
python run_tollgate.py --gate design --today 2026-12-03 --reset   # assess all 4 sample solutions
python run_tollgate.py --verify                                   # verify the evidence chain
python -m pytest -q                                               # 16 tests
python run_tollgate.py --gate pre-build --reset                   # same solutions at another gate
```
Outputs: `outputs/results/<solution>.json` (one evidence record each) and `outputs/evidence.jsonl` (append-only).

## What the POC demonstrates
| Sample | Gate decision | Why |
|---|---|---|
| orders-api | PROCEED | All applicable rules pass |
| payments-hub | BLOCKED | Blocking failures: weak auth, no in-transit encryption; plus a declared "no PII" contradicted by the API fields |
| crm-lite | NEEDS_INFORMATION | Required fields missing; the engine never treats missing data as a pass |
| loyalty-app | PROCEED_WITH_CONDITIONS | PII in an unapproved region, covered by an approved exception that expires 2027-03-31; ADR quality flagged for manual review |

## Design in brief
- **Rules** (`rules/rules.yaml`): id, version, severity (blocking / major / advisory), gate scope, rationale,
  applicability condition, check, remediation, escalation owner. Declarative, so reviewable by non-developers.
- **Manifest** (`manifests/*.yaml`): what a delivery team declares. Controlled vocabularies reject invented values.
- **Rule outcomes:** PASS, FAIL, EXCEPTION, INSUFFICIENT_INFORMATION (NOT_APPLICABLE records scoping).
- **Gate decision:** invalid input -> NEEDS_INFORMATION; blocking FAIL -> BLOCKED; blocking missing info -> NEEDS_INFORMATION;
  exception or major finding -> PROCEED_WITH_CONDITIONS; otherwise PROCEED. Advisory findings are reported only.
- **Exceptions** (`exceptions/exceptions.yaml`): per solution and rule, with approver and expiry. Expired = FAIL again.
- **Evidence:** manifest hash, ruleset version and file hash, exception-register hash, per-rule results, decision,
  escalations, timestamp, and a hash chain so any edit to past records is detected.
- **Cross-check:** DATA-002 compares a self-declared value with a primary source (API fields). This is the
  pattern for reducing reliance on self-declaration.
- **No AI in pass/fail.** Results are reproducible for an auditor.

## Validation
- 16 automated tests: each outcome, gate scoping, `False` treated as a real answer, expiry, exception specificity,
  cross-check, invalid vocabulary, manual-review flag, determinism, evidence content, chain verification, tamper detection.
- Manual walkthrough of the four sample decisions against the rules (table above).
- Needs human review: rule content and thresholds, ADR quality, exception approval, and whether a manifest is truthful.

## Implemented vs designed only
| Implemented | Designed only |
|---|---|
| Rule format and 8 sample rules | Rule authoring workflow, pull-request review, rule CI |
| Tollgate engine, four outcomes, gate decision | Pipeline and workflow integration, gate-by-gate triggers |
| Exception register with expiry | Approval workflow, notifications, expiry alerts |
| Hash-chained evidence, verify, tamper test | Signed evidence, immutable store, retention policy |
| Manual-review flagging | Reviewer queue, checklists, SLAs |
| One cross-check (API fields) | Deriving facts from IaC, gateway, catalogue and scan results |
| | AI reviewer agents, transition paths, metrics and dashboards |

## Limitations and steps to production
- Manifest is self-declared; production adds derivation and cross-verification from IaC, gateways, catalogues and scans.
- Small rule DSL; production could adopt a policy engine such as OPA, keeping the same rule metadata.
- Local files and a hash chain; production needs signing, an append-only store, access control and retention.
- Single-process, no concurrency or authentication. Start in advisory mode, then move to blocking.

## Layout
`rules/` rules | `manifests/` sample inputs | `exceptions/` register | `tollgate/engine.py` logic |
`run_tollgate.py` CLI | `tests/` tests | `outputs/` generated results and evidence | `PROMPTS.md` prompts used
