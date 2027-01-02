# pstack on Random Timer

Source: https://github.com/backnotprop/pstack, a mirror of https://github.com/cursor/plugins/tree/main/pstack (v0.15.51, MIT, Lauren Tan / poteto)

> If you want to go fast, go deep first. Write less, higher-quality code. Fearless parallelism only after agents can prove work.

## What is installed

| Part | Claude Code (`.claude/skills/`) | Cursor (`.cursor/skills/`) |
|------|------|------|
| 24 `principle-*` skills and `unslop` | yes | yes |
| `poteto-mode`, Random Timer's own version | yes | yes |
| 20 playbooks in `poteto-mode/playbooks/` | yes | use `/add-plugin pstack` |
| 27 other skills (`blast-radius`, `interrogate`, `how`, `why`, `tdd`, ...) | yes | use `/add-plugin pstack` |

Start with `poteto-mode`. It picks the playbook and says which Random Timer rules win over pstack's. The other skills stay out of Claude's skill list until something reads them. The model for each subagent role is in `.claude/rules/pstack-models.md`.

## Left out

- `make-bot-ui`, the autopilot playbooks and the `watch-pr` tool: they need Cursor automations, one agent per PR, or GitHub calls that cloud sessions refuse.
- `statechart` and the two formal verification skills: 5 MB of TLA+ tooling. Add them if a timer state bug needs a proof.
- `typescript-best-practices` and `ketchup-video`: not a TypeScript app, and no video step.
- `setup-pstack`: replaced by `.claude/rules/pstack-models.md`.

## Update

Review the upstream diff, change `COMMIT` in `scripts/sync_pstack.py` and `PIN` in `scripts/pstack_gate.py`, then run `python3 scripts/sync_pstack.py` and the gate.

## Principle index (steer by name)

### Build less / rethink

- Laziness Protocol · Foundational Thinking · Redesign from First Principles · Attack the Premise
- Subtract Before You Add · Minimize Reader Load · Outcome-Oriented Execution · Experience First
- Exhaust the Design Space · Build the Lever

### Architecture

- Model the Domain · Boundary Discipline · Type System Discipline · Make Operations Idempotent
- Migrate Callers Then Delete Legacy APIs · Separate Before Serializing Shared State

### Verification

- Prove It Works · Fix Root Causes · Sequence Work into Verifiable Units · Test Behavior, Not Implementation · Explain the Number

### Delegation / meta

- Guard the Context Window · Never Block on the Human · Encode Lessons in Structure

## Stack placement

| Layer | Tooling |
|-------|---------|
| Invariant contract | AGENTS.md / CLAUDE.md |
| Phase loop | OpenGSD |
| Feature SDD | Spec Kit + BMAD-lite |
| Process skills | Superpowers |
| Learning capture | Compound lite |
| **Rigor / principles** | **pstack (this doc)** |

## Gate

```bash
python3 scripts/pstack_gate.py --json
```

## Optional host plugin

In Cursor Agent chat: `/add-plugin pstack` then `/setup-pstack`. Vendored principles still apply when the marketplace plugin is absent.

## Attribution

See `third_party/pstack/`.
