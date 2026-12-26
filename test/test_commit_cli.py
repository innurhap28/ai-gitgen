import subprocess
import sys
from unittest.mock import Mock

import pytest

from src.ai_gitgen import cli


@pytest.fixture
def repository(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    monkeypatch.setattr(sys, "argv", ["ai-gitgen", "commit"])
    return tmp_path


def test_commit_without_staged_changes(repository, monkeypatch, capsys):
    generate = Mock(side_effect=AssertionError("unexpected API request"))
    monkeypatch.setattr(cli, "generate_with_validation", generate)

    assert cli.run_cli() == 0
    assert "커밋할 변경 사항이 없습니다." in capsys.readouterr().out

    (repository / "new.txt").write_text("new work")
    assert cli.run_cli() == 0
    assert "git add <파일>" in capsys.readouterr().out
    generate.assert_not_called()


@pytest.mark.parametrize("command", ["commit", "pr"])
def test_prompt_only_includes_staged_changes(command, repository, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["ai-gitgen", command])
    staged_file = repository / "selected.txt"
    staged_file.write_text("staged content")
    subprocess.run(["git", "add", "selected.txt"], check=True)
    staged_file.write_text("later edit")
    (repository / "untracked.txt").write_text("other work")

    result = "feat: 파일 추가" if command == "commit" else {"title": "파일 추가", "body": "본문"}
    generate = Mock(return_value=result)
    monkeypatch.setattr(cli, "generate_with_validation", generate)
    assert cli.run_cli() == 0
    generate.assert_called_once()
    prompt = generate.call_args.kwargs["prompt"]
    assert "selected.txt" in prompt
    assert "staged content" in prompt
    assert "later edit" not in prompt
    assert "untracked.txt" not in prompt


@pytest.mark.parametrize("command", ["commit", "pr"])
def test_reason_reaches_generation_prompt(command, repository, monkeypatch):
    (repository / "selected.txt").write_text("change")
    subprocess.run(["git", "add", "selected.txt"], check=True)
    reason = "사용자가 변경 목적을 알 수 있도록"
    monkeypatch.setattr(sys, "argv", ["ai-gitgen", command, "--reason", reason])
    result = "feat: 설명 추가" if command == "commit" else {"title": "설명 추가", "body": "본문"}
    generate = Mock(return_value=result)
    monkeypatch.setattr(cli, "generate_with_validation", generate)

    assert cli.run_cli() == 0
    assert reason in generate.call_args.kwargs["prompt"]
