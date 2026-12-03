# Prompts used (final versions)

I set the position, the rule choices, the outcome logic and the scope; the assistant drafted and challenged.

**AI tools used:** Claude, for design drafting, the proof-of-concept code and tests, and challenge/review of the design.
I read, ran and validated the code myself (see the validation table below).

## 1. Design drafting prompt

"I am an enterprise architect preparing an architecture and governance-as-code case study for senior leaders.
Here is the brief (attached). My position: treat architecture governance like CI. Rules are versioned code, assessment is
automated with four explicit outcomes, every decision leaves reproducible evidence, and AI assists but never decides.
For each challenge, write: approach, required inputs, expected outputs, assumptions and limitations. Show how the
challenges connect through the rule, manifest, result and evidence contracts. Do not add technologies I did not
ask for. Keep it concise and vendor-neutral."

## 2. POC build prompt

"Build a small Python proof of concept for the automated tollgate checks challenge, with rules and evidence.
Requirements: rules as versioned YAML (id, version, severity, gate scope, rationale, applicability, check, remediation,
escalation); a manifest per solution; four rule outcomes (PASS, FAIL, EXCEPTION, INSUFFICIENT_INFORMATION) and a gate
decision (PROCEED, PROCEED_WITH_CONDITIONS, NEEDS_INFORMATION, BLOCKED); missing data must never pass; an exception
register with approver and expiry; hash-chained append-only evidence with manifest hash and ruleset version; one
cross-check of a declared value against a primary source; manual-review flags; four synthetic solutions covering each
outcome; automated tests including tamper detection; a CLI and a README. Deterministic: no AI in pass/fail."

## 3. Challenge prompt

"Act as a sceptical chief architect. List the five weakest points of this design and the questions you would ask.
Focus on self-declared inputs, rule coverage, evidence integrity, AI safety and cost. Do not rewrite the design."

## How outputs were validated

| Output | Validation |
|---|---|
| Rule engine | 16 automated tests, plus manual check of all four sample decisions |
| Evidence | Chain verification and a tamper test |
| Design claims | Compared with the brief's evaluation criteria; limitations stated |
| Concerns raised in review | Self-declaration risk led to the cross-check rule and the derive-and-verify design |
