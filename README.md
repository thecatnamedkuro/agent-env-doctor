# agent-env-doctor

`agent-env-doctor` is a local-first CLI that preflights a repository before you hand it to an AI coding agent. It looks for environment and runbook problems that commonly waste agent loops: missing tool declarations, mixed lockfiles, hidden `.env` requirements, private-path instructions, and undocumented setup/test commands.

It does **not** call an LLM or send code anywhere.

## Why this exists

Agentic coding is getting better, but a lot of failures are still boring environment failures: the agent cannot infer whether to use `uv`, `npm`, `pnpm`, Docker, a specific Python version, or secret setup steps buried in a private shell profile. This tool produces a tiny preflight checklist that can be used locally, in CI, or before opening a "please let an agent work here" issue.

Commercial angle: the open-source CLI can grow into a team dashboard/API for tracking agent environment readiness across many repos.

## Install

```bash
python -m pip install agent-env-doctor
```

From a checkout:

```bash
python -m pip install -e '.[test]'
```

## Usage

```bash
agent-env-doctor .
agent-env-doctor . --format json
agent-env-doctor . --format sarif > agent-env-doctor.sarif
agent-env-doctor . --fail-on medium
```

Example Markdown output:

```text
# Agent environment preflight

Score: 82/100

| Severity | Check | Message |
| --- | --- | --- |
| medium | env-example | `.env` is mentioned but no `.env.example` or `.env.sample` exists. |
```

## Checks

- Detects project toolchain clues: Python, Node, Docker, Make, uv, npm, pnpm, yarn.
- Flags multiple package-manager lockfiles in the same ecosystem.
- Flags `.env` requirements without a public example file.
- Flags private/local absolute paths in agent-facing docs such as `README.md`, `AGENTS.md`, and `CLAUDE.md`.
- Flags missing agent runbook docs when no `AGENTS.md`, `CLAUDE.md`, `.cursorrules`, or `.github/copilot-instructions.md` exists.
- Flags referenced commands that are not available on the current machine.
- Emits Markdown, JSON, or SARIF so findings can be read locally or uploaded to GitHub code scanning.

## CI

```yaml
name: agent-env-doctor
on: [push, pull_request]
jobs:
  preflight:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.x'
      - run: python -m pip install agent-env-doctor
      - run: agent-env-doctor . --fail-on high
```

## Development

```bash
python -m pip install -e '.[test]' build
pytest
agent-env-doctor . --format json
agent-env-doctor . --format sarif > /tmp/agent-env-doctor.sarif
python -m build --sdist --wheel
```

## License

MIT
