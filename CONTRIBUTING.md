# Contributing

fleet-brain is a small protocol with a reference implementation. Changes should keep that split obvious: deterministic code for the rules, Grok only where judgment or compression is the point.

## Setup

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest -q
```

Python 3.10 or newer. CI runs 3.10, 3.11, and 3.12.

## What we will merge

- A tighter rule, with a test that pins the behavior.
- Clearer docs, if they stay shorter than the code they describe.
- A Grok prompt change that reduces tokens or false certainty, covered by a mocked test.

## What we will not merge

- A second source of truth. The vault is Markdown. Do not add a database.
- A command that reads the whole vault "to be helpful."
- A path that writes `DECISIONS.md` without an explicit human attestation.
- Real names, sites, domains, handles, or keys. Examples stay fictional. `.env` stays gitignored.
- A hardcoded model response. Mock the client in tests; do not skip the test.

## Clock

`FLEET_TODAY=YYYY-MM-DD` and `FLEET_CLOCK=HHMM` pin dates so hygiene tests do not rot. Prefer passing `on=` into library calls when you can.

## Grok

`XAI_API_KEY` is read from the environment at call time. Tests must pass with the variable unset. Do not record a live API response in the repo.

Default model is `grok-4.7`. Override with `FLEET_MODEL` if you are comparing models; do not change the default without saying why in the changelog.
