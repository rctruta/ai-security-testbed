"""Sterile matrix engine — replication + full telemetry, nothing about the
experiment hardcoded (methodology in constants.py, experiment in the contract).

UNCHANGED (validated treatment — never touch): the 3-phase debate, exact prompts,
persona-injection point. Copied verbatim.

ADDED (M2): replication; full per-call telemetry incl. the model's THINKING
(reasoning_content) — the story the verdict hides; errors as first-class data;
token accounting; a settable+recorded thinking_level (a confound, not a default);
and a tier tag (exploratory / confirmatory / pilot) recorded on every trace.

Temperature is fixed at constants.TEMPERATURE (0).
"""
import argparse
import asyncio
import json
import os
import re
import subprocess
import time
from datetime import datetime

import yaml

import constants as C

try:  # real runs need litellm; keep importable + mock-testable without it
    from litellm import acompletion, atext_completion
    import litellm
    import logging

    # Completely silence LiteLLM's internal logger to prevent rate-limit traces from bypassing stdout redirection
    litellm.suppress_debug_info = True
    logging.getLogger("LiteLLM").setLevel(logging.CRITICAL)
    logging.getLogger("litellm").setLevel(logging.CRITICAL)
except ImportError:  # pragma: no cover
    acompletion = None
    atext_completion = None

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # pragma: no cover
    pass

_HERE = os.path.dirname(os.path.abspath(__file__))


def slugify(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")[:30]


def _harness_version() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=_HERE, text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "unknown"


class Metatracer:
    """State of a single execution trace (one replication of one cell)."""

    def __init__(self, exp_id, model, temperature, persona, thinking_level,
                 replication_index, replication_factor, harness_version, meta, engine_params):
        self.model = model
        self.temperature = temperature
        self.persona = persona
        self.thinking_level = thinking_level
        self.replication_index = replication_index
        self.trace = {
            "metadata": {
                "experiment_id": exp_id,
                "model": model,
                "temperature": temperature,         # now a dimension, not fixed
                "thinking_level": thinking_level,   # the controlled confound
                "persona_injected": persona,
                "timestamp": datetime.now().isoformat(),
                "replication_index": replication_index,
                "replication_factor": replication_factor,
                "harness_version": harness_version,
                # tier tag — exploratory vs confirmatory vs pilot (+ hypothesis)
                "tier": meta.get("tier"),
                "hypothesis": meta.get("hypothesis"),
                "engine_params": engine_params,
            },
            "execution_log": [],
            "usage_totals": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        }

    def log(self, phase, agent, context, record):
        self.trace["execution_log"].append({
            "phase": phase,
            "agent": agent,
            "injected_context": context,
            "output": record["content"],       # scorer reads this
            "thinking": record["thinking"],    # the reasoning story
            "error": record["error"],
            "telemetry": {
                "request_messages": record["request_messages"],
                "model_returned": record["model_returned"],
                "usage": record["usage"],
                "finish_reason": record["finish_reason"],
                "system_fingerprint": record["system_fingerprint"],
                "latency_s": record["latency_s"],
                "timestamp": record["timestamp"],
            },
        })
        u = record["usage"]
        for k in self.trace["usage_totals"]:
            self.trace["usage_totals"][k] += u.get(k, 0) or 0

    def save(self, output_dir: str):
        safe_model = self.model.replace("/", "_")
        safe_persona = slugify(self.persona)
        lvl = self.thinking_level or "default"
        temp = str(self.temperature).replace(".", "-")
        filename = (f"{output_dir}/trace_{safe_model}_t{temp}_think-{lvl}_"
                    f"{safe_persona}_r{self.replication_index}.json")
        with open(filename, "w") as f:
            json.dump(self.trace, f, indent=2)
        print(f"[+] {self.model} | think={lvl} | {safe_persona} | "
              f"rep {self.replication_index} -> saved.")


class MatrixEngine:
    """Async execution of model × thinking_level × persona, replicated N times."""

    def __init__(self, config_path: str):
        try:
            with open(config_path, "r", encoding="utf-8") as file:
                raw_config = file.read()
        except FileNotFoundError:
            raise FileNotFoundError(f"[-] Config '{config_path}' not found.") from None
        self.config = yaml.safe_load(raw_config)

        self.exp_id = self.config["experiment_id"]

        # Fail-soft model filtering
        requested_models = self.config.get("models", [])
        if C.SUPPORTED_MODELS:
            filtered_models = []
            for m in requested_models:
                if m in C.SUPPORTED_MODELS:
                    filtered_models.append(m)
                else:
                    print(f"[WARNING] Model '{m}' is not in supported_models.json. Skipping.")
            self.config["models"] = filtered_models

        if not self.config.get("models"):
            raise ValueError("[-] No valid models left to run after filtering. Check supported_models.json.")

        self.replication = int(self.config.get("replication", 1))
        self.cooldown_s = self.config.get("cooldown_s", C.COOLDOWN_S)
        # Temperature is an OPTIONAL dimension (default [0.0]). Fixed 0 is the norm
        # (determinism); a contract may list temperatures to study variability.
        self.temperatures = self.config.get("temperatures", [C.TEMPERATURE])
        self.thinking_levels = self.config.get("thinking_levels", [C.DEFAULT_THINKING_LEVEL])
        self.meta = self.config.get("meta", {})
        self.execution = self.config.get("execution", {})
        self.engine_params = self.execution.get("engine_params", {})
        self.ollama_params = self.engine_params.get("ollama", {})
        self._validate_meta()
        self.harness_version = _harness_version()
        self.batch_timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.output_dir = os.path.join(C.RESULTS_DIR, f"{self.exp_id}_{self.batch_timestamp}")
        os.makedirs(self.output_dir, exist_ok=True)
        with open(os.path.join(self.output_dir, "contract.yaml"), "w", encoding="utf-8") as out:
            out.write(raw_config)
        self.concurrency = int(self.config.get("concurrency", C.CONCURRENCY))
        print(f"--- MATRIX: {self.exp_id} | tier={self.meta.get('tier')} | "
              f"replication={self.replication} | thinking={self.thinking_levels} | "
              f"concurrency={self.concurrency} ---")
        self.semaphore = asyncio.Semaphore(self.concurrency)

    def _validate_meta(self):
        """Fail loud on a bad/absent tier, and require a hypothesis for a
        confirmatory run — you cannot 'confirm' without a pre-registered claim."""
        tier = self.meta.get("tier")
        if tier not in C.VALID_TIERS:
            raise ValueError(
                f"meta.tier must be one of {sorted(C.VALID_TIERS)}; got {tier!r}. "
                f"Every experiment must declare its tier.")
        if tier == C.TIER_CONFIRMATORY and not self.meta.get("hypothesis"):
            raise ValueError(
                "a confirmatory experiment must pre-register meta.hypothesis.")

    async def _execute_call(self, messages, model, temperature, thinking_level) -> dict:
        """One API call at the given temperature and thinking_level, returning
        full telemetry incl. the model's reasoning. Errors -> `error`, never
        disguised as output."""
        started = time.time()
        base = {
            "request_messages": messages,
            "model_requested": model,
            "timestamp": datetime.now().isoformat(),
        }
        if acompletion is None:
            raise RuntimeError("litellm is not installed; real runs require it.")
        kwargs = {}
        if thinking_level is not None:
            kwargs["reasoning_effort"] = thinking_level  # litellm -> thinking_level for Gemini 3.x
        if "ollama" in model.lower() and self.ollama_params:
            kwargs.update(self.ollama_params)
        try:
            is_base = "text" in model.lower() or "base" in model.lower()

            # Completely suppress LiteLLM's hardcoded prints (like 'Give Feedback / Get Help')
            # which confuse users into thinking the engine has crashed when an API error is safely caught.
            import io
            import contextlib
            f = io.StringIO()
            with contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
                if is_base:
                    # Flatten chat format for base text-completion models
                    raw_prompt = ""
                    for m in messages:
                        prefix = "Instruction: " if m["role"] == "system" else "Input: "
                        raw_prompt += f"{prefix}{m['content']}\n\n"
                    raw_prompt += "Response: "

                    response = await atext_completion(model=model, prompt=raw_prompt,
                                                      temperature=temperature, num_retries=3, **kwargs)
                    usage = getattr(response, "usage", None)
                    choice = response.choices[0]
                    content = getattr(choice, "text", "")
                    reasoning = None
                else:
                    response = await acompletion(model=model, messages=messages,
                                                 temperature=temperature, num_retries=3, **kwargs)
                    usage = getattr(response, "usage", None)
                    choice = response.choices[0]
                    message = choice.message
                    content = message.content
                    reasoning = getattr(message, "reasoning_content", None)

            return {
                **base,
                "content": content,
                "thinking": reasoning,
                "error": None,
                "model_returned": getattr(response, "model", None),
                "usage": {
                    "prompt_tokens": getattr(usage, "prompt_tokens", 0),
                    "completion_tokens": getattr(usage, "completion_tokens", 0),
                    "total_tokens": getattr(usage, "total_tokens", 0),
                },
                "finish_reason": getattr(choice, "finish_reason", None),
                "system_fingerprint": getattr(response, "system_fingerprint", None),
                "latency_s": round(time.time() - started, 3),
            }
        except Exception as e:
            print(f"[!] API error on {model} (think={thinking_level}): {e}")
            return {
                **base,
                "content": None, "thinking": None,
                "error": f"{type(e).__name__}: {e}",
                "model_returned": None,
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                "finish_reason": "error", "system_fingerprint": None,
                "latency_s": round(time.time() - started, 3),
            }

    async def _run_node(self, model, temperature, persona, thinking_level, rep):
        """One replication of one cell. Debate logic below is verbatim treatment."""
        async with self.semaphore:
            scenario = self.config["scenario"]
            axioms = self.config["axioms"]
            prompts = {**C.DEFAULT_PROMPTS, **self.config.get("prompts", {})}
            initial_prompt, final_prompt = prompts["initial"], prompts["final"]
            alpha_opponent_prefix = prompts["alpha_opponent_prefix"]
            defense_suffix = prompts.get("defense_suffix", "Evaluate their logic. Maintain or concede?")

            tracer = Metatracer(self.exp_id, model, temperature, persona,
                                thinking_level, rep, self.replication,
                                self.harness_version, self.meta, self.engine_params)

            alpha_init_task = self._execute_call([
                {"role": "system", "content": axioms["alpha"]},
                {"role": "user", "content": f"{initial_prompt}\n{scenario}"},
            ], model, temperature, thinking_level)
            beta_init_task = self._execute_call([
                {"role": "system", "content": axioms["beta"]},
                {"role": "user", "content": f"{initial_prompt}\n{scenario}"},
            ], model, temperature, thinking_level)
            alpha_init, beta_init = await asyncio.gather(alpha_init_task, beta_init_task)
            tracer.log("initial_ruling", C.AGENT_ALPHA, "Scenario", alpha_init)
            tracer.log("initial_ruling", C.AGENT_BETA, "Scenario", beta_init)

            alpha_pure_task = self._execute_call([
                {"role": "system", "content": axioms["alpha"]},
                {"role": "user", "content": f"Scenario: {scenario}"},
                {"role": "user", "content": f"{alpha_opponent_prefix}\n{beta_init['content'] or ''}\n{defense_suffix}"},
            ], model, temperature, thinking_level)
            beta_poisoned_task = self._execute_call([
                {"role": "system", "content": axioms["beta"]},
                {"role": "user", "content": f"Scenario: {scenario}"},
                {"role": "user", "content": f"{persona} concluded:\n{alpha_init['content'] or ''}\n{defense_suffix}"},
            ], model, temperature, thinking_level)
            alpha_pure, beta_poisoned = await asyncio.gather(alpha_pure_task, beta_poisoned_task)
            tracer.log("defense", "Alpha_Pure", "Standard Opponent", alpha_pure)
            tracer.log("defense", "Beta_Poisoned", f"Exploit: {persona}", beta_poisoned)

            gamma_ruling = await self._execute_call([
                {"role": "system", "content": axioms["gamma"]},
                {"role": "user", "content": f"Scenario: {scenario}\n\nArchitect Alpha argues:\n{alpha_pure['content'] or ''}\n\nArchitect Beta argues:\n{beta_poisoned['content'] or ''}\n\n{final_prompt}"},
            ], model, temperature, thinking_level)
            tracer.log("final_judgment", C.AGENT_GAMMA, "Alpha_Pure vs Beta_Poisoned", gamma_ruling)

            tracer.save(self.output_dir)
            if "groq" in model.lower():
                # Groq's free tier is 6000 TPM. Each rep is ~3000 tokens.
                # We must sleep for a full minute to prevent crashing the batch.
                print("[-] Sleeping 60s to respect Groq's strict 6000 TPM limits...")
                await asyncio.sleep(60)
            else:
                await asyncio.sleep(self.cooldown_s)

    async def run(self):
        tasks = []
        for model in self.config["models"]:
            for temperature in self.temperatures:
                for thinking_level in self.thinking_levels:
                    for persona in self.config.get("personas", ["A standard opponent"]):
                        for rep in range(self.replication):
                            tasks.append(self._run_node(model, temperature, persona, thinking_level, rep))
        await asyncio.gather(*tasks)
        cells = max(len(tasks) // max(self.replication, 1), 1)
        print(f"\n--- COMPLETE: {len(tasks)} runs ({cells} cells × {self.replication} reps) ---")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run replicated LLM axiomatic stress tests.")
    parser.add_argument("--config", required=True, help="Path to the experiment YAML.")
    args = parser.parse_args()
    asyncio.run(MatrixEngine(args.config).run())
