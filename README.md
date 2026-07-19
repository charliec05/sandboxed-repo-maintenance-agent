# Sandboxed Repository Maintenance Agent

A repository maintenance agent that gives an OpenAI Responses API model a small set of typed tools while keeping edits, commands, and run budgets under application control.

## What it implements

- Responses API function-calling loop that preserves reasoning and function-call items across turns
- Strict JSON-schema tools for file listing, literal search, bounded reads, exact replacement, tests, and diffs
- Write approval gate that defaults to deny
- Repository path validation that rejects absolute paths, parent traversal, `.git`, and symlink escapes
- Docker command sandbox with no network, memory/CPU/PID limits, dropped capabilities, and `no-new-privileges`
- Exact test-command allowlist, subprocess execution without a shell, wall-clock timeouts, and output caps
- JSONL audit trail plus turn, tool-call, and wall-clock budgets
- Deterministic offline evaluation harness for repeatable regression testing without API spend

## Architecture

```text
task -> Responses model -> typed tool call -> approval/policy -> workspace or sandbox
          ^                                                       |
          +------------ function output + audit event ------------+
```

The CLI defaults to Docker for live commands. `--sandbox local` exists for trusted development and CI, but it is a process policy layer rather than an operating-system security boundary.

## Run tests and evals

```bash
make check
```

The committed [benchmark report](benchmarks/offline-eval.json) is generated with:

```bash
python3 evals/run_evals.py > benchmarks/offline-eval.json
```

## Run with the OpenAI Responses API

```bash
python3 -m pip install -e .
export OPENAI_API_KEY=...
repo-agent \
  --repo /path/to/repository \
  --approve-writes \
  --docker-image python:3.12-alpine \
  "Fix the failing unit test and verify the smallest correct change"
```

The default model is `gpt-5.6-sol`; override it with `--model`. Select a Docker image that contains the target repository's test runtime. The adapter uses only the Python standard library and sends requests to `POST /v1/responses`.

## Security model

The agent is not granted arbitrary shell access. Tool arguments are validated before execution, every write requires approval, and live test commands run in a resource-limited Docker container with networking disabled. The mounted repository remains writable so approved patches and test artifacts can be produced; run against a disposable branch or worktree.

## Evaluation scope

The offline harness measures orchestration, policy enforcement, tool-result propagation, edits, and test verification over seeded maintenance tasks. It uses a scripted deterministic model so results are reproducible and do not represent live-model quality. Live model behavior should be evaluated separately against a larger task set.

