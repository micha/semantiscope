#!/usr/bin/env python3
"""Independent transport and native state tests; no Quint/model speculation."""
import json
import pathlib
import subprocess

NATIVE = str(pathlib.Path(__file__).resolve().with_name("native"))


def call(numbers, index=1, label="alpha"):
    return {"tag": "Call", "value": {"numbers": numbers, "context": {"call": index, "label": label}}}


def wire(value):
    return json.dumps(value, separators=(",", ":"))


def run_dependency(bias):
    process = subprocess.Popen([NATIVE, "dependency", str(bias)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    totals = []
    for index, numbers in enumerate(([3, 4], [2, 3]), 1):
        request = call(numbers, index, 'quote" newline\n unicode\u2603')
        # A similarly named field outside the declared payload must not affect extraction.
        request["unrelated"] = {"numbers": [999]}
        process.stdin.write(wire(request) + "\n")
        process.stdin.flush()
        actual = json.loads(process.stdout.readline())
        expected_total = (7 if index == 1 else 12) + index * bias
        assert actual == {"tag": "Return", "value": {"value": expected_total, "ledger": {"calls": index, "total": expected_total}}}, actual
        totals.append(expected_total)
    process.stdin.close()
    process.stdin = None
    trailing, stderr = process.communicate(timeout=3)
    assert process.returncode == 0 and trailing == "", (process.returncode, stderr)
    assert stderr.count("NATIVE_DEPENDENCY ") == 2, stderr
    print(f"PASS dependency persistent bias={bias}: totals={totals}, two real invocations")


for bias in (0, 10):
    run_dependency(bias)

request = {"tag": "Call", "value": {"arbitrary": [True, None, {"tuple": ["x", 3]}]}}
process = subprocess.Popen([NATIVE, "caller", wire(request)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
assert json.loads(process.stdout.readline()) == request
assert process.poll() is None, "native caller returned before receiving its Return"
reply = {"tag": "Return", "value": {"unrelated_contract": ["done", 42]}}
stdout, stderr = process.communicate(wire(reply) + "\n", timeout=3)
assert process.returncode == 0 and stdout == "", (process.returncode, stdout, stderr)
assert "NATIVE_CALLER return=" + wire(reply) in stderr, stderr
print("PASS caller: one Call, blocked for actual Return, no application-specific verdict")

invalid = [
    '{"tag":"Return","value":{"numbers":[3],"context":{"call":1,"label":"x"}}}',
    '{"tag":"Call","value":{"numbers":[3.0],"context":{"call":1,"label":"x"}}}',
    '{"tag":"Call","value":{"numbers":[true],"context":{"call":1,"label":"x"}}}',
    '{"tag":"Call","value":{"numbers":[9007199254740992],"context":{"call":1,"label":"x"}}}',
    '{"tag":"Call","value":{"numbers":[9007199254740991,1],"context":{"call":1,"label":"x"}}}',
    '{"tag":"Call","tag":"Call","value":{"numbers":[],"context":{"call":1,"label":"x"}}}',
    '{"tag":"Call","value":{"numbers":[],"context":{"call":1,"label":false}}}',
    '{"tag":"Call","value":{"numbers":[],"context":{"call":1,"label":"x"}},}',
]
for request in invalid:
    result = subprocess.run([NATIVE, "dependency", "0"], input=request + "\n", capture_output=True, text=True, timeout=3)
    assert result.returncode == 2 and result.stdout == "" and "NATIVE_DEPENDENCY " not in result.stderr, result
print(f"PASS native dependency rejects {len(invalid)} malformed/ill-typed/unsafe requests before mutation")

escaped = r'{"t\u0061g":"C\u0061ll","value":{"numbers":[-7,2],"context":{"call":1,"label":"x"}}}'
result = subprocess.run([NATIVE, "dependency", "0"], input=escaped + "\n", capture_output=True, text=True, timeout=3)
assert result.returncode == 0 and json.loads(result.stdout)["value"]["value"] == -5, result
print("PASS JSON escaped protocol keys and negative integer arithmetic")
