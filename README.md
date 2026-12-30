![Checked Answer](assets/cover.svg)

# Checked Answer

**Catch a plausible wrong answer before it reaches your workflow.** Give the library a text generator and a test you trust. A failed check can trigger one correction by default. Only a complete, passing answer is released.

**[Download ZIP](../../releases/download/v1.0.0/checked-answer-1.0.0.zip)** &nbsp; · &nbsp; [SHA-256](../../releases/download/v1.0.0/SHA256SUMS.txt) &nbsp; · &nbsp; [Release notes](../../releases/tag/v1.0.0)

**Python 3.10+** · **Standard library only** · **Offline demo** · **Zero to two retries**

## What if the answer is right but the format is wrong?

A calendar importer requires a field called `meeting_date`. A reply containing only `date` will fail a validator that checks the exact key. Give the generator the correction and accept a second reply only if the field and its value pass the same test.

- **Invoice import** — Check that a total equals the sum of the provided rows before passing it to a spreadsheet.
- **Multiple choice** — Allow only one of the listed choices. Flag a paragraph of explanation when the next step expects a single letter.

> [!TIP]
> Run `python demo.py` and read [the validator](demo.py) to see why the first reply is rejected despite correct arithmetic.

Your validator defines the guarantee. Checking the field name alone cannot establish that the date is correct.

## Stop the wrong product code from entering a catalog

An AI writing a catalog entry from a buyer’s request might choose a code for another color. Checking the shape of the code alone would let it through.

**Worked example** — Supply a trusted mapping where the blue mug is `M17` and the green mug is `M71`. Ask for the blue mug’s code alone. Have your validator compare the entire reply with the known value. A first response of `M71` should fail. Have the validator explain that the returned code belongs to the wrong color. An empty diagnostic stops the retry. A corrected `M17` can pass on the default retry.

**What you gain** — Inspect both attempt records and confirm only the passing code reaches the next step. If both answers fail, hold the import.

**When to keep it simple** — Use a direct lookup when the item is already identified. This helps when a larger generation step feeds a strict downstream field.

[Compare related tools](../../../genesis-suite/blob/codex/initial-release/TOOLS.md) · [Test against your current workflow](../../../genesis-suite/blob/codex/initial-release/WORKFLOWS.md)

## Try the shipping example

A warehouse sends 22 units in one box and 17 in another. Both replies below get the arithmetic right. Only one can be imported.

| Attempt | Visible reply | Decision |
| --- | --- | --- |
| 1 | `{"total":39}` | Reject. The importer expects `shipped_units`. |
| 2 | `{"shipped_units":39}` | Accept. The field name, type and value all match. |

From the extracted folder, run these commands.

```sh
python demo.py
python -m unittest -v
```

The [demo](demo.py) replays two fixed answers and prints a receipt followed by the verified JSON. The illustrative counts add up to **104 input tokens and 12 output tokens** across both attempts. No model, key or internet connection is needed.

## Use your own test

Copy [checked_answer.py](checked_answer.py) into your project. This complete example uses a fixed sender so you can run it immediately.

```python
from checked_answer import Reply, ask_checked

def send(messages, max_output):
    # Replace this fixture with your provider adapter.
    return Reply(text=" 42 ", finish="stop")

def check(text):
    return text.strip() == "42", "Return only the digits of the sum."

result = ask_checked("Add 19 and 23.", send, check, retries=1, max_output=32)
if result.verified:
    print(result.answer.strip())
else:
    print(result.decision)

print(result.receipt())
```

### Connect a generator

Your `send(messages, max_output)` function receives a fresh list of role and content dictionaries plus the output token cap. Send the messages as given, disable automatic retries and return a `Reply`.

- Set **finish** to `"stop"` only for a normal, complete answer. Preserve truncation, refusal and tool requests using `truncated`, `refused` and `tool_calls`.
- Put only the final visible answer in **text**. Include actual **input_tokens** and **output_tokens** when available. Leave unavailable counts as `None`.
- For a context budget, set both `context_limit` and `count_input`. The counter must account for the provider’s full message formatting. Each send reserves its output allowance first. A repair that cannot fit stops before the next request.

### Design the validator

Return a tuple containing a Boolean and a short diagnostic of at most 768 characters. Check against independent facts or a schema. The [shipping validator](demo.py) rejects duplicate keys, extra fields and floating-point substitutes for integers.

A retry includes the previous reply and your diagnostic. **Keep diagnostics safe to send.** A blank diagnostic stops correction. Repeated failed answers or repeated feedback stop the loop. Use `retries=0` for a single attempt.

## Read the result

| Decision | What happened |
| --- | --- |
| `verified` | A complete reply passed your validator. Its exact text is in `result.answer`. |
| `no_diagnostic`, `repeated_failure`, `attempt_limit` | The check failed and the correction loop stopped. |
| `incomplete` | The reply was blank, unfinished, refused or requested a tool. The validator did not see it. |
| `context_limit`, `output_limit`, `count_failed` | The budget was exceeded or the counter failed. |
| `send_failed`, `invalid_reply`, `invalid_usage` | The sender failed or supplied inconsistent data. |
| `validator_failed`, `invalid_verdict` | The checker raised an exception or broke its return contract. |

Every other decision leaves **`result.answer` empty (`None`)**. The receipt contains one entry per send, including failed attempts. Missing usage makes the corresponding total unknown. Receipts omit prompts, replies and diagnostics. Your own callbacks control their own logging and network access.

Verification covers exactly what your test checks. Keep validators separate from generated content and never execute a reply as code.
