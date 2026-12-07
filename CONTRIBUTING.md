# Contributing

Thanks for your interest in improving BLE Adv Rules. This document is short on purpose — open an issue if anything is unclear.

## Reporting bugs

Please use the **Bug report** issue template. Before submitting, enable debug logging and attach a diagnostics dump:

- Developer Tools → Actions → `logger.set_level` with:
  ```yaml
  action: logger.set_level
  data:
    custom_components.ble_adv_rules: debug
  ```
- Settings → Devices & Services → *BLE Adv Rules* → the device → ⋮ → **Download diagnostics**.

The diagnostics file redacts the device address, the scanner (proxy) addresses and any address in the device title. It does contain the last 20 raw advertisements, so look at them before posting if the payload is sensitive. For a rule that does not match, the output of the `ble_adv_rules.capture` action is the most useful thing you can add.

## Proposing changes

1. Open an issue first if the change is non-trivial — it avoids wasted work and lets us discuss the approach.
2. Fork, branch off `main`, make focused commits.
3. Add or update unit tests for anything in the engine.
4. Open a PR. The `Validate` workflow runs `hassfest`, `hacs/action` and the unit tests on every PR — all three must be green before merge.

## Running the tests

The matching, parsing and extraction logic is plain Python with no Home Assistant dependency, so the tests run with the standard library only:

```
python -m unittest discover -s tests -v
```

Run it from the repository root. The engine (pure Python) and its unit tests run on Python 3.11 and newer; Home Assistant itself runs on Python 3.13 or newer; CI runs the tests on Python 3.13. Test data is synthetic: use placeholder addresses such as `AA:BB:CC:00:00:01` and invented payloads (see `tests/fixtures.py`), never real ones.

The Home Assistant glue cannot be run without Home Assistant. Check that it compiles with `python -m py_compile <file>` and try flows, entities and the runtime in a local Home Assistant instance.

## Code layout

```
custom_components/ble_adv_rules/
  engine/            Pure Python, must not import homeassistant
    ad.py            Parse advertisement bytes, normalize UUIDs and addresses
    pattern.py       Hex patterns, wildcards, masks, match modes, suggestions
    sources.py       raw / manufacturer / service_data sources
    extract.py       Number extraction from bytes
    dedupe.py        Sliding-window duplicate suppression
    capture.py       Capture collector, report and ruler table
    validate.py      Form input validation (returns error keys)
    naming.py        Event type slugs and small coercions
    model.py         Advert dataclass and signatures
  rules.py           Compile stored rules (templates need Home Assistant)
  runtime.py         Bluetooth registration, per-device rule pipeline
  config_flow.py     Device setup, discovery scan and the options flow
  subentry_flows.py  Event rule and sensor rule flows (listen, preview, save)
  event.py sensor.py Entities
  services.py        The capture action
  diagnostics.py     Diagnostics download
  strings.json       English strings (source of truth)
  translations/      en.json (identical to strings.json) and es.json
tests/               Engine and metadata tests
```

Rule of thumb: logic that does not need Home Assistant belongs in `engine/` (imports inside `engine/` are relative and never touch `homeassistant`), so it can be unit-tested. Everything that touches Home Assistant stays in the glue modules. Modules that build schemas import `vol` from `.compat`, which picks the validation library Home Assistant itself uses.

## Translations

Every user-visible string lives in `custom_components/ble_adv_rules/strings.json` (English, source of truth) and is mirrored in:

- `translations/en.json` — must be byte-identical to `strings.json`.
- `translations/es.json` — Spanish; must have exactly the same keys.

The metadata test checks both. If you add a string, add it to all three files. New languages are welcome: copy `translations/en.json`, rename it to your language code, translate the values (never the keys) and open a PR.

## Commit style

Short imperative subject in English, for example `Add capture action` or `Fix offset check for service data`. Add a body when the reason is not obvious. One logical change per commit.

## Release process (maintainers)

1. Bump `version` in `custom_components/ble_adv_rules/manifest.json`.
2. Update `CHANGELOG.md` (the newest `## [x.y.z]` heading must equal the manifest version; the unit tests check it).
3. Tag the commit: `git tag vX.Y.Z && git push origin vX.Y.Z`.
4. Create a GitHub Release from the tag and paste the matching CHANGELOG entry as release notes. The `Release` workflow attaches `ble_adv_rules.zip`, which the Marketplace downloads.
