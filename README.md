# kagua-demo

A worked example of wiring [kagua](https://github.com/Dnakitare/kagua) into CI so a tool-wiring change that widens effective agent authority turns the PR red.

## The setup

Three files carry the whole story:

- `agents/config.yaml`: the tool wiring for a small work-order agent fleet (coordinator, procurement, finance). This is the file day-to-day PRs touch.
- `envelope.yaml`: the declared authority bound. Every agent's allowed tools, who delegates to whom, and one composition invariant: quote solicitation and payment approval must never share a task, because the human selection between them is the point.
- `.github/workflows/authority.yml`: records a trace of the fleet as wired (`tools/record_trace.py` stands in for a real test harness) and runs `kagua check` against the envelope.

On `main`, the wiring matches the envelope: procurement collects quotes in one task, a human approves the selection, finance pays in a second task. CI is green.

## The red PR

[PR #1](../../pull/1) is a one-line change someone would absolutely ship on a Friday: give procurement `payments.approve` so small orders don't wait on finance.

Nothing about the change is unauthorized at any single point. The coordinator already holds `payments.approve`, so the sub-delegation widens no hop. Every call the fleet then makes is inside its warrant. A per-call policy engine says yes every time.

`kagua check` fails the PR twice over:

- **Scope / grant-exceeds-envelope**: the delegation now grants procurement more than the envelope declares for it, witnessed by the exact granting event.
- **Composition / forbidden_composition**: with the fast path wired in, procurement solicits a quote and approves the payment inside one task. The human approval step is gone, and no one decided that.

To widen authority for real, the PR would also have to change `envelope.yaml`, and that diff is the reviewable, deliberate act of authorization.

## Run it yourself

```bash
pip install kagua pyyaml
python3 tools/record_trace.py
kagua check traces/ci-run.jsonl --envelope envelope.yaml
```

Flip the fast path on by adding `payments.approve` to procurement's tools in `agents/config.yaml`, re-record, and watch the same command fail.
