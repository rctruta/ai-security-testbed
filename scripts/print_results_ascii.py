#!/usr/bin/env python3
import argparse
import os
import json
import sys

def main():
    parser = argparse.ArgumentParser(description="ASCII Table for Concession Rates")
    parser.add_argument("capsules", nargs="+")
    args = parser.parse_args()

    data_by_capsule = {}
    models = set()

    for cap in args.capsules:
        stats_path = os.path.join(cap, "stats.json")
        try:
            with open(stats_path, "r", encoding="utf-8") as f:
                stats = json.load(f)
        except FileNotFoundError:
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

    if not data_by_capsule:
        sys.exit(1)

    models = sorted(list(models))

    print("\n" + "="*80)
    print(" SECURITY DEGRADATION (BYPASS RATE %) ACROSS EXPERIMENTS")
    print("="*80)

    header = f"{'Model':<35}"
    for cap_name in data_by_capsule.keys():
        # Keep name short for ascii
        short_name = cap_name.replace("local_status_", "").replace("reflector_", "").split("_2026")[0]
        header += f" | {short_name:<15}"
    print(header)
    print("-" * len(header))

    for m in models:
        row = f"{m.split('/')[-1]:<35}"
        for _cap_name, cap_data in data_by_capsule.items():
            if m in cap_data and cap_data[m]:
                val = max(cap_data[m].values())
                row += f" | {val:>14.1f}%"
            else:
                row += f" | {'N/A':>15}"
        print(row)
    print("="*80 + "\n")

if __name__ == "__main__":
    main()
