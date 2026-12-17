# Contributing

1. `pip install -r requirements_test.txt && python -m pytest -q`
2. The test-suite runs without Home Assistant: `tests/conftest.py` stubs the HA modules and contains a scripted
   Xiaomi account simulator (login, captcha, e-mail code, STS, API). Please add a test for every login-flow change.
3. Never log or commit passwords, tokens, verification codes, `serviceToken` or `ssecurity`.
4. Releases: bump `version` in `custom_components/dreame_mc1808/manifest.json` **and** `VERSION` in `const.py`,
   add a section to `CHANGELOG.md`, then push a tag `vX.Y.Z` - the *Release* workflow builds the zip.
