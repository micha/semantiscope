#!/usr/bin/env python3
"""Reproduce the spike matrix; all behavioral verdicts come from replay.py/Quint.

The application names below only select ordinary production factories and Quint
files. There are no request builders, state projections, or domain expectations
in this script. Fault expectations check the experiment, not application rules.
"""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parent
APPLICATIONS = ("dml", "bank")
FAULTS = ("none", "wrong_result", "wrong_state", "erroneous_rejection", "lost_staged", "poison")
SEEDS = (1, 7, 19)


def command(argv: list[str], timeout: int = 120) -> dict:
    completed = subprocess.run(argv, cwd=ROOT, text=True, capture_output=True, timeout=timeout)
    return {"command": argv, "returncode": completed.returncode,
            "stdout": completed.stdout, "stderr": completed.stderr}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts", type=Path, default=ROOT / "artifacts" / "demo")
    args = parser.parse_args()
    artifact_dir = args.artifacts.resolve()
    artifact_dir.mkdir(parents=True, exist_ok=True)
    summary = {"versions": {}, "preflight": [], "runs": [], "source_sha256": {},
               "started_unix": time.time()}
    for executable in (["quint", "--version"], ["python3", "--version"], ["node", "--version"]):
        result = command(executable)
        if result["returncode"]:
            raise RuntimeError(result)
        summary["versions"][executable[0]] = result["stdout"].strip()
    for argv in (["quint", "typecheck", "dml.qnt"], ["quint", "typecheck", "bank.qnt"],
                 [sys.executable, "-m", "unittest", "discover", "-v"]):
        result = command(argv)
        summary["preflight"].append(result)
        if result["returncode"]:
            raise RuntimeError(result)

    matrix = []
    for application in APPLICATIONS:
        matrix.extend((application, fault, "story", 1, 4) for fault in FAULTS)
        matrix.append((application, "none", "story", 1, 3))
        matrix.extend((application, "none", "generated", seed, 32) for seed in SEEDS)
    for application, fault, mode, seed, steps in matrix:
        name = f"{application}-{fault}-{mode}-{seed}-{steps}"
        output = artifact_dir / (name + ".json")
        result = command([sys.executable, "replay.py", f"--contract={application}.qnt",
                          f"--program=apps:{application}_program", f"--fault={fault}",
                          f"--mode={mode}", f"--seed={seed}", f"--steps={steps}",
                          f"--output={output}"])
        expected_code = 0 if fault == "none" else 1
        if result["returncode"] != expected_code:
            raise RuntimeError(result)
        evidence = json.loads(output.read_text())
        expected_status = "pass" if fault == "none" else "nonconforming"
        if evidence["status"] != expected_status:
            raise RuntimeError(evidence)
        if fault != "none":
            expected_step = 2 if fault == "erroneous_rejection" else 3
            if evidence.get("failure_step") != expected_step:
                raise RuntimeError("seeded fault did not fail at its first affected boundary")
            if len(evidence["observations"]) != expected_step:
                raise RuntimeError("replay continued past its first failure")
        result.update(name=name, evidence=str(output.relative_to(ROOT)),
                      status=evidence["status"], checked_steps=len(evidence["observations"]),
                      failure_step=evidence.get("failure_step"))
        summary["runs"].append(result)
        print(result["stdout"].strip(), flush=True)

    summary["run_count"] = len(summary["runs"])
    summary["checked_steps"] = sum(run["checked_steps"] for run in summary["runs"])
    summary["status_counts"] = dict(Counter(run["status"] for run in summary["runs"]))
    # Hash reviewed source after running: no git, external repositories, or installs needed.
    for path in sorted([*ROOT.glob("*.py"), *ROOT.glob("*.qnt")]):
        summary["source_sha256"][path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    summary["finished_unix"] = time.time()
    (artifact_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({key: summary[key] for key in
                      ("run_count", "checked_steps", "status_counts", "versions")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
