"""Bounded correction of completed text answers. Python 3.10+, standard library."""

from collections.abc import Callable
from dataclasses import asdict, dataclass

Messages = list[dict[str, str]]


@dataclass(frozen=True)
class Reply:
    """Normalize a single provider response. A normal final answer uses finish='stop'."""

    text: str
    finish: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    truncated: bool = False
    refused: bool = False
    tool_calls: bool = False


@dataclass(frozen=True)
class Attempt:
    number: int
    outcome: str
    input_tokens: int | None
    output_tokens: int | None


@dataclass(frozen=True)
class Result:
    decision: str
    answer: str | None
    attempts: tuple[Attempt, ...]

    @property
    def verified(self) -> bool:
        return self.decision == "verified"

    def receipt(self) -> dict:
        """Summarize all sends without including content or validation diagnostics."""
        def total(field):
            counts = [getattr(a, field) for a in self.attempts]
            return None if None in counts else sum(counts)

        incoming, outgoing = total("input_tokens"), total("output_tokens")
        return {
            "decision": self.decision,
            "verified": self.verified,
            "attempts": [asdict(a) for a in self.attempts],
            "input_tokens": incoming,
            "output_tokens": outgoing,
            "total_tokens": None if None in (incoming, outgoing) else incoming + outgoing,
        }


def _text(value):
    if type(value) is not str:
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return True


def _count(value):
    return type(value) is int and value >= 0


def ask_checked(
    prompt: str,
    send: Callable[[Messages, int], Reply],
    validator: Callable[[str], tuple[bool, str]],
    *,
    retries: int = 1,
    max_output: int = 512,
    context_limit: int | None = None,
    count_input: Callable[[Messages], int] | None = None,
) -> Result:
    """Check visible text using a trusted validator. Only a useful diagnostic permits retry.

    The send adapter must honor the output budget and disable automatic retries.
    Supply a model-aware count of the formatted messages with any context limit.
    """
    if not _text(prompt) or not prompt.strip() or not callable(send) or not callable(validator):
        raise ValueError("Supply a nonempty prompt, a sender and a validator")
    if not _count(retries) or retries > 2 or not _count(max_output) or not max_output:
        raise ValueError("Choose zero to two retries and a positive output budget")
    if (count_input is not None or context_limit is not None) and not (
        callable(count_input) and _count(context_limit) and context_limit
    ):
        raise ValueError("Supply count_input and a positive context_limit together")

    messages = [{"role": "user", "content": prompt}]
    attempts = []
    failed_texts, diagnostics = set(), set()

    def stop(reason, answer=None):
        return Result(reason, answer, tuple(attempts))

    for index in range(retries + 1):
        if count_input is not None:
            try:
                estimate = count_input([m.copy() for m in messages])
            except Exception:
                return stop("count_failed")
            if not _count(estimate):
                return stop("count_failed")
            if estimate + max_output > context_limit:
                return stop("context_limit")

        def record(reason, incoming=None, outgoing=None):
            attempts.append(Attempt(index + 1, reason, incoming, outgoing))
            return stop(reason)

        try:
            reply = send([m.copy() for m in messages], max_output)
        except Exception:
            return record("send_failed")

        if not isinstance(reply, Reply):
            return record("invalid_reply")
        n, k = reply.input_tokens, reply.output_tokens
        if any(v is not None and not _count(v) for v in (n, k)):
            return record("invalid_usage")
        if not _text(reply.text) or not _text(reply.finish) or not all(
            type(flag) is bool for flag in (reply.truncated, reply.refused, reply.tool_calls)
        ):
            return record("invalid_reply", n, k)
        if k == 0 and reply.text.strip():
            return record("invalid_usage", n)
        if k is not None and k > max_output:
            return record("output_limit", n, k)
        if context_limit is not None and n is not None and n + max_output > context_limit:
            return record("context_limit", n, k)
        if (reply.finish != "stop" or not reply.text.strip() or reply.truncated
                or reply.refused or reply.tool_calls):
            return record("incomplete", n, k)

        try:
            verdict = validator(reply.text)
        except Exception:
            return record("validator_failed", n, k)
        if (type(verdict) is not tuple or len(verdict) != 2 or type(verdict[0]) is not bool
                or not _text(verdict[1]) or len(verdict[1]) > 768):
            return record("invalid_verdict", n, k)
        passed, note = verdict
        attempts.append(Attempt(index + 1, "passed" if passed else "failed", n, k))
        if passed:
            return stop("verified", reply.text)
        note = note.strip()
        if not note:
            return stop("no_diagnostic")
        if reply.text in failed_texts or note in diagnostics:
            return stop("repeated_failure")
        if index == retries:
            return stop("attempt_limit")
        failed_texts.add(reply.text)
        diagnostics.add(note)
        messages.extend([
            {"role": "assistant", "content": reply.text},
            {"role": "user", "content": "Return a corrected answer to the original task. "
             "Apply this check.\n" + note},
        ])
    raise AssertionError("Unreachable")
