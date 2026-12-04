# Examples

`vault/` is a fictional fleet: projects `pebble-docs` and `kite-status`, agents `quill`, `beacon`, and `ledger`. No real products, sites, or people.

The demo rehearses one day. Offline mode does not call Grok. Drop `--offline` and export `XAI_API_KEY` to let Grok drive the same tools.

```bash
pip install -e .
python examples/demo_day.py --offline
```

The script copies the vault to a temp directory and prints that path. Pass `--vault` to run against a vault you are willing to change.

What the day does:

1. quill reads pebble-docs context, updates STATUS, hands off to beacon.
2. beacon reads context, records a lesson, updates STATUS, hands off to ledger.
3. ledger reads kite-status context, updates STATUS, hands off to quill.

`DECISIONS.md` is not writable from the demo tools. The transcript ends with `decisions: unchanged`.
