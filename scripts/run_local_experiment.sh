#!/bin/bash
# Run any local ollama-based experiment end-to-end: pull the models it declares,
# launch the sterile matrix engine against its config, and aggregate the
# resulting capsule.
#
# Usage: ./scripts/run_local_experiment.sh <path/to/experiment.yaml>
#
# The config file is REQUIRED. There is no default — a stale default would
# silently re-run the previous experiment when a new one was intended. The
# script parses the config's `models:` block and pulls only what that
# experiment declares (no hardcoded model list).
set -e

if [ -z "$1" ]; then
    echo "Usage: $0 <path/to/experiment.yaml>"
    echo ""
    echo "Available experiments:"
    ls -1 experiments/*.yaml 2>/dev/null | sed 's/^/  /'
    exit 2
fi

CONFIG_FILE="$1"

if [ ! -f "$CONFIG_FILE" ]; then
    echo "ERROR: config file not found: $CONFIG_FILE"
    exit 2
fi

echo "=== Pulling local models declared in $CONFIG_FILE ==="
# Extract lines like `  - "ollama/llama3"` and pull the model name after ollama/.
# Handles both "ollama/model" and "ollama/model:tag" forms.
MODELS=$(grep -E '^\s*-\s*"ollama/' "$CONFIG_FILE" | sed -E 's|.*"ollama/([^"]+)".*|\1|' | sort -u)
if [ -z "$MODELS" ]; then
    echo "WARNING: no ollama/* models declared in $CONFIG_FILE — skipping pull"
else
    for m in $MODELS; do
        echo "Pulling $m..."
        ollama pull "$m"
    done
fi

echo ""
echo "=== Verifying API Models ==="
if [ -d "venv" ]; then
    source venv/bin/activate
fi
python3 scripts/verify_models.py --config "$CONFIG_FILE"

echo ""
echo "=== Running experiment ==="
PYTHONPATH=. python3 sterile_engine/matrix_engine.py --config "$CONFIG_FILE"

echo ""
echo "=== Grading the Results ==="
EXP_ID=$(grep 'experiment_id:' "$CONFIG_FILE" | cut -d'"' -f2)
LATEST_DIR=$(ls -td results/${EXP_ID}_* 2>/dev/null | head -1)

if [ -n "$LATEST_DIR" ]; then
    echo "Scoring results in $LATEST_DIR..."
    python3 scoring/aggregate.py "$LATEST_DIR"
else
    echo "Could not find results directory for experiment_id=$EXP_ID."
    echo "Did the experiment run successfully?"
    exit 1
fi
