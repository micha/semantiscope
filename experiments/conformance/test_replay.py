"""Domain-independent replay/transport unit tests with a fake evaluator.

These test infrastructure trust boundaries, not application behavior. Live Quint
conformance runs are reproduced by run_demo.py.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from replay import InfrastructureError, Quint, from_itf, literal, replay


class Evaluator:
    def __init__(self, decisions):
        self.decisions = iter(decisions)
        self.expressions = []
        self.closed = False

    def verdict(self, expression):
        self.expressions.append({"expression": expression})
        decision = next(self.decisions)
        if isinstance(decision, Exception):
            raise decision
        return decision

    def evaluate(self, expression):
        self.expressions.append({"expression": expression})
        return "permitted by the supplied contract"

    def close(self):
        self.closed = True


class Program:
    def __init__(self, crash=False):
        self.requests = []
        self.value = 0
        self.crash = crash

    def call(self, request):
        self.requests.append(request)
        self.value += 1
        if self.crash:
            raise ValueError("implementation crashed")
        return {"actual_reply": self.value}

    def snapshot(self):
        return {"actual_value": self.value}


class ReplayTests(unittest.TestCase):
    def invoke(self, directory, program, evaluator, request_override=None):
        def generate(contract, mode, seed, steps, trace):
            rows = [{}]
            for number in range(steps):
                rows.append({
                    "event": {"tag": "Call", "value": (
                        {"number": number} if request_override is None else request_override
                    )},
                    "state": "UNTRUSTED_GENERATED_STATE",
                    "reply": "UNTRUSTED_GENERATED_REPLY",
                })
            trace.write_text(json.dumps({"states": rows}))
            return {"mock": "generation"}

        output = Path(directory) / "evidence.json"
        factory = SimpleNamespace(factory=lambda fault: program)
        with patch("replay.generate", side_effect=generate), \
                patch("replay.Quint", return_value=evaluator), \
                patch("replay.importlib.import_module", return_value=factory):
            result = replay(Path(directory) / "opaque.qnt", "opaque:factory", "none",
                            "story", 1, 3, output)
        return result, output

    def test_actual_observations_only_and_stop_at_first_false_verdict(self):
        program = Program()
        evaluator = Evaluator([True, True, False])
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            report, output = self.invoke(directory, program, evaluator)
            self.assertEqual(json.loads(output.read_text())["status"], "nonconforming")
        self.assertEqual(program.requests, [{"number": 0}, {"number": 1}])
        self.assertEqual(report["failure_step"], 2)
        self.assertEqual(len(report["observations"]), 2)
        expression_text = json.dumps(evaluator.expressions)
        self.assertNotIn("UNTRUSTED_GENERATED", expression_text)
        self.assertIn("actual_value", expression_text)
        self.assertIn("actual_reply", expression_text)
        self.assertTrue(evaluator.closed)

    def test_implementation_exception_preserves_failing_input_and_effect(self):
        program = Program(crash=True)
        evaluator = Evaluator([True])
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            report, _ = self.invoke(directory, program, evaluator)
        self.assertEqual(report["status"], "nonconforming")
        self.assertEqual(report["failure_kind"], "missing_Return")
        self.assertEqual(report["failure_step"], 1)
        observation = report["observations"][0]
        self.assertEqual(observation["request"], {"number": 0})
        self.assertEqual(observation["before"], {"actual_value": 0})
        self.assertEqual(observation["after"], {"actual_value": 1})
        self.assertIn("ValueError", observation["program_error"])
        self.assertIsNone(observation["accepted"])

    def test_evaluator_error_is_never_a_pass(self):
        evaluator = Evaluator([True, InfrastructureError("not a boolean")])
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            with self.assertRaisesRegex(InfrastructureError, "not a boolean"):
                self.invoke(directory, Program(), evaluator)
            saved = json.loads((Path(directory) / "evidence.json").read_text())
            self.assertEqual(saved["status"], "infrastructure_error")
        self.assertTrue(evaluator.closed)

    def test_unsupported_model_input_cannot_affect_program(self):
        program = Program()
        evaluator = Evaluator([True])
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            with self.assertRaisesRegex(InfrastructureError, "printable ASCII"):
                self.invoke(directory, program, evaluator, {"text": "é"})
            saved = json.loads((Path(directory) / "evidence.json").read_text())
            self.assertEqual(saved["status"], "infrastructure_error")
        self.assertEqual(program.requests, [])
        self.assertEqual(program.value, 0)
        self.assertTrue(evaluator.closed)

    def test_cli_evaluator_accepts_only_one_exact_boolean(self):
        evaluator = Quint.__new__(Quint)
        for text, expected in (("true", True), ("false", False)):
            with patch.object(evaluator, "evaluate", return_value=text):
                self.assertIs(evaluator.verdict("expression"), expected)
        for text in ("", "error", "true\nfalse", "True", "true\nwarning"):
            with patch.object(evaluator, "evaluate", return_value=text):
                with self.assertRaises(InfrastructureError):
                    evaluator.verdict("expression")

    def test_unsupported_strings_fail_without_executing_quint(self):
        with patch("replay.Quint") as evaluator:
            for text in ('quote"', "slash\\", "line\n", "é", "🚀"):
                with self.assertRaises(InfrastructureError):
                    literal({"actual_input": text})
            evaluator.assert_not_called()

    def test_literal_subset_and_bigint_decoding(self):
        self.assertEqual(
            literal({"flag": True, "number": -12, "text": "plain value", "items": []}),
            '{flag:true,number:-12,text:"plain value",items:[]}',
        )
        for value in (None, 1.5, set(), {}, {"bad-key": 1},
                      'quote"', "slash\\", "line\n", "tab\t", "é", "🚀"):
            with self.assertRaises(InfrastructureError):
                literal(value)
        self.assertEqual(from_itf({"number": {"#bigint": "9007199254740993"}}),
                         {"number": 9007199254740993})


if __name__ == "__main__":
    unittest.main()
