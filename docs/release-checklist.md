# Release checklist

## Code and API contract

- [ ] Review each visible UI action against [the API capability matrix](api-capability-matrix.md).
- [ ] Verify endpoint, scope, access-level, and rate-limit details against current Meta documentation.
- [ ] Confirm no non-idempotent write is retried after an ambiguous result.
- [ ] Confirm media URLs, Meta media constraints, and processing-time limits are explained to users.
- [ ] Confirm the README and security notes match the implemented scopes and behavior.

## Security and privacy

- [ ] Run credential-redaction tests and inspect logs for token, authorization-code, or private-content leakage.
- [ ] Verify diagnostics run only after an explicit command and never overwrite an existing file.
- [ ] Inspect a generated diagnostics report before sharing it; redaction is best-effort for free-form text.
- [ ] Verify tokens remain in the OS credential store and are not written to ordinary configuration.
- [ ] Confirm no real credentials or live API writes are used by automated tests.

## Tests and supported platforms

- [ ] Run `python -m pytest`.
- [ ] Run `python -m ruff check .` and `python -m ruff format --check .`.
- [ ] Run `python -m mypy`.
- [ ] Confirm GitHub Actions passes on Windows and Ubuntu with Python 3.11 and 3.13.
- [ ] Manually test a normal terminal resize, a narrow terminal, Ctrl+C, and clean terminal restoration on Windows and Linux.

## Performance and release notes

- [ ] Run `python scripts/benchmark.py` and update [the benchmark report](benchmark.md).
- [ ] Record any unmet benchmark targets and platform-specific limitations.
- [ ] Review [known limitations](known-limitations.md).
- [ ] Review installation, OAuth setup, permission scope, and troubleshooting instructions.
- [ ] Confirm the version and release notes are current.

## Current verification status

Passed locally on Windows with Python 3.13.15: 173 tests, Ruff lint and format checks, mypy, diagnostics CLI smoke test, resize and Ctrl+C UI tests, and the benchmark in [the recorded measurements](benchmark.md).

Still pending: GitHub Actions on Windows/Linux and Python 3.11/3.13, manual native-terminal resize/interruption/terminal-restoration checks on both platforms, and five-minute idle CPU/network observation.
