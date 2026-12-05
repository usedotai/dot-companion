# Contributing

Keep changes focused on a user workflow. Explain the problem, resulting behavior and how you checked it. Preserve the dark conversation layout and approval authority. Use direct wording and no em dashes in new UI text or documentation.

## Development setup

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.lock
.venv/bin/python -m pip install --no-deps --no-build-isolation -e .
.venv/bin/dot-companion --home .runtime/dev --port 8744 --open
```

Use separate state and a dedicated test key. Never copy real conversations, tokens or browser profiles into fixtures. Paid integration checks must be intentional and bounded.

## Check a change

```sh
.venv/bin/python -m unittest discover -s tests -v
node --check companion/static/app.js
node --check companion/static/platform.js
node --check companion/static/onboarding.js
node --check companion/static/character.js
node tests/test_markdown_table.cjs
node tests/test_character_gaze.cjs
node tests/test_approval_target.cjs
node tests/test_dialog_lifecycle.cjs
node tests/test_schedule_labels.cjs
.venv/bin/python -m build --no-isolation
.venv/bin/python scripts/check_distribution.py dist
```

Compiled-helper tests are opt-in through `DOT_COMPANION_TEST_NATIVE_HELPER`. They use invalid targets to exercise rejection paths. Live screenshot/input tests require a consenting user and a bounded task. Do not manipulate security prompts automatically.

Verify onboarding, Connections, Advanced, approvals, images, reply threads and a narrow viewport when changing the frontend. A passing build is not a visual or live integration test.

## Review requirements

- Keep original history and migrations backward-compatible. Back up state before schema upgrades.
- Test revoked credentials, cancellation and uncertain outcomes for new integrations.
- Include upstream path, revision, license and purpose for any reused code. Retain required notices.
- Do not bundle extracted app assets or source with unestablished redistribution rights.
- Keep secrets out of errors, fixtures, screenshots and packages.
- Use SECURITY.md for sensitive vulnerability reports.
