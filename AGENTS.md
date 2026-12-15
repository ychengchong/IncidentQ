# Working on IncidentIQ

Read [README.md](README.md), then the relevant [technical specification](TECH_SPEC.md) section. Check the repository before assuming a milestone exists. This file guides coding assistants. Runtime investigator prompts belong in the investigation module.

## Work in small increments

- Start at the first incomplete milestone unless the user requests a particular task. Implement one testable slice and its failure case. Preserve unrelated edits.
- For a fresh checkout, begin with an ElectroCom61 v2 manifest builder and a tiny synthetic test fixture. Inspect the annotation format before choosing a parser. Document any assumptions if the archive is unavailable. Keep synthetic samples out of benchmark scores.
- Keep the current implementation status visible in the README. Add runnable commands after verification. Report missing dependencies and untested paths honestly.
- Keep application code under `src/incidentiq/`. Follow the module map in the specification. Add directories only with working files. Prefer descriptive function names, typed boundaries and small pure functions. Avoid duplicating logic in notebooks, routes and scripts.
- Keep changes local to the relevant module. Do not introduce a second package manager or copy the same dependency list into requirements.txt.

## Development commands

Use CPython 3.12 and uv from the repository root. For a fresh environment run `uv sync --locked --extra vision` for image work or `uv sync --locked --all-extras` for integration work. See [setup](docs/SETUP.md). Avoid dropping installed profiles during a task.

```bash
uv lock --check
uv run --no-sync ruff format --check src tests
uv run --no-sync ruff check src tests
uv run --no-sync mypy src tests
uv run --no-sync pytest -q
```

Run `uv run --no-sync python -m incidentiq.check all` after a full sync. For a vision-only environment substitute `vision` for `all`. The full CI environment is required for checking future modules that import all profiles. Add targeted tests when behaviour changes. For edited dependency constraints, regenerate and review `uv.lock` together with `pyproject.toml`.

## Evidence and boundaries

- Use ElectroCom61 v2 as the only source of benchmark images. Group source photos before cropping or augmentation. Check near duplicates and keep the test set sealed. Class labels identify components only.
- Never expose injected labels or future telemetry to the investigator. Only offline evaluation may join predictions to ground truth. Never use the scenario name as a model feature.
- Keep approval and simulator writes outside LLM tools. Test rejection of stale, unauthorised and duplicate actions. Verify every cited ID against the correct run and cutoff.
- Keep replay unconnected to remote services. Use mocks for paid model calls in tests. Never commit secrets, raw archives, model checkpoints or private labels. No live infrastructure changes belong in this simulator.
- When reporting progress, list changed files, commands actually run, results and the next unresolved risk. Separate measured scores from targets.
