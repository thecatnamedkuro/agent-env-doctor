import json
from pathlib import Path

from agent_env_doctor.cli import diagnose, main, render_sarif


def test_diagnose_flags_env_without_example(tmp_path: Path):
    (tmp_path / "README.md").write_text("Copy .env before running.\n", encoding="utf-8")
    report = diagnose(tmp_path)
    checks = {f["check"] for f in report["findings"]}
    assert "env-example" in checks
    assert report["score"] < 100


def test_diagnose_detects_private_path(tmp_path: Path):
    private_path = "/" + "home" + "/example/private-tool/start.sh"
    (tmp_path / "README.md").write_text(f"Run {private_path} first.\n", encoding="utf-8")
    report = diagnose(tmp_path)
    private = [f for f in report["findings"] if f["check"] == "private-path"]
    assert private
    assert private[0]["severity"] == "high"


def test_cli_json_output(tmp_path: Path, capsys):
    (tmp_path / "README.md").write_text("hello\n", encoding="utf-8")
    code = main([str(tmp_path), "--format", "json"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert "score" in data
    assert data["path"] == str(tmp_path.resolve())


def test_fail_on_threshold(tmp_path: Path):
    private_path = "/" + "Users" + "/example/secret/worktree"
    (tmp_path / "README.md").write_text(f"Use {private_path}.\n", encoding="utf-8")
    assert main([str(tmp_path), "--fail-on", "high"]) == 1


def test_render_sarif_has_rules_results_and_score(tmp_path: Path):
    (tmp_path / "README.md").write_text("Copy .env before running.\n", encoding="utf-8")
    report = diagnose(tmp_path)
    sarif = render_sarif(report)
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["tool"]["driver"]["name"] == "agent-env-doctor"
    assert sarif["runs"][0]["results"]
    assert sarif["runs"][0]["properties"]["score"] == report["score"]


def test_cli_sarif_output_is_json(tmp_path: Path, capsys):
    (tmp_path / "README.md").write_text("Copy .env before running.\n", encoding="utf-8")
    code = main([str(tmp_path), "--format", "sarif"])
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["runs"][0]["results"][0]["ruleId"].startswith("agent-env-doctor/")
