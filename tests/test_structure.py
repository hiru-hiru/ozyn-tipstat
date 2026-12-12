import inspect
from pathlib import Path

import agent.main

AGENT_DIR = Path(__file__).resolve().parents[1] / "agent"


def _agent_files():
    return sorted(AGENT_DIR.glob("*.py"))


def test_pay_only_via_gate():
    for path in _agent_files():
        text = path.read_text(encoding="utf-8")
        if path.name != "money_gate.py":
            assert "request_approval(" not in text, f"request_approval( found in {path.name}"
            assert "#pay-button" not in text, f"#pay-button found in {path.name}"


def test_no_mock_in_agent():
    for path in _agent_files():
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "/mock" in line:
                assert path.name == "browser_agent.py", f"/mock found in {path.name}:{lineno}"
                assert '"/mock"' in line or '"/mock/"' in line


def test_no_enter_key():
    for path in _agent_files():
        text = path.read_text(encoding="utf-8")
        assert "press(" not in text, f"press( found in {path.name}"
        assert '"Enter"' not in text and "'Enter'" not in text, f"Enter found in {path.name}"


def test_run_signature():
    params = list(inspect.signature(agent.main.run).parameters)
    assert params == ["message", "chat", "shop_url"]
