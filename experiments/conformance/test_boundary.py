"""Domain-independent tests of the shared synchronous boundary machinery."""

import unittest

from boundary import Call, ProtocolError, Return, Runtime


class Counter:
    def __init__(self):
        self.state = {"value": 0}

    def transition(self, request):
        self.state["value"] += request
        yield Return(self.state["value"])


class Client:
    def __init__(self):
        self.state = {"last_reply": 0}

    def transition(self, request):
        first = yield Call("counter", request)
        second = yield Call("counter", first)
        self.state["last_reply"] = second
        yield Return({"ok": False, "reply": second})


class RuntimeTests(unittest.TestCase):
    def test_synchronous_replies_and_rejection_do_not_undo_provider_calls(self):
        client, counter = Client(), Counter()
        runtime = Runtime(
            {"client": client, "counter": counter},
            {("client", "counter"): "counter"},
        )
        result = runtime.call("client", 3)
        self.assertEqual(result, {"ok": False, "reply": 6})
        self.assertEqual(counter.state, {"value": 6})
        self.assertEqual(client.state, {"last_reply": 6})

    def test_two_clients_share_one_bound_provider(self):
        counter = Counter()
        runtime = Runtime(
            {"one": Client(), "two": Client(), "counter": counter},
            {("one", "counter"): "counter", ("two", "counter"): "counter"},
        )
        self.assertEqual(runtime.call("one", 1)["reply"], 2)
        self.assertEqual(runtime.call("two", 1)["reply"], 6)
        self.assertEqual(counter.state["value"], 6)

    def test_snapshot_reads_authoritative_state_and_does_not_alias_it(self):
        counter = Counter()
        runtime = Runtime({"counter": counter}, {})
        counter.state["value"] = 8
        observed = runtime.snapshot()
        self.assertEqual(observed, {"counter": {"value": 8}})
        observed["counter"]["value"] = 99
        self.assertEqual(counter.state["value"], 8)

    def test_provider_effect_survives_caller_exception(self):
        class FailingClient:
            state = {}

            def transition(self, request):
                yield Call("counter", request)
                raise ValueError("caller failed")

        counter = Counter()
        runtime = Runtime(
            {"client": FailingClient(), "counter": counter},
            {("client", "counter"): "counter"},
        )
        with self.assertRaisesRegex(ValueError, "caller failed"):
            runtime.call("client", 7)
        self.assertEqual(counter.state["value"], 7)

    def test_cycles_are_rejected(self):
        class Recursive:
            state = {}

            def transition(self, request):
                yield Call("self", request)
                yield Return(None)

        runtime = Runtime({"root": Recursive()}, {("root", "self"): "root"})
        with self.assertRaisesRegex(ProtocolError, "cyclic"):
            runtime.call("root", None)

    def test_missing_return_is_rejected(self):
        class MissingReturn:
            state = {}

            def transition(self, request):
                if False:
                    yield Return(request)

        runtime = Runtime({"root": MissingReturn()}, {})
        with self.assertRaisesRegex(ProtocolError, "without Return"):
            runtime.call("root", None)

    def test_yield_after_return_is_rejected(self):
        class ExtraReturn:
            state = {}

            def transition(self, request):
                yield Return(request)
                yield Return(request)

        runtime = Runtime({"root": ExtraReturn()}, {})
        with self.assertRaisesRegex(ProtocolError, "after Return"):
            runtime.call("root", None)


if __name__ == "__main__":
    unittest.main()
