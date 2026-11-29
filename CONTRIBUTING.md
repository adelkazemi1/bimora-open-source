# Contributing

Thank you for considering a contribution. This project is young; please open an issue to discuss larger changes
before starting work. New to open source? Start with [Your first contribution](docs/first-contribution.md).

## Ground rules

- Be respectful — see [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- Never commit confidential material: client models, proprietary designs, credentials, personal data.
- Only add test or example files that you created yourself or whose license clearly allows redistribution;
  state the source and license in the pull request.
- Do not overstate capabilities in code or documentation. If something is untested, say so.

## Development setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS / Linux: source .venv/bin/activate
python -m pip install -e ".[dev]"
```

## Checks every pull request must pass

```bash
ruff check src tests scripts
ruff format --check src tests scripts
mypy
python -m pytest --cov=bimora
```

## Requirements for changes

- **Tests:** new behaviour needs tests; bug fixes need a test that fails without the fix. Use deterministic
  fixtures (no network, no clock-dependent output).
- **Types:** public functions are fully typed (`mypy --strict` passes).
- **Documentation:** update the relevant page in `docs/`, the README when user-facing behaviour changes, and
  `CHANGELOG.md` under "Unreleased".
- **Example models:** change `scripts/generate_examples.py`, regenerate with
  `python scripts/generate_examples.py`, and commit the regenerated files (a test checks they match).
- **Dependencies:** new runtime dependencies need a reason, a license compatible with MIT distribution of this
  project, and maintainer agreement.

## Code review

Pull requests are reviewed for correctness, safety with untrusted input (all IFC, BCF, JSON and CSV input is
untrusted), test coverage, documentation and honest claims. Reviewers may ask for changes; please keep pull
requests focused.

## Licensing of contributions

By submitting a contribution you agree that it is licensed under the project's [MIT License](LICENSE) and that
you have the right to submit it.
