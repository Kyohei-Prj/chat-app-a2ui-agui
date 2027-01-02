<!-- File name: .aidd/adr/ADR-NNNN-<kebab-title>.md  (NNNN = highest existing number + 1) -->
<!-- Keep to about one page. Supersede, never rewrite: set this file's Status to Superseded and let the new ADR reference it. -->
# ADR-0001: LLM-orchestrated minimal wiring for the ontology pipeline (no state machine)

- **Status:** Accepted
- **Date:** 2027-01-02

## Context

The omoikane prototype implements the document → ontology pipeline as a strict 13-state machine with schema gates, a human review gate, and bounded repair loops driven by an external Orchestrator. The chat app must deliver the same six-stage pipeline (rule extraction → CQ generation → term definition → ontology design → fidelity audit → SPARQL generation) inside a single ADK run. Two forces constrain the design: the project's minimalism rule (least code for expected behavior), and a hard ADK 2.17.1 limitation — `AgentTool` runs children in discarded nested sessions that cannot pause/resume, so any human gate must live on the root agent regardless of orchestration style. The user explicitly chose to rely on AgentTool and LLM capability instead of porting the state machine.

## Decision

The root agent's LLM, guided by `SYSTEM_PROMPT`, decides stage order and calls the six `AgentTool` subagents; stage outputs pass inline as text through the root context. Failures (audit findings, CQ gaps, SPARQL defects) are re-delegated flexibly by the root to the appropriate subagent within the run — no state machine, no schema-validation gates, no automated repair scripts. The one deliberate exception: the ontology design stage emits an axiom-ledger JSON that a deterministic rdflib-based backend tool converts to Turtle, because direct LLM Turtle generation is error-prone; this is a data contract for the converter tool, not a validation gate.

## Consequences

- Stage ordering and output validity are not mechanically enforced; reliability rests on prompts and model capability. Misbehavior is visible in the run trace, and the fix lever is stronger prompting, not orchestration code.
- Long business text round-trips through the root model's context (AgentTool args/results), creating token pressure on the local llama-server; prompts instruct condensation of intermediate outputs.
- Far less code than the prototype pipeline; consistent with AGENTS.md minimalism.
- Reversible: a state machine or validation gates can be layered on later without reworking the subagent prompts.
- Audit/verification results are surfaced to the user; resolution loops are bounded only by the run itself.

## Alternatives

- **Prototype-style state machine with schema gates and repair loops** (omoikane `scripts/state/state_machine.py`): higher reliability and auditability, but far more code, an external orchestrator concept that does not fit a single ADK run, and it would violate the minimalism rule. Rejected by user decision.
- **Deterministic Python pipeline with fixed stage order**: would remove LLM judgment from ordering, but adds orchestration code and a second execution model beside ADK; rejected for the same minimalism reasons.