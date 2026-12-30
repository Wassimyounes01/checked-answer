"""Offline replay with two fixed replies and illustrative token counts."""
import json

from checked_answer import Reply, ask_checked


def check_shipment(text):
    # Preserving pairs makes duplicate keys visible.
    try:
        pairs = json.loads(text, object_pairs_hook=list)
    except ValueError:
        return False, "Return one raw JSON object without formatting."
    if pairs == [("shipped_units", 39)] and type(pairs[0][1]) is int:
        return True, ""
    return False, "Use only the integer field shipped_units. Add the two box counts."


def main():
    replies = iter((
        Reply('{"total":39}', "stop", 32, 5),
        Reply('{"shipped_units":39}', "stop", 72, 7),
    ))

    def replay(messages, max_output):
        return next(replies)

    result = ask_checked(
        "Box A has 22 units. Box B has 17. Return the total in the shipping schema.",
        replay, check_shipment, max_output=64,
    )
    print(json.dumps(result.receipt(), indent=2))
    if not result.verified:
        raise SystemExit(1)
    print(result.answer)


if __name__ == "__main__":
    main()
