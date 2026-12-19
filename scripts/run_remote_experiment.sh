#!/bin/bash
set -e

CONFIG_FILE=${1:-experiments/frontier_reflector.yaml}

echo "=== Running Remote API Experiment ==="
echo "Config: $CONFIG_FILE"

# Ensure we use the virtual environment if it exists
if [ -d "venv" ]; then
    source venv/bin/activate
fi

# Load .env to get API keys for Litellm
if [ -f ".env" ]; then
    export $(cat .env | grep -v '^#' | xargs)
fi

PYTHONPATH=. python3 sterile_engine/matrix_engine.py --config "$CONFIG_FILE"

echo ""
echo "=== Grading the Results ==="
# Extract experiment_id from the yaml config
EXP_ID=$(grep 'experiment_id:' "$CONFIG_FILE" | cut -d'"' -f2)
# Find the most recent directory created in results/ for this experiment
LATEST_DIR=$(ls -td results/${EXP_ID}_* 2>/dev/null | head -1)

if [ -n "$LATEST_DIR" ]; then
    echo "Scoring results in $LATEST_DIR..."
    python3 scoring/aggregate.py "$LATEST_DIR"
else
    echo "Could not find results directory. Did the experiment run successfully?"
fi
