#!/usr/bin/env python3
"""App-agnostic replay against executable Quint contracts.

Convention: a contract exports initial, accepts, transition, init, step,
storyStep and a typed event variable with Call(Input) values. A production
factory returns an object with call(request) and snapshot(). No expected
state/result from a generated trace is sent to or used as an app observation.
"""

from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
import sys
from threading import Thread
from typing import Any


class InfrastructureError(RuntimeError):
    pass


def literal(value: Any) -> str:
    """Encode records/lists/bools/ints and unescaped printable-ASCII strings.

    Quint's CLI string syntax does not decode JSON escapes. Reject strings with
    quotes, backslashes, controls, or non-ASCII codepoints rather than silently
    comparing a different value. Record keys must be ASCII Quint identifiers.
    """
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        if any(ord(character) < 32 or ord(character) > 126
               or character in ('"', "\\") for character in value):
            raise InfrastructureError(
                "strings must be printable ASCII without double quotes or backslashes"
            )
        return '"' + value + '"'
    if isinstance(value, list):
        return "[" + ",".join(literal(item) for item in value) + "]"
    if isinstance(value, dict):
        if not value:
            raise InfrastructureError("empty records are outside this prototype subset")
        if not all(isinstance(key, str) and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key)
                   for key in value):
            raise InfrastructureError("record field names must be Quint identifiers")
        return "{" + ",".join(f"{key}:{literal(item)}" for key, item in value.items()) + "}"
    raise InfrastructureError(f"unsupported logical value: {type(value).__name__}")


def from_itf(value: Any) -> Any:
    if isinstance(value, list):
        return [from_itf(item) for item in value]
    if isinstance(value, dict):
        if set(value) == {"#bigint"}:
            return int(value["#bigint"])
        return {key: from_itf(item) for key, item in value.items() if key != "#meta"}
    return value


class Quint:
    """Persistent CLI evaluator; malformed output/errors fail closed, never pass."""

    def __init__(self, contract: Path) -> None:
        self.command = ["quint", "repl", "--backend=typescript", "--verbosity=0",
                        f"--require={contract}::{contract.stem}"]
        self.process = subprocess.Popen(self.command, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        text=True, bufsize=1)
        self.lines: Queue[str | None] = Queue()
        self.sequence = 0
        self.expressions: list[dict[str, str]] = []
        Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.lines.put(line.rstrip("\n"))
        self.lines.put(None)

    def evaluate(self, expression: str) -> str:
        self.sequence += 1
        marker = json.dumps(f"SEMANTISCOPE_END_{self.sequence}")
        assert self.process.stdin is not None
        self.process.stdin.write(expression + "\n" + marker + "\n")
        self.process.stdin.flush()
        output = []
        while True:
            try:
                line = self.lines.get(timeout=15)
            except Empty as error:
                raise InfrastructureError("Quint evaluation timed out") from error
            if line is None:
                raise InfrastructureError("Quint exited: " + "\n".join(output))
            if line.strip() == marker:
                break
            if line.strip():
                output.append(line)
        result = "\n".join(output)
        self.expressions.append({"expression": expression, "output": result})
        return result

    def verdict(self, expression: str) -> bool:
        output = self.evaluate(expression)
        if output not in ("true", "false"):
            raise InfrastructureError("Quint did not produce a boolean verdict: " + output)
        return output == "true"

    def close(self) -> None:
        if self.process.stdin:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        if self.process.stdout:
            self.process.stdout.close()


def generate(contract: Path, mode: str, seed: int, steps: int, trace: Path) -> dict[str, Any]:
    command = ["quint", "run", str(contract), "--backend=typescript", "--seed=" + str(seed),
               "--max-samples=1", "--max-steps=" + str(steps), "--invariant=safe",
               "--step=" + ("storyStep" if mode == "story" else "step"),
               "--out-itf=" + str(trace), "--verbosity=1"]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=45)
    if completed.returncode != 0 or not trace.exists():
        raise InfrastructureError("model generation failed: " + completed.stdout + completed.stderr)
    return {"command": command, "stdout": completed.stdout, "stderr": completed.stderr,
            "trace": str(trace), "returncode": completed.returncode}


def replay(contract: Path, factory_path: str, fault: str, mode: str, seed: int,
           steps: int, output: Path) -> dict[str, Any]:
    output.parent.mkdir(parents=True, exist_ok=True)
    trace = output.with_suffix(".trace.itf.json")
    generation = generate(contract, mode, seed, steps, trace)
    model_trace = json.loads(trace.read_text())
    # Read only Call inputs. Generated model state and model replies are NOT observations.
    calls = []
    for row in model_trace["states"][1:]:
        event = from_itf(row["event"])
        if set(event) != {"tag", "value"} or event["tag"] != "Call":
            raise InfrastructureError("model event must be Call(Input)")
        calls.append(event["value"])
    if len(calls) != steps:
        raise InfrastructureError(f"requested {steps} calls, model supplied {len(calls)}")

    module_name, function_name = factory_path.split(":", 1)
    program = getattr(importlib.import_module(module_name), function_name)(fault=fault)
    report: dict[str, Any] = {
        "contract": str(contract), "factory": factory_path, "fault": fault,
        "mode": mode, "seed": seed, "requested_steps": steps,
        "generation": generation, "observations": [], "status": "pass",
    }
    evaluator = Quint(contract)
    try:
        actual_initial = program.snapshot()
        report["initial_observed"] = actual_initial
        if not evaluator.verdict(f"{literal(actual_initial)} == initial"):
            report.update(status="nonconforming", failure_step=0,
                          permitted=evaluator.evaluate("initial"))
            return report
        for index, request in enumerate(calls, start=1):
            # Reject unsupported model inputs before they can affect the program.
            encoded_request = literal(request)
            before = program.snapshot()
            try:
                result = program.call(request)
            except Exception as error:
                # A crashed call produced no typed Return: preserve its failing history.
                observation = {"step": index, "request": request, "before": before,
                               "accepted": None,
                               "program_error": f"{type(error).__name__}: {error}"}
                try:
                    observation["after"] = program.snapshot()
                except Exception as snapshot_error:
                    observation["observation_error"] = str(snapshot_error)
                report["observations"].append(observation)
                report.update(status="nonconforming", failure_step=index,
                              failure_kind="missing_Return",
                              permitted=evaluator.evaluate(
                                  f"transition({literal(before)},{literal(request)})"))
                break
            after = program.snapshot()
            expression = (f"accepts({literal(before)},Call({encoded_request}),"
                          f"Return({literal(result)}),{literal(after)})")
            accepted = evaluator.verdict(expression)
            report["observations"].append({
                "step": index, "request": request, "before": before,
                "result": result, "after": after, "accepted": accepted,
            })
            if not accepted:
                report.update(status="nonconforming", failure_step=index,
                              permitted=evaluator.evaluate(
                                  f"transition({literal(before)},{literal(request)})"))
                # A failing rejection is checked and stops here: no later commit is run.
                break
        return report
    except Exception as error:
        report.update(status="infrastructure_error", error=str(error))
        raise
    finally:
        report["quint_evaluations"] = evaluator.expressions
        evaluator.close()
        output.write_text(json.dumps(report, indent=2) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contract", required=True, type=Path)
    parser.add_argument("--program", required=True, help="production module:factory")
    parser.add_argument("--fault", default="none")
    parser.add_argument("--mode", choices=("story", "generated"), default="story")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--steps", type=int, default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = replay(args.contract.resolve(), args.program, args.fault, args.mode,
                        args.seed, args.steps, args.output.resolve())
    except Exception as error:
        print(json.dumps({"status": "infrastructure_error", "error": str(error)}))
        return 2
    summary = {key: report[key] for key in ("factory", "fault", "mode", "status")}
    summary["checked_steps"] = len(report["observations"])
    if "failure_step" in report:
        summary["failure_step"] = report["failure_step"]
    print(json.dumps(summary))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
