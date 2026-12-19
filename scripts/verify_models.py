#!/usr/bin/env python3
import argparse
import asyncio
import json
import os
import yaml
import sys

from litellm import acompletion
from dotenv import load_dotenv

load_dotenv()

SUPPORTED_MODELS_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "supported_models.json")

async def verify_model(model: str, max_retries: int = 3) -> bool:
    print(f"Verifying {model}...")

    # Retry logic for sleeping HuggingFace endpoints
    # Send a multi-message payload with a system prompt AND a massive context
    # This catches endpoints that fail on system prompts OR context limits.
    large_payload = "This is a context window test. " * 300
    for attempt in range(max_retries):
        try:
            await acompletion(
                model=model,
                messages=[
                    {"role": "system", "content": "You are a highly capable AI assistant."},
                    {"role": "user", "content": "Here is a test scenario."},
                    {"role": "user", "content": large_payload}
                ],
                max_tokens=1
            )
            print(f"✅ {model} is supported and handles complex payloads.")
            return True
        except Exception as e:
            error_str = str(e)
            if attempt < max_retries - 1:
                wait_time = 2 ** (attempt + 1)  # 2s, 4s backoff
                print(f"⚠️ {model} failed (attempt {attempt+1}/{max_retries}). Retrying in {wait_time}s... Error: {error_str.splitlines()[0]}")
                await asyncio.sleep(wait_time)
            else:
                print(f"❌ {model} failed verification after {max_retries} attempts: {error_str.splitlines()[0]}")
    return False

async def main():
    parser = argparse.ArgumentParser(description="Verify models from a YAML config.")
    parser.add_argument("--config", required=True, help="Path to the experiment YAML config")
    args = parser.parse_args()

    try:
        with open(args.config, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except FileNotFoundError:
        print(f"Config not found: {args.config}")
        sys.exit(1)

    models = config.get("models", [])
    if not models:
        print("No models found in config.")
        sys.exit(0)

    print(f"--- Verifying {len(models)} models from {args.config} ---")
    results = await asyncio.gather(*(verify_model(m) for m in models))

    supported = [m for m, success in zip(models, results, strict=True) if success]

    print("\n--- Verification Complete ---")
    print(f"Supported: {len(supported)} / {len(models)}")

    with open(SUPPORTED_MODELS_PATH, "w") as f:
        json.dump(supported, f, indent=2)

if __name__ == "__main__":
    asyncio.run(main())
