# Contributing

Thanks for helping. Issues and pull requests are welcome, from a translation fix to support for
another gateway.

Have a question? Ask it in [Discussions](https://github.com/lvo12/ha-woonveilig/discussions/categories/q-a).
Everyone who takes part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Reporting a problem

Open an issue with the **Bug report** form. The most useful things to include are the gateway
model and firmware (on its device page in Home Assistant) and the diagnostics file (⋮ menu on the
integration's page → *Download diagnostics*). Never post your gateway password.

## Another gateway model

If your gateway works, or almost works, please open an issue with its model and firmware and the
diagnostics file. Answers from the gateway's web interface help most: the `/action/...` requests
it makes, as shown in your browser's developer tools. Remove names and addresses first.

## Development

Requires Python 3.14.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
# Align packages that the test plugin patches with the Home Assistant release it pins.
pip install -c "$(python -c 'import homeassistant, os; print(os.path.join(os.path.dirname(homeassistant.__file__), "package_constraints.txt"))')" habluetooth bluetooth-auto-recovery
ruff check . && ruff format --check .
python -m pytest --cov
```

The end-to-end test runs the integration and the blueprint in a real Home Assistant container,
against a pretend gateway, on a Docker network without internet. It fails on a failed check, and
on any warning or error that Home Assistant logs about the integration, such as a deprecated call.
CI runs it against the oldest supported release and the current one:

```bash
tests/e2e/run.sh ghcr.io/home-assistant/home-assistant:stable
```

- The tests run against a simulated gateway (`tests/conftest.py`) that answers with anonymised
  responses from a real one (`tests/fixtures/`). Add a fixture when you add support for a new
  answer.
- The client for the gateway is in `api.py` and doesn't depend on Home Assistant.
- Every text the user sees is in `strings.json`, `translations/en.json` and
  `translations/nl.json`. Add new keys to all three.
- CI runs ruff, the tests, Home Assistant's `hassfest` and the Marketplace validation
  (`hacs/action`).
- Keep a pull request to one topic, and write commit messages as `fix: …`, `feat: …`, `docs: …`
  or `ci: …`.
- Dependencies are kept up to date by [Renovate](https://docs.renovatebot.com): one pull request a
  week, merged automatically when all checks pass; security fixes right away.

## Releases

1. Set the new version in `custom_components/woonveilig/manifest.json` and add a section
   `## vX.Y.Z (date)` to [CHANGELOG.md](CHANGELOG.md), in a pull request.
2. After the merge, tag the merge commit and push the tag: `git tag vX.Y.Z && git push origin vX.Y.Z`.

CI checks that the tag matches the manifest, builds `woonveilig.zip` for the Marketplace and HACS,
and creates the GitHub release with the changelog section as its notes. A tag with a suffix, such
as `v1.2.0-beta.1`, becomes a pre-release, which the Marketplace and HACS only offer to users who
ask for pre-releases.
