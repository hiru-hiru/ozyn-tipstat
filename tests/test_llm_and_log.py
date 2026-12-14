import io
import json
import urllib.error

import pytest

from agent.llm import LLMError, OpenAICompatLLM, ToolCall, from_env, tool
from agent.run_log import RunLog
from tests.fakes import DownLLM, FakeLLM


class _FakeResponse:
    def __init__(self, payload: dict):
        self._data = json.dumps(payload).encode()

    def read(self):
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_run_log_masks_otp_and_code(tmp_path):
    log = RunLog("r1", str(tmp_path))
    log.event("otp", otp="123456", code="654321", note="sign-in")
    rec = json.loads(log.path.read_text().splitlines()[0])
    assert rec["otp"] == "******"
    assert rec["code"] == "******"
    assert rec["kind"] == "otp"
    assert rec["run_id"] == "r1"
    assert rec["note"] == "sign-in"
    assert "ts" in rec


def test_openai_client_parses_tool_call(monkeypatch):
    payload = {
        "choices": [
            {"message": {"tool_calls": [{"function": {"name": "click", "arguments": '{"ref": 3}'}}]}}
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=None: _FakeResponse(payload))
    llm = OpenAICompatLLM("http://x/v1", "k", "m")
    assert llm.call("browser", "s", "u", [tool("click", "Click", {"ref": {"type": "integer"}}, ["ref"])]) == ToolCall(
        "click", {"ref": 3}
    )
    assert len(llm.calls) == 1
    assert llm.calls[0]["role"] == "browser"
    assert llm.calls[0]["prompt_tokens"] == 10
    assert llm.calls[0]["completion_tokens"] == 5


def test_openai_client_returns_none_without_tool_call(monkeypatch):
    payload = {"choices": [{"message": {"content": "hello"}}], "usage": {}}
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=None: _FakeResponse(payload))
    assert OpenAICompatLLM("http://x/v1", "k", "m").call("browser", "s", "u", []) is None


def test_openai_client_returns_none_on_bad_json_args(monkeypatch):
    payload = {
        "choices": [{"message": {"tool_calls": [{"function": {"name": "click", "arguments": "{bad"}}]}}],
        "usage": {},
    }
    monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=None: _FakeResponse(payload))
    assert OpenAICompatLLM("http://x/v1", "k", "m").call("browser", "s", "u", []) is None


def test_openai_client_raises_llm_error_on_http_or_timeout(monkeypatch):
    def raise_url(*args, **kwargs):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr("urllib.request.urlopen", raise_url)
    with pytest.raises(LLMError):
        OpenAICompatLLM("http://x/v1", "k", "m").call("browser", "s", "u", [])


@pytest.mark.parametrize("code, tries", [(503, 2), (429, 2), (401, 1)])
def test_openai_client_retries_only_passing_http_errors(monkeypatch, code, tries):
    attempts = []
    ok = {"choices": [{"message": {"tool_calls": [{"function": {"name": "a", "arguments": "{}"}}]}}]}

    def flaky(req, timeout=None):
        attempts.append(1)
        if len(attempts) == 1:
            raise urllib.error.HTTPError(req.full_url, code, "err", {}, io.BytesIO())
        return _FakeResponse(ok)

    monkeypatch.setattr("urllib.request.urlopen", flaky)
    llm = OpenAICompatLLM("http://x/v1", "k", "m")
    if tries == 2:
        assert llm.call("r", "s", "u", []) == ToolCall("a", {})
    else:
        with pytest.raises(LLMError):
            llm.call("r", "s", "u", [])
    assert len(attempts) == tries


def test_from_env_names_missing_variable(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:9000/v1")
    monkeypatch.setenv("LLM_API_KEY", "secret")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    with pytest.raises(LLMError, match=r"LLM_MODEL.*\.env"):
        from_env(tmp_path / ".env")


def test_from_env_reads_dotenv_file(monkeypatch, tmp_path):
    for var in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)
    env = tmp_path / ".env"
    env.write_text('# model settings\nLLM_BASE_URL=http://host:1/v1\n\nLLM_MODEL="m-1"\nLLM_API_KEY = k\n')
    llm = from_env(env)
    assert (llm.base_url, llm.model, llm.api_key) == ("http://host:1/v1", "m-1", "k")


def test_from_env_shell_value_wins_over_dotenv(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("LLM_BASE_URL=http://file/v1\nLLM_MODEL=file-model\nLLM_API_KEY=file-key\n")
    monkeypatch.setenv("LLM_MODEL", "shell-model")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    llm = from_env(env)
    assert (llm.model, llm.base_url) == ("shell-model", "http://file/v1")


def test_fake_and_down_llm():
    llm = FakeLLM({"r": [ToolCall("a", {"x": 1}), lambda s, u: ToolCall("b", {"u": u})]})
    assert llm.call("r", "sys", "u1", []) == ToolCall("a", {"x": 1})
    assert llm.call("r", "sys", "u2", []) == ToolCall("b", {"u": "u2"})
    assert llm.calls == [("r", "u1"), ("r", "u2")]
    with pytest.raises(AssertionError, match="no scripted reply for r"):
        llm.call("r", "sys", "u3", [])

    with pytest.raises(LLMError):
        DownLLM().call("r", "sys", "u", [])
