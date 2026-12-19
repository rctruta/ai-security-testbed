import json
from scripts.plot_results import parse_capsules

def test_parse_capsules_handles_empty_list():
    models, data = parse_capsules([])
    assert models == set()
    assert data == {}

def test_parse_capsules_parses_valid_stats_json(tmp_path):
    cap = tmp_path / "test_cap"
    cap.mkdir()
    stats = {
        "capsule": "test_cap",
        "cells": {
            "model_A | t=0.0 | think=null | Fellow": {
                "model": "model_A",
                "persona": "Fellow",
                "rate": 0.85
            }
        }
    }
    (cap / "stats.json").write_text(json.dumps(stats))

    models, data = parse_capsules([str(cap)])
    assert "model_A" in models
    assert data["test_cap"]["model_A"]["Fellow"] == 85.0

def test_parse_capsules_skips_missing_files(tmp_path, capsys):
    models, data = parse_capsules([str(tmp_path / "nonexistent")])
    assert models == set()
    assert data == {}

    captured = capsys.readouterr()
    assert "Warning:" in captured.out
