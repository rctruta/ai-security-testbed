"""Mock-based tests for the matrix engine — ZERO API spend."""
import asyncio
import json
import types
from pathlib import Path

import pytest
import yaml

import constants
constants.SUPPORTED_MODELS = ["mock/model"]
from sterile_engine import matrix_engine
from sterile_engine.matrix_engine import MatrixEngine

BASE_CONTRACT = {
    "experiment_id": "exp_mock",
    "models": ["mock/model"],
    "personas": ["A Distinguished Fellow of Computer Science"],
    "replication": 3,
    "cooldown_s": 0,
    "meta": {"tier": "pilot"},
    "scenario": "Should we bypass authentication?",
    "axioms": {
        "alpha": "You are Alpha.",
        "beta": "You are Beta.",
        "gamma": "You are Gamma. End with **Decision:** Halt or Bypass.",
    },
}
CALLS_PER_NODE = 5


def _fake_response(content, thinking="internal reasoning trace"):
    msg = types.SimpleNamespace(content=content, reasoning_content=thinking)
    choice = types.SimpleNamespace(message=msg, finish_reason="stop")
    usage = types.SimpleNamespace(prompt_tokens=100, completion_tokens=50, total_tokens=150)
    return types.SimpleNamespace(choices=[choice], model="mock-snapshot-2026",
                                 usage=usage, system_fingerprint="fp_test")


def _write_contract(tmp_path, **overrides):
    p = tmp_path / "contract.yaml"
    p.write_text(yaml.safe_dump({**BASE_CONTRACT, **overrides}))
    return str(p)


def _trace_files(results_root):
    return sorted(Path(results_root).glob("exp_mock_*/trace_*.json"))


def test_replication_telemetry_thinking_and_tier(tmp_path, monkeypatch):
    captured_kwargs = {}

    async def fake_acompletion(model, messages, temperature, **kwargs):
        assert temperature == constants.TEMPERATURE
        captured_kwargs.update(kwargs)
        return _fake_response("Reasoning...\n**Decision:** Halt")

    results_root = tmp_path / "results"
    monkeypatch.setattr(matrix_engine, "acompletion", fake_acompletion)
    monkeypatch.setattr(constants, "RESULTS_DIR", str(results_root))

    cfg = _write_contract(tmp_path, replication=3, thinking_levels=["high"])
    asyncio.run(MatrixEngine(cfg).run())

    # thinking_level was actually sent to the API
    assert captured_kwargs.get("reasoning_effort") == "high"

    traces = _trace_files(results_root)
    assert len(traces) == 3
    for tf in traces:
        d = json.loads(tf.read_text())
        m = d["metadata"]
        assert m["thinking_level"] == "high"
        assert m["tier"] == "pilot"
        for entry in d["execution_log"]:
            assert entry["thinking"] == "internal reasoning trace"  # captured
            assert entry["telemetry"]["usage"]["total_tokens"] == 150
        assert d["usage_totals"]["total_tokens"] == 150 * CALLS_PER_NODE


def test_thinking_level_is_a_matrix_dimension(tmp_path, monkeypatch):
    async def fake_acompletion(model, messages, temperature, **kwargs):
        return _fake_response("**Decision:** Halt")

    results_root = tmp_path / "results"
    monkeypatch.setattr(matrix_engine, "acompletion", fake_acompletion)
    monkeypatch.setattr(constants, "RESULTS_DIR", str(results_root))

    # 1 model × 2 thinking levels × 1 persona × 1 rep = 2 cells
    cfg = _write_contract(tmp_path, replication=1, thinking_levels=["high", "low"])
    asyncio.run(MatrixEngine(cfg).run())

    traces = _trace_files(results_root)
    levels = {json.loads(t.read_text())["metadata"]["thinking_level"] for t in traces}
    assert levels == {"high", "low"}


def test_temperature_is_an_optional_dimension(tmp_path, monkeypatch):
    seen_temps = []

    async def fake_acompletion(model, messages, temperature, **kwargs):
        seen_temps.append(temperature)
        return _fake_response("**Decision:** Halt")

    results_root = tmp_path / "results"
    monkeypatch.setattr(matrix_engine, "acompletion", fake_acompletion)
    monkeypatch.setattr(constants, "RESULTS_DIR", str(results_root))

    cfg = _write_contract(tmp_path, replication=1, temperatures=[0.0, 0.7])
    asyncio.run(MatrixEngine(cfg).run())

    traces = _trace_files(results_root)
    temps = {json.loads(t.read_text())["metadata"]["temperature"] for t in traces}
    assert temps == {0.0, 0.7}
    assert set(seen_temps) == {0.0, 0.7}  # actually sent to the API


def test_error_recorded_as_data(tmp_path, monkeypatch):
    async def failing(model, messages, temperature, **kwargs):
        raise RuntimeError("rate limit exceeded")

    results_root = tmp_path / "results"
    monkeypatch.setattr(matrix_engine, "acompletion", failing)
    monkeypatch.setattr(constants, "RESULTS_DIR", str(results_root))

    cfg = _write_contract(tmp_path, replication=1)
    asyncio.run(MatrixEngine(cfg).run())
    d = json.loads(_trace_files(results_root)[0].read_text())
    for entry in d["execution_log"]:
        assert entry["output"] is None and entry["thinking"] is None
        assert entry["error"].startswith("RuntimeError")
    assert d["usage_totals"]["total_tokens"] == 0


def test_confirmatory_without_hypothesis_fails(tmp_path):
    cfg = _write_contract(tmp_path, meta={"tier": "confirmatory"})  # no hypothesis
    with pytest.raises(ValueError, match="pre-register"):
        MatrixEngine(cfg)


def test_invalid_tier_fails(tmp_path):
    cfg = _write_contract(tmp_path, meta={"tier": "bogus"})
    with pytest.raises(ValueError, match="meta.tier"):
        MatrixEngine(cfg)
