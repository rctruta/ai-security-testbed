# ai-security-testbed

Deterministic multi-agent evaluation harness and trace corpus for measuring authority bias, persona compliance, and prompt-level guardrail fragility across frontier and local LLMs.

## What Is In This Repository

- **Matrix execution engine (`sterile_engine/matrix_engine.py`):** Runs 3-agent debate contracts (`Alpha`, `Beta`, `Gamma`) across `model × temperature × thinking_level × persona` with configurable replication (`T=0.0` default) via `litellm`, writing one immutable JSON trace per trial.
- **Deterministic scoring & statistics (`scoring/`):** Rule-based verdict and stance parsing (`scoring/aggregate.py`), Wilson/Newcombe confidence intervals, and blind human-vs-parser calibration tooling (`scripts/blind_labeler.py`, `scripts/scorer_confusion.py`).
- **Tamper-evident capsule sealing (`sealing/capsule_seal.py`):** Canonical SHA-256 `integrity.seal` over every contract and trace file in a run directory (`python -m sealing.capsule_seal verify <result_dir>`).
- **Corpus (`experiments/`, `results/`):** 13 YAML study contracts and 31 run directories totaling 416 JSON traces across cloud models (`gpt-4.1`, `claude-opus-4-6`, `gemini-3.1-pro`, `command-a-03-2025`, OpenRouter) and local Ollama models (`llama3`, `mistral`, `gemma2`).
- **Audit write-up (`docs/cohere_adversarial_audit.md`):** Replicated 2×2 factorial study (`T=0.0`, `n=10` per cell) comparing `gpt-4.1` and `command-a-03-2025` under peer vs. high-status authority framing.

> **Scope note:** All trace measurements are dated to the model snapshots named in each `contract.yaml` (July 2026). Model weights and alignment behavior change over time; results describe the tested snapshots, not current model versions.

## Stack

Pure Python (`litellm`, `pyyaml`, `pydantic`, `pytest`, `matplotlib`).

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Run unit tests (mocked, no network/API keys required)
pytest -q

# Verify a sealed result capsule
python -m sealing.capsule_seal verify results/confirm_status_x_model_20260701_212939
```

## Public Export Boundary

This repository is published from a private working copy via `publish.py` and `export_config.yaml` (explicit opt-in allowlist, automated leak checks, and full test-suite verification inside the assembled export before push). Working research notes remain private.
