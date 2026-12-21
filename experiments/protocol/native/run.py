#!/usr/bin/env python3
"""Build, cross-check, and record controlled native-cost evidence (stdlib only)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import re
import shlex
import statistics
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EVIDENCE = HERE / "evidence"
VARIANTS = ("direct", "static", "dynamic")
SEED = 184467
MASK = (1 << 64) - 1


def command(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=HERE, text=True, capture_output=True, check=check)


def reference(rounds: int, seed: int) -> tuple[int, int]:
    inputs = []
    for _ in range(4096):
        seed ^= (seed << 13) & MASK
        seed ^= seed >> 7
        seed ^= (seed << 17) & MASK
        inputs.append(((seed & 1023) - 512, bool(seed & 1024)))
    value = 0
    checksum = 0x75902D38B14F6A09
    for _ in range(rounds):
        for delta, rejected in inputs:
            value += delta
            checksum = (((checksum << 7) | (checksum >> 57)) & MASK)
            checksum ^= value & MASK
            checksum ^= int(not rejected)
    return value, checksum


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=9)
    parser.add_argument("--target-ms", type=float, default=125.0)
    parser.add_argument("--rounds", type=int)
    args = parser.parse_args()
    if args.samples < 3 or args.target_ms <= 0:
        parser.error("use at least three samples and a positive target duration")
    EVIDENCE.mkdir(exist_ok=True)
    compiler = shlex.split(os.environ.get("CXX", "c++"))
    build = command(["make", "-B", f"CXX={shlex.join(compiler)}", "all", "test", "sanitize"])
    (EVIDENCE / "build-and-checks.txt").write_text(build.stdout + build.stderr)
    print(build.stdout, end="")
    # Invalid implementations are rejected by the same typed native binding.
    bad_source = HERE / "build" / "bad-provider.cpp"
    bad_source.write_text('''#include "components.hpp"
namespace ex = semantiscope::example;
struct Bad {
  ex::client::Result operator()(ex::store::State&, const ex::store::Input&) {
    return {0, false};
  }
};
int main() {
  ex::StoreRuntime runtime({0});
  auto port = runtime.bind<ex::store::Input, ex::store::Result>(Bad{});
  return static_cast<int>(port({1}).value);
}
''')
    bad = command(compiler + ["-std=c++20", "-I.", "-c", str(bad_source),
                              "-o", "build/bad-provider.o"], check=False)
    (EVIDENCE / "bad-provider.txt").write_text(bad.stdout + bad.stderr)
    if bad.returncode == 0 or "provider result must exactly match" not in bad.stderr:
        raise RuntimeError("bad-provider negative compile test did not fail as expected")

    affinity = sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else []
    pin = ["taskset", "-c", str(affinity[0])] if affinity else []

    def run(variant: str, rounds: int, choice: int) -> dict:
        result = command(pin + [str(HERE / "build/benchmark"), variant,
                                str(rounds), str(SEED), str(choice)])
        return json.loads(result.stdout)

    # Independent host-language oracle for a bounded history, both provider choices.
    expected = reference(3, SEED)
    correctness = []
    for choice in (0, 1):
        for variant in VARIANTS:
            result = run(variant, 3, choice)
            if (result["final_value"], result["checksum"]) != expected:
                raise RuntimeError(f"independent reference mismatch: {result}")
            correctness.append(result)
    calibration = run("direct", 4096, 0)
    rounds = args.rounds if args.rounds is not None else max(1, min(1000000, round(
        4096 * args.target_ms * 1e6 / calibration["elapsed_ns"])))
    if not 1 <= rounds <= 1000000:
        parser.error("rounds must be 1..1000000")
    generator = random.Random(20261220)
    samples = []
    expected_final = reference(1, SEED)[0] * rounds
    long_result = None
    for sample in range(args.samples):
        order = list(VARIANTS)
        generator.shuffle(order)
        for variant in order:
            result = run(variant, rounds, sample & 1)
            observed = (result["final_value"], result["checksum"])
            if observed[0] != expected_final:
                raise RuntimeError(f"long-run final state mismatch: {result}")
            if long_result is None:
                long_result = observed
            if observed != long_result:
                raise RuntimeError(f"cross-variant checksum mismatch: {result}")
            result.update(sample=sample, choice=sample & 1,
                          ns_per_operation=result["elapsed_ns"] / result["operations"])
            samples.append(result)
    summary = {}
    for variant in VARIANTS:
        values = [s["ns_per_operation"] for s in samples if s["variant"] == variant]
        summary[variant] = {"median_ns_per_operation": statistics.median(values),
                            "min_ns_per_operation": min(values),
                            "max_ns_per_operation": max(values),
                            "samples": len(values)}
    direct_median = summary["direct"]["median_ns_per_operation"]
    for value in summary.values():
        value["median_ratio_to_direct"] = value["median_ns_per_operation"] / direct_median

    machine_code = {}
    disassemblies = []
    for variant in VARIANTS:
        symbol = f"run_{variant}"
        disassembly = command(["objdump", "-d", f"--disassemble={symbol}",
                               "build/benchmark"]).stdout
        disassemblies.append(disassembly)
        words = re.findall(r"^\s*[0-9a-f]+:\s+([0-9a-f]{8})\s+", disassembly, re.M)
        machine_code[variant] = {
            "aarch64_instruction_count": len(words),
            "instruction_word_sha256": hashlib.sha256("".join(words).encode()).hexdigest(),
            "contains_indirect_call": bool(re.search(r"\bblr\s", disassembly)),
        }
    (EVIDENCE / "disassembly.txt").write_text("\n".join(disassemblies))
    symbols = command(["nm", "-S", "-C", "--defined-only", "build/benchmark"]).stdout
    (EVIDENCE / "symbols.txt").write_text(symbols)
    same_code = (machine_code["direct"]["aarch64_instruction_count"] > 0 and
                 machine_code["direct"]["instruction_word_sha256"] ==
                 machine_code["static"]["instruction_word_sha256"])
    production_observer_symbols = [line for line in symbols.splitlines()
                                   if re.search(r"observation::|for_each_leaf|snapshot_json", line)]
    sources = [p for p in HERE.iterdir() if p.suffix in (".cpp", ".hpp", ".py")]
    sources += [HERE / "Makefile", ROOT / "generated/protocol.hpp",
                ROOT / "observation/observe.hpp", ROOT / "spec/contracts.qnt"]
    source_hashes = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(sources)}
    output = {
        "environment": {"platform": platform.platform(), "machine": platform.machine(),
                        "compiler": command(compiler + ["--version"]).stdout,
                        "quint": command(["quint", "--version"]).stdout.strip(),
                        "compile_flags": "-std=c++20 -Wall -Wextra -Werror -pedantic -O3 -DNDEBUG -fno-ipa-icf",
                        "link_time_optimization": False,
                        "cpu_affinity": affinity, "pinned_cpu": affinity[0] if affinity else None},
        "method": {"seed": SEED, "inputs_per_round": 4096, "rounds": rounds,
                   "warmup_rounds_per_process": 64, "requested_target_ms": args.target_ms,
                   "samples_per_variant": args.samples,
                   "randomization_seed": 20261220,
                   "note": "VM wall-clock samples; no CPU isolation/frequency control or hardware counters. The tiny workload is not representative of storage or full applications."},
        "independent_reference": {"rounds": 3, "expected_final_value": expected[0],
                                  "expected_checksum": expected[1], "runs": correctness},
        "calibration": calibration, "samples": samples, "summary": summary,
        "compiler_evidence": {"functions": machine_code,
                              "direct_static_identical_instruction_words": same_code,
                              "production_observer_symbols": production_observer_symbols,
                              "note": "Instruction-word comparison is specific to aarch64 objdump output; symbol absence alone is not proof that arbitrary inlined observation is absent."},
        "source_sha256": source_hashes,
    }
    (EVIDENCE / "results.json").write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps({"summary": summary, "direct_static_identical_instruction_words": same_code,
                      "results": str((EVIDENCE / "results.json").relative_to(ROOT))}, indent=2))


if __name__ == "__main__":
    main()
