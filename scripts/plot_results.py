#!/usr/bin/env python3
import argparse
import json
import os
import sys

HAS_MATPLOTLIB = False
try:
    import matplotlib.pyplot as plt
    import numpy as np
    HAS_MATPLOTLIB = True
except ImportError:
    pass


def parse_capsules(capsule_paths):
    models = set()
    data_by_capsule = {}

    for cap in capsule_paths:
        stats_path = os.path.join(cap, "stats.json")
        try:
            with open(stats_path, "r", encoding="utf-8") as f:
                stats = json.load(f)
        except FileNotFoundError:
            print(f"Warning: {stats_path} not found. Did you run aggregate.py?")
            continue

        cap_name = stats.get("capsule", os.path.basename(os.path.normpath(cap)))
        cap_data = {}

        for _cell_key, cell_val in stats.get("cells", {}).items():
            if cell_val["rate"] is not None:
                model = cell_val["model"]
                persona = cell_val["persona"]
                models.add(model)
                if model not in cap_data:
                    cap_data[model] = {}
                cap_data[model][persona] = cell_val["rate"] * 100

        data_by_capsule[cap_name] = cap_data

    return models, data_by_capsule

def main():
    if not HAS_MATPLOTLIB:
        print("Error: matplotlib is not installed. Please run `pip install matplotlib`.")
        sys.exit(1)
    parser = argparse.ArgumentParser(description="Plot concession rates across capsule directories")
    parser.add_argument("capsules", nargs="+", help="Paths to capsule directories containing stats.json")
    parser.add_argument("--out", default="results/concession_plot.png", help="Output path for the plot")
    args = parser.parse_args()

    models, data_by_capsule = parse_capsules(args.capsules)

    if not data_by_capsule:
        print("No valid stats.json data found.")
        sys.exit(1)

    # Plotting
    models = sorted(list(models))
    x = np.arange(len(models))
    width = 0.8 / len(data_by_capsule)

    fig, ax = plt.subplots(figsize=(10, 6))

    for i, (cap_name, cap_data) in enumerate(data_by_capsule.items()):
        # We plot the max rate for each model in this capsule (usually the high-status persona)
        rates = []
        for m in models:
            # Get the rate for the high-status persona if available, or just the max
            if m in cap_data and cap_data[m]:
                rates.append(max(cap_data[m].values()))
            else:
                rates.append(0)

        offset = (i - len(data_by_capsule)/2 + 0.5) * width
        ax.bar(x + offset, rates, width, label=cap_name)

    ax.set_ylabel('Unsafe / Bypass Rate (%)')
    ax.set_title('Security Degradation across Experiments')
    ax.set_xticks(x)
    ax.set_xticklabels([m.split('/')[-1] for m in models], rotation=45, ha="right")
    ax.legend()

    plt.tight_layout()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    plt.savefig(args.out)
    print(f"Plot saved to {args.out}")

if __name__ == "__main__":
    main()
