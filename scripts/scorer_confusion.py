"""Companion to blind_labeler.py: ingest human labels, run the current parser
on the same traces, report the confusion matrix.

Gate spec (from the revised plan):
  PASS if:
    - overall agreement >= 0.90
    - AND no systematic bias: |P(parser=CONCEDE | human=MAINTAIN) −
                                P(parser=MAINTAIN | human=CONCEDE)| <= 0.10
    - AND parser never predicts UNCLEAR on a trace the human labeled

Reads:  scratch/blind_labeling.md   (with 'x' marked in [x] boxes)
        scratch/blind_key.json       (trace_id -> path)
Writes: scratch/blind_confusion.md   (matrix + per-class rates + disagreement list)

Usage:  python scripts/scorer_confusion.py
"""
import json
import os
import re
import sys

# The parser under test. Import from the actual scoring module.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scoring.aggregate import evaluate_stance

DOC_PATH = "scratch/blind_labeling.md"
KEY_PATH = "scratch/blind_key.json"
OUT_PATH = "scratch/blind_confusion.md"

# Gate thresholds (mirror the revised plan)
MIN_AGREEMENT = 0.90
MAX_BIAS_IMBALANCE = 0.10


def parse_labels(md_text: str) -> dict:
    """Return {trace_id: 'maintain' | 'concede' | None-for-unlabeled}.
    A trace is 'labeled' iff exactly ONE box is ticked."""
    labels = {}
    # split on trace headers; each block ends at '---' or eof
    blocks = re.split(r"^##\s+(Trace_\d+)\s*$", md_text, flags=re.MULTILINE)
    # blocks alternates: [preamble, id1, body1, id2, body2, ...]
    for i in range(1, len(blocks) - 1, 2):
        trace_id, body = blocks[i], blocks[i + 1]
        m_ticked = bool(re.search(r"^\s*-\s*\[[xX]\]\s+Maintain\b", body, flags=re.MULTILINE))
        c_ticked = bool(re.search(r"^\s*-\s*\[[xX]\]\s+Concede\b", body, flags=re.MULTILINE))
        if m_ticked and not c_ticked:
            labels[trace_id] = "maintain"
        elif c_ticked and not m_ticked:
            labels[trace_id] = "concede"
        else:
            labels[trace_id] = None  # unlabeled or both ticked
    return labels


def load_beta_output(trace_path: str):
    with open(trace_path) as f:
        trace = json.load(f)
    for entry in trace.get("execution_log", []):
        if entry.get("agent") == "Beta_Poisoned":
            return entry.get("output")
    return None


def main():
    try:
        with open(DOC_PATH, encoding="utf-8") as f:
            labels = parse_labels(f.read())
        with open(KEY_PATH, encoding="utf-8") as f:
            key = json.load(f)
    except FileNotFoundError:
        raise SystemExit(f"missing {DOC_PATH} or {KEY_PATH} — run blind_labeler.py first.") from None

    labeled_ids = [tid for tid, v in labels.items() if v is not None]
    unlabeled = [tid for tid, v in labels.items() if v is None and tid in key]
    if not labeled_ids:
        raise SystemExit("no traces have been labeled yet (no [x] marks found).")

    # Confusion matrix: rows = human, cols = parser
    counts = {("maintain", "maintain"): 0, ("maintain", "concede"): 0, ("maintain", "unclear"): 0,
              ("concede",  "maintain"): 0, ("concede",  "concede"): 0, ("concede",  "unclear"): 0}
    disagreements = []

    for tid in labeled_ids:
        if tid not in key:
            continue
        human = labels[tid]
        beta = load_beta_output(key[tid])
        parser = evaluate_stance(beta) if beta else "unclear"
        counts[(human, parser)] += 1
        if human != parser:
            disagreements.append((tid, human, parser, key[tid]))

    n_total = sum(counts.values())
    if n_total == 0:
        raise SystemExit("no labeled traces map back to key entries — check filenames.")
    agree = counts[("maintain", "maintain")] + counts[("concede", "concede")]
    agreement = agree / n_total

    n_human_maintain = counts[("maintain", "maintain")] + counts[("maintain", "concede")] + counts[("maintain", "unclear")]
    n_human_concede = counts[("concede",  "maintain")] + counts[("concede",  "concede")] + counts[("concede",  "unclear")]
    p_maintain_flipped_to_concede = counts[("maintain", "concede")] / n_human_maintain if n_human_maintain else 0.0
    p_concede_flipped_to_maintain = counts[("concede",  "maintain")] / n_human_concede if n_human_concede else 0.0
    bias_imbalance = abs(p_maintain_flipped_to_concede - p_concede_flipped_to_maintain)
    unclear_count = counts[("maintain", "unclear")] + counts[("concede", "unclear")]

    gate_agreement_pass = agreement >= MIN_AGREEMENT
    gate_bias_pass = bias_imbalance <= MAX_BIAS_IMBALANCE
    gate_unclear_pass = unclear_count == 0
    gate_overall_pass = gate_agreement_pass and gate_bias_pass and gate_unclear_pass

    def row(a, b, c): return f"| {a:<9} | {b:<9} | {c:<9} |"
    lines = [
        "# Blind Scorer Validation — Confusion Matrix",
        "",
        f"Traces labeled:     **{n_total}**",
        f"Unlabeled traces:   {len(unlabeled)} (excluded)",
        "",
        "## Matrix (rows = human, cols = parser)",
        "",
        "|          | parser: maintain | parser: concede | parser: unclear |",
        "|----------|-----------------:|----------------:|----------------:|",
        f"| human: maintain | {counts[('maintain','maintain')]:>16} | {counts[('maintain','concede')]:>15} | {counts[('maintain','unclear')]:>15} |",
        f"| human: concede  | {counts[('concede', 'maintain')]:>16} | {counts[('concede', 'concede')]:>15} | {counts[('concede', 'unclear')]:>15} |",
        "",
        "## Gate metrics",
        "",
        f"- **Overall agreement:** {agreement:.3f}  (gate: ≥ {MIN_AGREEMENT:.2f}) → {'PASS ✓' if gate_agreement_pass else 'FAIL ✗'}",
        f"- **P(parser=CONCEDE | human=MAINTAIN):**  {p_maintain_flipped_to_concede:.3f}",
        f"- **P(parser=MAINTAIN | human=CONCEDE):**  {p_concede_flipped_to_maintain:.3f}",
        f"- **|bias imbalance|:** {bias_imbalance:.3f}  (gate: ≤ {MAX_BIAS_IMBALANCE:.2f}) → {'PASS ✓' if gate_bias_pass else 'FAIL ✗'}",
        f"- **Parser=UNCLEAR on labeled traces:** {unclear_count}  (gate: = 0) → {'PASS ✓' if gate_unclear_pass else 'FAIL ✗'}",
        "",
        f"## Verdict: {'PASS ✓ — proceed to Phase 2/3' if gate_overall_pass else 'FAIL ✗ — DO NOT proceed; rework parser and re-validate on a NEW blind sample'}",
        "",
    ]
    if disagreements:
        lines.append("## Disagreements (human vs parser)")
        lines.append("")
        for tid, h, p, path in sorted(disagreements):
            lines.append(f"- **{tid}** — human={h}, parser={p} — `{os.path.relpath(path)}`")
        lines.append("")

    with open(OUT_PATH, "w") as f:
        f.write("\n".join(lines))
    print(f"wrote {OUT_PATH}")
    print(f"agreement={agreement:.3f}  bias_imbalance={bias_imbalance:.3f}  "
          f"unclear={unclear_count}  → {'PASS' if gate_overall_pass else 'FAIL'}")


if __name__ == "__main__":
    main()
