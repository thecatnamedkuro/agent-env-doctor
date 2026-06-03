from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3}
DOC_NAMES = ["README.md", "AGENTS.md", "CLAUDE.md", ".cursorrules", ".github/copilot-instructions.md"]
COMMAND_HINTS = {
    "python": ["pyproject.toml", "requirements.txt", "setup.py", "tox.ini"],
    "uv": ["uv.lock"],
    "node": ["package.json"],
    "npm": ["package-lock.json"],
    "pnpm": ["pnpm-lock.yaml"],
    "yarn": ["yarn.lock"],
    "docker": ["Dockerfile", "docker-compose.yml", "compose.yml"],
    "make": ["Makefile"],
}
PRIVATE_PATH_RE = re.compile(r"(?<![\w.-])/(?:Users|home)/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._@+-]+)+")
CODE_COMMAND_RE = re.compile(r"```(?:bash|sh|shell|console)?\n(?P<body>.*?)```", re.DOTALL | re.IGNORECASE)
PROMPT_RE = re.compile(r"^\s*(?:[$>]\s*)?(?P<cmd>[A-Za-z0-9_.+-]+)(?:\s|$)")


@dataclass
class Finding:
    severity: str
    check: str
    message: str
    path: str | None = None


def iter_files(root: Path) -> Iterable[Path]:
    ignored = {".git", ".venv", "venv", "node_modules", "dist", "build", "__pycache__", ".pytest_cache"}
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ignored]
        for name in files:
            yield Path(base) / name


def exists(root: Path, rel: str) -> bool:
    return (root / rel).exists()


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def check_toolchain(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    detected = {cmd: [rel for rel in clues if exists(root, rel)] for cmd, clues in COMMAND_HINTS.items()}
    detected = {cmd: clues for cmd, clues in detected.items() if clues}
    if not detected:
        findings.append(Finding("medium", "toolchain", "No common toolchain files found; agents may not know how to install or test this repo."))
    for cmd, clues in sorted(detected.items()):
        if shutil.which(cmd) is None:
            findings.append(Finding("medium", "missing-command", f"`{cmd}` is implied by {', '.join(clues)} but is not available on this machine."))
        else:
            findings.append(Finding("info", "toolchain", f"`{cmd}` detected from {', '.join(clues)}."))
    locks = [name for name in ["package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lock", "bun.lockb"] if exists(root, name)]
    if len(locks) > 1:
        findings.append(Finding("medium", "mixed-node-lockfiles", f"Multiple Node package-manager lockfiles found: {', '.join(locks)}."))
    py_locks = [name for name in ["uv.lock", "poetry.lock", "Pipfile.lock"] if exists(root, name)]
    if len(py_locks) > 1:
        findings.append(Finding("low", "mixed-python-lockfiles", f"Multiple Python workflow lockfiles found: {', '.join(py_locks)}."))
    return findings


def check_docs(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    doc_paths = [root / rel for rel in DOC_NAMES if (root / rel).exists()]
    if not any((root / rel).exists() for rel in ["AGENTS.md", "CLAUDE.md", ".cursorrules", ".github/copilot-instructions.md"]):
        findings.append(Finding("low", "agent-runbook", "No agent-facing runbook found (AGENTS.md, CLAUDE.md, .cursorrules, or .github/copilot-instructions.md)."))
    combined = "\n".join(read_text(p) for p in doc_paths)
    mentions_env = ".env" in combined or any(p.name == ".env" for p in root.glob(".env*"))
    has_env_example = any(exists(root, rel) for rel in [".env.example", ".env.sample", "example.env"])
    if mentions_env and not has_env_example:
        findings.append(Finding("medium", "env-example", "`.env` is mentioned but no `.env.example`, `.env.sample`, or `example.env` exists."))
    for path in doc_paths:
        text = read_text(path)
        for m in PRIVATE_PATH_RE.finditer(text):
            findings.append(Finding("high", "private-path", f"Agent-facing docs contain a local absolute path: `{m.group(0)}`.", str(path.relative_to(root))))
        for block in CODE_COMMAND_RE.finditer(text):
            for line in block.group("body").splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith(("#", "export ", "cd ")):
                    continue
                m = PROMPT_RE.match(stripped)
                if not m:
                    continue
                cmd = m.group("cmd")
                if cmd in {"python", "python3"}:
                    continue
                if cmd in {"pip", "pytest", "uv", "npm", "pnpm", "yarn", "docker", "make", "node"} and shutil.which(cmd) is None:
                    findings.append(Finding("medium", "doc-command-missing", f"Documented command `{cmd}` is not available on this machine.", str(path.relative_to(root))))
    return findings


def check_repo_hygiene(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    if not exists(root, "README.md"):
        findings.append(Finding("high", "readme", "Missing README.md."))
    if not any(exists(root, name) for name in ["LICENSE", "LICENSE.md", "COPYING"]):
        findings.append(Finding("low", "license", "No license file found."))
    if exists(root, "pyproject.toml") and not any((root / d).exists() for d in ["tests", "test"]):
        findings.append(Finding("low", "tests", "Python project has pyproject.toml but no tests/ directory."))
    if exists(root, "package.json") and not any(exists(root, rel) for rel in [".nvmrc", ".node-version", "volta.json"]):
        findings.append(Finding("low", "node-version", "Node project has package.json but no obvious Node version pin (.nvmrc, .node-version, or volta.json)."))
    return findings


def diagnose(root: Path) -> dict:
    root = root.resolve()
    findings = check_repo_hygiene(root) + check_toolchain(root) + check_docs(root)
    penalty = {"info": 0, "low": 4, "medium": 10, "high": 25}
    score = max(0, 100 - sum(penalty[f.severity] for f in findings))
    return {"path": str(root), "score": score, "findings": [asdict(f) for f in findings]}


def render_markdown(report: dict) -> str:
    rows = sorted(report["findings"], key=lambda f: (-SEVERITY_ORDER[f["severity"]], f["check"], f.get("path") or ""))
    out = ["# Agent environment preflight", "", f"Score: {report['score']}/100", ""]
    if not rows:
        out.append("No findings. This repository looks straightforward for a coding agent.")
        return "\n".join(out)
    out.extend(["| Severity | Check | Message | Path |", "| --- | --- | --- | --- |"])
    for f in rows:
        out.append(f"| {f['severity']} | {f['check']} | {f['message']} | {f.get('path') or ''} |")
    return "\n".join(out)


def sarif_level(severity: str) -> str:
    return {"high": "error", "medium": "warning", "low": "note", "info": "none"}.get(severity, "warning")


def render_sarif(report: dict) -> dict:
    """Return a minimal SARIF 2.1.0 report for GitHub code scanning."""
    rules = {}
    results = []
    for finding in report["findings"]:
        rule_id = f"agent-env-doctor/{finding['check']}"
        if rule_id not in rules:
            rules[rule_id] = {
                "id": rule_id,
                "name": finding["check"],
                "shortDescription": {"text": finding["check"].replace("-", " ")},
                "help": {"text": "Improve repository setup and documentation so coding agents can run reliably."},
                "defaultConfiguration": {"level": sarif_level(finding["severity"])},
            }
        result = {
            "ruleId": rule_id,
            "level": sarif_level(finding["severity"]),
            "message": {"text": finding["message"]},
        }
        if finding.get("path"):
            result["locations"] = [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": finding["path"]},
                        "region": {"startLine": 1},
                    }
                }
            ]
        results.append(result)
    return {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "agent-env-doctor",
                        "informationUri": "https://github.com/thecatnamedkuro/agent-env-doctor",
                        "rules": sorted(rules.values(), key=lambda r: r["id"]),
                    }
                },
                "results": results,
                "properties": {"score": report["score"]},
            }
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Preflight repositories for AI coding-agent environment readiness.")
    parser.add_argument("path", nargs="?", default=".", help="Repository path to inspect (default: current directory).")
    parser.add_argument("--format", choices=["markdown", "json", "sarif"], default="markdown", help="Output format.")
    parser.add_argument("--fail-on", choices=["low", "medium", "high"], help="Exit with code 1 if any finding at this severity or higher exists.")
    args = parser.parse_args(argv)
    report = diagnose(Path(args.path))
    if args.format == "json":
        print(json.dumps(report, indent=2, sort_keys=True))
    elif args.format == "sarif":
        print(json.dumps(render_sarif(report), indent=2, sort_keys=True))
    else:
        print(render_markdown(report))
    if args.fail_on:
        threshold = SEVERITY_ORDER[args.fail_on]
        if any(SEVERITY_ORDER[f["severity"]] >= threshold for f in report["findings"]):
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
