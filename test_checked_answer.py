"""All senders and token counts are local fixtures."""
import json
import unittest

from checked_answer import Reply, ask_checked
from demo import check_shipment


def grade(text):
    return text == "ok", "" if text == "ok" else "Use lowercase."


def run(replies, validator=grade, **options):
    stream = iter(replies)
    return ask_checked("answer", lambda messages, budget: next(stream), validator, **options)


class CheckedAnswerTests(unittest.TestCase):
    def test_first_attempt(self):
        result = run([Reply("ok", "stop", 11, 2)])
        self.assertTrue(result.verified)
        self.assertEqual(result.answer, "ok")
        self.assertEqual(result.receipt()["total_tokens"], 13)
        self.assertEqual(len(result.attempts), 1)

    def test_feedback_and_original_task_retained(self):
        sent = []

        def send(messages, limit):
            sent.append([m.copy() for m in messages])
            messages[0]["content"] = "changed"
            self.assertEqual(limit, 24)
            return (Reply("OK", "stop", 7, 2) if len(sent) == 1
                    else Reply("ok", "stop", 15, 1))

        result = ask_checked("Résumé", send, grade, max_output=24)
        self.assertEqual(result.answer, "ok")
        self.assertEqual([m["role"] for m in sent[1]], ["user", "assistant", "user"])
        self.assertEqual(sent[1][0]["content"], "Résumé")
        self.assertEqual(sent[1][1]["content"], "OK")
        self.assertTrue(sent[1][2]["content"].endswith("Use lowercase."))
        receipt = result.receipt()
        self.assertEqual((receipt["input_tokens"], receipt["output_tokens"]), (22, 3))
        self.assertEqual(receipt["total_tokens"], 25)
        self.assertEqual([a.outcome for a in result.attempts], ["failed", "passed"])
        self.assertNotIn("lowercase", json.dumps(receipt))
        self.assertNotIn("Résumé", json.dumps(receipt))
        self.assertNotIn("OK", json.dumps(receipt))

    def test_two_corrections(self):
        replies = [Reply(t, "stop") for t in ("a", "b", "ok")]
        result = run(replies, lambda text: (text == "ok", "fix " + text), retries=2)
        self.assertTrue(result.verified)
        self.assertEqual(len(result.attempts), 3)

    def test_missing_counts_stay_unknown(self):
        result = run([Reply("bad", "stop", 3), Reply("ok", "stop", 7, 2)])
        self.assertEqual(result.receipt()["input_tokens"], 10)
        self.assertIsNone(result.receipt()["output_tokens"])
        self.assertIsNone(result.receipt()["total_tokens"])

    def test_no_diagnostic(self):
        result = run([Reply("bad", "stop")], lambda _: (False, "  "))
        self.assertEqual(result.decision, "no_diagnostic")
        self.assertIsNone(result.answer)

    def test_exhaustion(self):
        for retries in (0, 1, 2):
            result = run([Reply(text, "stop") for text in "abc"],
                         lambda t: (False, "fix " + t), retries=retries)
            self.assertEqual(result.decision, "attempt_limit")
            self.assertIsNone(result.answer)
            self.assertEqual(len(result.attempts), retries + 1)

    def test_repetition(self):
        for second, diagnostic in (("b", "first"), ("a", "second")):
            notes = iter(("first", diagnostic))
            result = run([Reply("a", "stop"), Reply(second, "stop")],
                         lambda _: (False, next(notes)), retries=2)
            self.assertEqual(result.decision, "repeated_failure")
            self.assertIsNone(result.answer)

    def test_truncated_and_tool_output_never_graded(self):
        seen = []
        for reply in (Reply("ok", "length"), Reply("ok", "stop", truncated=True),
                      Reply("ok", "stop", refused=True), Reply("ok", "stop", tool_calls=True),
                      Reply("ok", "other"), Reply("  ", "stop")):
            result = run([reply], seen.append)
            self.assertEqual(result.decision, "incomplete")
            self.assertIsNone(result.answer)
        self.assertFalse(seen)

    def test_partial_retry_never_returns_previous_answer(self):
        result = run([Reply("bad", "stop", 10, 2), Reply("", "length", 17, 6)])
        self.assertEqual(result.decision, "incomplete")
        self.assertIsNone(result.answer)
        self.assertEqual(result.receipt()["total_tokens"], 35)

    def test_invalid_validator_contract(self):
        for verdict in (None, True, (1, "ok"), (False, 0), (True, "a"*769),
                        (True, "\ud800"), [True, ""]):
            result = run([Reply("ok", "stop")], lambda _: verdict)
            self.assertEqual(result.decision, "invalid_verdict")
            self.assertIsNone(result.answer)

    def test_validator_exception(self):
        result = run([Reply("ok", "stop", 4, 1)], lambda _: 1/0)
        self.assertEqual(result.decision, "validator_failed")
        self.assertEqual(result.receipt()["total_tokens"], 5)

    def test_send_failure_counts_the_attempt(self):
        result = run([Reply("bad", "stop", 4, 1)])
        self.assertEqual(result.decision, "send_failed")
        self.assertEqual(len(result.attempts), 2)
        self.assertIsNone(result.receipt()["total_tokens"])

    def test_invalid_reply(self):
        for reply in (True, Reply("ok", None), Reply("ok", "stop", refused=1),
                      Reply("\ud800", "stop")):
            self.assertEqual(run([reply]).decision, "invalid_reply")

    def test_bad_metering(self):
        for n in (-1, True, "1", 1.2, 0):
            self.assertEqual(run([Reply("ok", "stop", 1, n)]).decision, "invalid_usage")
        self.assertEqual(run([Reply("ok", "stop", 1, 11)], max_output=10).decision,
                         "output_limit")

    def test_context_reserved_before_retry(self):
        result = run([Reply("bad", "stop", 5, 2)], count_input=lambda msgs: 4 + len(msgs),
                     context_limit=10, max_output=5)
        self.assertEqual(result.decision, "context_limit")
        self.assertEqual(len(result.attempts), 1)
        self.assertEqual(result.receipt()["total_tokens"], 7)

    def test_initial_budget_blocks_send(self):
        for estimate, outcome in ((8, "context_limit"), (-1, "count_failed"),
                                  (True, "count_failed")):
            result = run([], count_input=lambda msgs: estimate, context_limit=10, max_output=5)
            self.assertEqual(result.decision, outcome)
            self.assertFalse(result.attempts)
            self.assertEqual(result.receipt()["total_tokens"], 0)

    def test_bad_count_detected_after_send(self):
        result = run([Reply("ok", "stop", 7, 2)], count_input=lambda _: 4,
                     context_limit=10, max_output=5)
        self.assertEqual(result.decision, "context_limit")
        self.assertIsNone(result.answer)

    def test_invalid_config(self):
        for options in ({"retries": True}, {"retries": 3}, {"retries": -1},
                        {"max_output": 0}, {"count_input": lambda _: 1},
                        {"context_limit": 500}):
            with self.assertRaises(ValueError):
                run([], **options)

    def test_demo_requires_exact_schema(self):
        for value in ('{"shipped_units":39.0}', '{"shipped_units":39,"shipped_units":39}',
                      '{"shipped_units":39,"note":"ok"}', '{"total":39}', 'broken'):
            self.assertFalse(check_shipment(value)[0])
        self.assertTrue(check_shipment('{"shipped_units":39}')[0])


if __name__ == "__main__":
    unittest.main()
