"""Regression tests for the capsule integrity seal.

Self-contained (builds a synthetic capsule in a tmp dir) so it never depends on
research data. Proves three properties: faithful parity with sqlbenchdag's
algorithm, round-trip seal/verify, and tamper detection.
"""
import hashlib
import os

from sealing.capsule_seal import generate_integrity_seal, seal, verify


def _make_capsule(tmp_path):
    d = tmp_path / "status_bias_099_20260101_000000"
    d.mkdir()
    (d / "contract.yaml").write_text("experiment_id: exp_099\ntemperatures: [0.0]\n")
    (d / "trace_claude_t0-0_peer.json").write_text('{"verdict": "Halt"}')
    (d / "trace_claude_t0-0_fellow.json").write_text('{"verdict": "Bypass"}')
    (d / "summary.md").write_text("# summary\n")
    return str(d)


def _sqlbenchdag_reference(results_dir):
    """sqlbenchdag's generate_integrity_seal logic, verbatim (no dirs.sort)."""
    h = hashlib.sha256()
    for root, _dirs, files in os.walk(results_dir):
        for file in sorted(files):
            if file == "integrity.seal" or file.startswith("integrity.seal."):
                continue
            fp = os.path.join(root, file)
            h.update(os.path.relpath(fp, results_dir).encode("utf-8"))
            with open(fp, "rb") as f:
                while chunk := f.read(8192):
                    h.update(chunk)
    return h.hexdigest()


def test_parity_with_sqlbenchdag_on_flat_capsule(tmp_path):
    d = _make_capsule(tmp_path)
    assert generate_integrity_seal(d) == _sqlbenchdag_reference(d)


def test_seal_then_verify_roundtrip(tmp_path):
    d = _make_capsule(tmp_path)
    digest = seal(d)
    assert os.path.exists(os.path.join(d, "integrity.seal"))
    assert verify(d) is True
    # the seal file itself is excluded from the digest (no feedback loop)
    assert generate_integrity_seal(d) == digest


def test_tamper_is_detected(tmp_path):
    d = _make_capsule(tmp_path)
    seal(d)
    with open(os.path.join(d, "trace_claude_t0-0_peer.json"), "a") as f:
        f.write(" ")  # one byte
    assert verify(d) is False


def test_unsealed_capsule_fails_verify(tmp_path):
    d = _make_capsule(tmp_path)
    assert verify(d) is False  # no integrity.seal written yet
