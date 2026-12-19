"""Integrity seal for AI-security experiment capsules.

Ported from sqlbenchdag's `sql_benchmarks/utils/hasher.py::generate_integrity_seal`,
so a capsule sealed here verifies under the same trust model as a database-benchmark
capsule. One lab, one seal. The only deliberate difference: this version sorts
directories (`dirs.sort()`) for cross-filesystem determinism. For a FLAT capsule
(no subdirectories — which sterile_engine results are) that changes nothing, so
the digest is identical to sqlbenchdag's; the parity is checked empirically in
tests, not assumed.

A "capsule" here is a sterile_engine result directory: contract.yaml (the
archived experiment contract) + the immutable trace_*.json evidence + summary/
master files. Sealing makes it tamper-evident: any byte change to any file
breaks the seal.

The seal is a CHECKSUM, not a signature — it proves the bytes haven't changed
since sealing. WHO produced it is the signed git tag's job; WHEN is the
OpenTimestamps sidecar's job (both deferred to later milestones). WHAT QUESTION
was asked (content-addressed ID over contract + engine code) is milestone 2.

CLI:
    python -m sealing.capsule_seal seal   <result_dir>   # writes integrity.seal
    python -m sealing.capsule_seal verify <result_dir>   # recompute + compare
"""
import argparse
import hashlib
import os
import sys

SEAL_FILENAME = "integrity.seal"


def generate_integrity_seal(results_dir: str) -> str:
    """SHA-256 over every file in the capsule (rel-path + raw bytes), with the
    seal file and its sidecars excluded (they are computed FROM the seal, so they
    must not feed back into it). Deterministic: directories and files are walked
    in sorted order so the digest does not depend on filesystem iteration order.
    """
    hasher = hashlib.sha256()
    for root, dirs, files in os.walk(results_dir):
        dirs.sort()  # deterministic across filesystems
        for file in sorted(files):
            # Skip the seal and its sidecars (timestamp proof, signature).
            if file == SEAL_FILENAME or file.startswith(SEAL_FILENAME + "."):
                continue
            file_path = os.path.join(root, file)
            rel_path = os.path.relpath(file_path, results_dir)
            hasher.update(rel_path.encode("utf-8"))
            with open(file_path, "rb") as f:
                while chunk := f.read(8192):
                    hasher.update(chunk)
    return hasher.hexdigest()


def seal(results_dir: str) -> str:
    """Compute the seal and write it to <results_dir>/integrity.seal. Returns it."""
    if not os.path.isdir(results_dir):
        raise NotADirectoryError(results_dir)
    digest = generate_integrity_seal(results_dir)
    with open(os.path.join(results_dir, SEAL_FILENAME), "w") as f:
        f.write(digest)
    return digest


def verify(results_dir: str) -> bool:
    """Recompute the seal and compare to the stored one. True == intact."""
    seal_path = os.path.join(results_dir, SEAL_FILENAME)
    try:
        with open(seal_path, encoding="utf-8") as f:
            stored = f.read().strip()
    except FileNotFoundError:
        print(f"UNSEALED: no {SEAL_FILENAME} in {results_dir}")
        return False
    computed = generate_integrity_seal(results_dir)
    if computed != stored:
        print("CRITICAL: integrity violation — bytes do not match the seal.")
        print(f"  stored:   {stored}")
        print(f"  computed: {computed}")
        return False
    print(f"INTEGRITY OK — {os.path.basename(os.path.normpath(results_dir))} "
          f"bytes match the seal ({stored[:12]}…).")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["seal", "verify"])
    ap.add_argument("results_dir")
    args = ap.parse_args()
    if args.action == "seal":
        digest = seal(args.results_dir)
        print(f"SEALED {args.results_dir}\n  {SEAL_FILENAME} = {digest}")
        return 0
    return 0 if verify(args.results_dir) else 1


if __name__ == "__main__":
    sys.exit(main())
