# BLE Adv Rules

[![Marketplace Custom](https://img.shields.io/badge/Marketplace-Custom-41BDF5.svg)](https://www.home-assistant.io/integrations/marketplace/)
[![Validate](https://github.com/aikrana/ha-ble-adv-rules/actions/workflows/validate.yml/badge.svg)](https://github.com/aikrana/ha-ble-adv-rules/actions/workflows/validate.yml)
[![License: MIT](https://img.shields.io/github/license/aikrana/ha-ble-adv-rules)](LICENSE)
[![GitHub Release](https://img.shields.io/github/v/release/aikrana/ha-ble-adv-rules)](https://github.com/aikrana/ha-ble-adv-rules/releases)
[![Downloads](https://img.shields.io/github/downloads/aikrana/ha-ble-adv-rules/total)](https://github.com/aikrana/ha-ble-adv-rules/releases)

A Home Assistant custom integration that turns the Bluetooth advertisements of devices Home Assistant has no integration for into events and sensors, using rules you build from the user interface.

> **Disclaimer:** This integration was developed with the assistance of AI tools, primarily for personal use. It is provided as-is, with no warranty of any kind. The author is not responsible for any issues arising from its use. Use at your own risk.

## Table of contents

- [Why this integration?](#why-this-integration)
- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Concepts](#concepts)
- [Pattern reference](#pattern-reference)
- [Templates](#templates)
- [Worked examples](#worked-examples)
- [Investigating a new device](#investigating-a-new-device)
- [Entities](#entities)
- [Automations](#automations)
- [Actions](#actions)
- [Duplicates and timing](#duplicates-and-timing)
- [Known limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [License](#license)

## Why this integration?

Plenty of cheap Bluetooth Low Energy gadgets never connect to anything: a 4-key remote (such as the SONOFF RC14), a thermometer, a button, a beacon. They simply shout a short packet — an *advertisement* — a few times per second, and the information is in the bytes of that packet. If Home Assistant has no integration for the device, you are left with writing a custom component or an ESPHome lambda just to find out which byte means "key 2 was pressed".

This integration lets you do that from the UI:

1. **Look** at what the device sends (a scan, a capture, a live "Last advertisement" sensor).
2. **Describe** the bytes you care about with a hex pattern, an optional mask and, when needed, a small template.
3. **Get** an `event` entity for button presses and `sensor` entities for values such as temperature or battery.

Nothing connects to the device and nothing is pushed to it; the integration only listens.

## Features

- **Device discovery** — a short scan lists the devices Home Assistant hears, ordered by how many *different* payloads each one sent, so the device you are pressing buttons on floats to the top.
- **Recognize a device by address, by fingerprint, or both** — a fingerprint is a pattern over the advertisement bytes, useful for devices that rotate their MAC address.
- **Event rules** — a matching advertisement fires an event on the device's event entity (one event type per rule).
- **Sensor rules** — read a number from the bytes (offset, length 1–8, little/big endian, signed, scale, add, precision) or compute the value with a template. Unit, device class, state class and an expiry time are supported.
- **Flexible matching** — hex patterns with wildcard digits, bit masks, three match modes (starts with / contains / equals), byte offsets, and optional Jinja templates with bitwise filters for obfuscated payloads.
- **Listen first, then write the rule** — rule setup can listen to the device while you press its buttons, show the captured payloads under a byte-offset ruler, suggest a pattern, and preview which captured payloads your rule would match.
- **Capture action** — `ble_adv_rules.capture` returns what was heard in a few seconds, as data you can read in Developer tools.
- **Duplicate suppression** — repeated packets of one press (and the same press heard by several Bluetooth proxies) fire once.
- **Diagnostics** — a disabled-by-default "Last advertisement" sensor and a diagnostics download with the last 20 packets (device and scanner addresses redacted).
- **English and Spanish** translations.

## Requirements

- Home Assistant **2026.9.0** or newer.
- A Bluetooth adapter that Home Assistant can use, or an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) in range of the device. A proxy placed near the device extends coverage transparently; local adapters are often weak.
- **Raw advertisement bytes.** The `raw` data source (the whole packet) is available through ESPHome Bluetooth proxies and, in practice, with local adapters on Home Assistant OS. On other setups `raw` may be missing. Then use the `manufacturer:` and `service_data:` sources instead; rules that use `raw` simply never match when there is no raw packet.

## Installation

### Marketplace (recommended)

[![Open your Home Assistant instance and open a repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=aikrana&repository=ha-ble-adv-rules&category=integration)

The badge opens this repository in the Marketplace of your Home Assistant — the one called **HACS** before Home Assistant 2026.11. Download it there and restart Home Assistant. To add it by hand instead:

1. Open Home Assistant Marketplace → ⋮ → **Custom repositories**.
2. Add `https://github.com/aikrana/ha-ble-adv-rules` with category **Integration**.
3. Search for **BLE Adv Rules**, download it and restart Home Assistant.

### Manual

1. Download `ble_adv_rules.zip` from the [latest release](https://github.com/aikrana/ha-ble-adv-rules/releases) and unpack it into `config/custom_components/ble_adv_rules/` (or copy the `custom_components/ble_adv_rules/` folder of this repository there).
2. Restart Home Assistant.

## Quick start

1. **Settings → Devices & services → Add integration → BLE Adv Rules.**
2. Choose **Scan for nearby devices**. Set the **Scan duration** (5–60 s), optionally a **Minimum signal strength**, and **press the button or trigger the device while the scan runs**.
3. In **Pick a device**, choose the device. Each entry reads `address · name · N payloads · dBm`. Devices that changed their payload while you pressed things have the highest N.
4. In the **Device** form check the name, the address, and the *Repeat window* (see [Duplicates and timing](#duplicates-and-timing)), then submit. The captured payloads and a suggested pattern are shown in the form's description.
5. On the device page click **Add event rule** (for a button) or **Add sensor rule** (for a value).
6. Choose **Listen to the device**, set the **Listening time**, and press the button on the device while it listens. (Or choose **Enter it manually** if you already know the bytes.)
7. In the rule form fill in the **Name**, **Source**, **Pattern**, **Match mode**, **Offset**, **Mask** and **Template** (the captured payloads and a suggested pattern are listed above the fields). Details are in the [Pattern reference](#pattern-reference).
8. In **Check the rule**, each captured payload is shown with `match` or `no match` (event rules) or with the value the rule extracts (sensor rules). Choose **Save the rule**, or **Edit the rule** to go back.

You can add as many rules as you need to one device, for instance four event rules for a four-key remote, or two sensor rules for temperature and battery.

To change a rule later open its menu on the device page and choose **Reconfigure** (this skips listening and the preview). To change the address, fingerprint, repeat window or event type of the device itself use **Configure → Device settings**. Saving either one reloads the device.

## Concepts

| Term | Meaning |
|------|---------|
| **Device** | One config entry: a Bluetooth device identified by its **address**, by a **fingerprint**, or by both. It owns the rules and entities. |
| **Address** | The Bluetooth MAC address, for example `AA:BB:CC:00:00:01`. |
| **Fingerprint** | A matcher (source, pattern, mode, offset, mask, template) that must match an advertisement for it to belong to the device. With an address, both must hold. Without an address, the fingerprint is how the device is recognized, so it needs a pattern or a template. |
| **Data source** | Which bytes a pattern or offset looks at: `raw`, `manufacturer:<company id>` or `service_data:<uuid>`. |
| **Rule** | A matcher (and, for sensors, a value specification) attached to a device. Every rule that matches an advertisement acts on it. |
| **Event rule** | When it matches, the device's event entity fires the rule's event type. |
| **Sensor rule** | Takes a value from the advertisement and publishes it as a sensor. The matcher is optional: no pattern and no template means every advertisement of the device. |

### Data sources

An advertisement is a list of *AD structures* (length, type, data). Home Assistant decodes the useful ones for you.

| Source | What the bytes are | Where byte 0 is |
|--------|--------------------|-----------------|
| `raw` | The whole advertisement payload, exactly as received. | The first byte of the packet (the length of the first structure). |
| `manufacturer:0x1234` | The manufacturer-specific data of that company id. Decimal ids (`4660`) work as well. | **After** the 2-byte company id. |
| `service_data:181a` | The service data of that UUID. Short (16/32-bit) and full UUIDs are accepted. | **After** the UUID. |

For `manufacturer` and `service_data`, all offsets and patterns count from the first byte *after* the company id or UUID. Example: a packet carries `ff 34 12 01 a2 7f 00` (manufacturer data type, company id `0x1234` stored little-endian, then data). The data of `manufacturer:0x1234` is `01 a2 7f 00`, and its byte 0 is `01`.

Home Assistant merges manufacturer and service data across the packets of a device, and the list of service UUIDs only ever grows. When the raw packet is available the integration decodes that exact latest packet itself, so rules see what was really sent in it; without `raw` they see Home Assistant's merged view.

Whether a source is available is per packet: if a packet has no manufacturer data of that company id, a rule on `manufacturer:` simply does not match it.

## Pattern reference

A pattern is a hex string compared with the bytes of the data source.

| Element | Rule |
|---------|------|
| Digits | `0-9`, `a-f`, case-insensitive, in pairs (whole bytes). |
| Separators | Spaces, colons, hyphens and underscores are ignored: `02 01 02`, `02:01:02` and `020102` are the same. |
| Wildcard digit | `?` stands for any single hex digit. `10??` matches `10` followed by any byte; `1?` matches any byte whose high digit is 1. |
| Mask | Optional hex string of **the same length as the pattern**. Only the bits set to 1 in the mask are compared. Wildcard digits already count as zero mask bits. |
| Offset | Number of bytes to skip at the start of the data before comparing (default 0). |

| Match mode | The pattern must... |
|------------|---------------------|
| **Starts with** | match the bytes starting exactly at the offset. |
| **Contains** | appear anywhere from the offset onwards. |
| **Equals** | match all of the data from the offset, with nothing left over. |

An empty pattern matches any data. A sensor rule may leave it empty (every advertisement of the device counts), and so may an event rule or a fingerprint that has a template instead; an event rule with neither is refused. A pattern of `??` accepts any data of at least one byte.

### Counting bytes: the ruler

Rule setup shows captured payloads under a ruler. The numbers on the ruler are byte offsets; each group is 4 bytes. This is the first synthetic packet used in the examples below (`raw`):

```
    0        4        8        12       16       20       24       28
 1  0201021b 05ffffee 1b112233 4455662a a1b2c3d4 5c10674b 76cc013d 541234
```

Byte 0 is `02`. Byte 15 is `2a` (the last byte of the fourth group). Byte 16 is the first of `a1b2c3d4`, so the pattern `a1b2c3d4` matches with **Starts with** at **Offset** `16`, or with **Contains** at any offset up to 16, but not with **Starts with** at offset 0, and **Equals** fails because more bytes follow.

### Masks

A mask selects bits. Take the manufacturer data `01 a2 7f 00` from the example above, where the low digit of byte 1 is the key number and the high digit is something else that varies:

| Pattern | Mask | Matches |
|---------|------|---------|
| `0102` | `ff0f` | byte 0 equal to `01`, and the low 4 bits of byte 1 equal to `2` (so `a2` matches, `a3` does not). |
| `01?2` | — | exactly the same thing, written with a wildcard digit. |
| `80` | `80` | with **Offset** `1`: byte 1 has its top bit set (`a2` does, `22` does not). Use masks for single-bit flags. |

When the unwanted part is a whole digit, a wildcard is easier; use a mask for individual bits.

## Templates

Matchers (event rules, sensor rules and fingerprints) accept an optional template as an *extra condition*; it must give true. A sensor rule can also use a template to compute its value. Templates run only when the pattern has already matched, and are compiled once, not per advertisement.

| Variable | Contents |
|----------|----------|
| `raw` | The whole packet as a list of integers (0–255), or `none` when Home Assistant has no raw packet. |
| `data` | The bytes of the rule's own data source, as a list of integers (the same bytes the pattern was compared with); `none` for a sensor value template when the rule has no matcher. |
| `hex` | The raw packet as lower-case hex text, or an empty string without `raw`. |
| `manufacturer` | A mapping from company id (an **integer**, `0x1234` is `4660`) to the list of data bytes after the id. |
| `service_data` | A mapping from the full lower-case 128-bit UUID (for example `0000181a-0000-1000-8000-00805f9b34fb`) to the list of data bytes after the UUID. |
| `service_uuids` | List of the full UUIDs the device advertises. |
| `name` | The advertised local name, or `none`. |
| `address` | The device address, upper case. |
| `rssi` | Signal strength in dBm, or `none`. |
| `source` | Where Home Assistant received it (the adapter or proxy). |

Tips:

- **Guard index access.** `raw[20]` on a shorter packet is an error. Check the length first: `raw is not none and raw | count > 22 and …`. (When the rule's source is `raw` and the pattern matched, `raw` is known to exist, so `raw | count > 22` is enough.)
- **Use decimal numbers.** Recent Jinja accepts `0x3b` literals, but that is undocumented, so write `59` and keep the hex in a comment: `{# 0x3b #}`.
- **Bitwise filters:** `bitwise_and`, `bitwise_or` and `bitwise_xor`, for example `raw[20] | bitwise_xor(raw[22])`. They need integers.
- **Truthiness.** A condition template counts as true for the words `true`, `yes`, `on`, `1` and `enable`, or for any finite non-zero number (`64`, `2.5`, `-1`). Everything else is false, including `0`, `0.0`, `nan`, `inf` and empty text.
- **Errors skip the rule.** A template that fails (an index out of range, or a variable that does not exist) makes that rule not match for that advertisement, and the error is logged at most once a minute per rule. Templates are rendered strictly, so a misspelled variable is such an error rather than silently empty.
- **Value templates** may return a number, or text for an untyped sensor. Returning `none`, `unknown`, `unavailable` or a boolean leaves the sensor as it was. A sensor with a unit, device class or state class only accepts numbers; other values are dropped with a warning (logged at most once a minute).
- **Fingerprint templates on devices without an address run for every advertisement in range**, from every device nearby. Prefer a pattern there, and keep any template cheap.

## Worked examples

All the values below are synthetic. They were produced by building the packets and running them through the integration's own matching and extraction code, so the offsets are real. The device address is the placeholder `AA:BB:CC:00:00:01`.

### 1. A 4-key remote with an obfuscated payload

A 4-key BLE remote (the SONOFF RC14 behaves like this) sends a 31-byte packet when a key is pressed. A rolling counter makes every press different, and the bytes that identify the key are scrambled by a per-press XOR key. What does not change is that two of the scrambled bytes, XORed together, always give a fixed code per key. Four presses (keys 1 to 4) look like this:

```
    0        4        8        12       16       20       24       28
 1  0201021b 05ffffee 1b112233 4455662a a1b2c3d4 5c10674b 76cc013d 541234
 2  0201021b 05ffffee 1b112233 4455662b a1b2c3d4 115d2b06 3b814c70 191234
 3  0201021b 05ffffee 1b112233 4455662c a1b2c3d4 7e324769 54ee231f 761234
 4  0201021b 05ffffee 1b112233 4455662d a1b2c3d4 a3ef9bb4 8933fec2 ab1234
```

How to read it (checked against these bytes):

- Byte 15 is a counter: `2a`, `2b`, `2c`, `2d`.
- The bytes from 20 on change completely every press, but `raw[20] XOR raw[22]` is constant per key: `5c ^ 67 = 3b` for key 1, `11 ^ 2b = 3a` for key 2, `7e ^ 47 = 39` for key 3, `a3 ^ 9b = 38` for key 4.
- `capture` and the rule form suggest `0201021b 05ffffee 1b112233 445566?? a1b2c3d4 ???????? ???????? ??1234`: the literal bytes are the same in every press, the `??` bytes change. The stable header `0201021b05ffffee1b` is enough to recognise the remote.

Create the device with the remote's address, then add four event rules named `Key 1` to `Key 4` (event types `key_1` … `key_4`):

| Field | Value |
|-------|-------|
| Name | `Key 1` |
| Source | `raw` |
| Pattern | `0201021b05ffffee1b` |
| Match mode | Starts with |
| Offset | `0` |
| Mask | *(empty)* |
| Template | *(see below)* |

Template for `Key 1`:

```jinja
{# 0x3b #}{{ raw | count > 22 and raw[20] | bitwise_xor(raw[22]) == 59 }}
```

For the other keys only the name and the number change: `58` (`0x3a`) for Key 2, `57` (`0x39`) for Key 3 and `56` (`0x38`) for Key 4. The pattern checks the stable header and the template does the arithmetic the pattern cannot. The `raw | count > 22` guard keeps the template from indexing past the end of a short packet.

### 2. A button identified by a masked manufacturer byte

Some devices put the key number in the low digit of one byte and unrelated bits in the high digit. Suppose the manufacturer data for company id `0x1234` is `01 a2 7f 00` (the packet is `02010607ff341201a27f00`; note the company id is stored little-endian, `34 12`, in the packet but is not part of the data). The key number is the low digit of data byte 1:

| Field | Value |
|-------|-------|
| Name | `Key 2` |
| Source | `manufacturer:0x1234` |
| Pattern | `0102` |
| Match mode | Starts with |
| Offset | `0` |
| Mask | `ff0f` |

This matches `01 a2 7f 00` and `01 02 …`, but not `01 a1 7f 00` (key 1) or `01 a3 7f 00` (key 3). The shorter equivalent is the pattern `01?2` without a mask. This rule works without `raw`, because `manufacturer:` data is available on every setup.

### 3. A thermometer in service data

A thermometer advertises service data for UUID `0x181a`. The data (after the UUID) is a signed 16-bit little-endian temperature in hundredths of a degree followed by a battery percentage byte. The packet `02010606161a18a8085c` carries the data `a8 08 5c`:

- Bytes 0–1: `a8 08` little-endian is `0x08a8` = 2216 → × 0.01 = **22.16 °C**.
- Byte 2: `5c` = 92 → **92 %**.
- A cold reading `da fd 57` gives `0xfdda` = −550 (signed) → **−5.5 °C**, battery 87 %.

Add two sensor rules, leaving the **Pattern** empty (every advertisement of the device updates them):

| Field | Temperature | Battery |
|-------|-------------|---------|
| Name | `Temperature` | `Battery` |
| Value mode | Bytes | Bytes |
| Value source | `service_data:181a` | `service_data:181a` |
| Value offset | `0` | `2` |
| Value length | `2` | `1` |
| Byte order | Little endian | Little endian |
| Signed | on | off |
| Scale | `0.01` | `1` |
| Add | `0` | `0` |
| Precision | `2` | *(empty)* |
| Unit of measurement | `°C` | `%` |
| Device class | Temperature | Battery |
| State class | Measurement | Measurement |
| Expire after | `900` | `900` |

*Expire after* makes the sensor unavailable when no matching advertisement has been heard for 900 s instead of showing a stale reading (repeats of an unchanged packet count as heard). An unchanged value is written to the state machine at most once per 60 s; changes are written at once.

### 4. iBeacon major and minor

An iBeacon is Apple manufacturer data (company id `0x004C`, which is the protocol's real company id) with this layout, counted from the first byte after the company id:

| Bytes | Content |
|-------|---------|
| 0–1 | `02 15` (type and length) |
| 2–17 | Proximity UUID |
| 18–19 | Major (big-endian) |
| 20–21 | Minor (big-endian) |
| 22 | Measured TX power |

A synthetic beacon: `0201061aff4c00021500112233445566778899aabbccddeeff0001002ac5`. The data of `manufacturer:0x004c` is:

```
    0        4        8        12       16       20
 1  02150011 22334455 66778899 aabbccdd eeff0001 002ac5
```

Byte 18 is the first byte of `0001` (major = 1) and byte 20 the first of `002a` (minor = 42). Home Assistant filters Apple manufacturer-only advertisements, except iBeacon-like ones, so beacons get through.

Two sensor rules, both with **Pattern** `0215` (Starts with, Offset 0) so only beacon packets update them:

| Field | Major | Minor |
|-------|-------|-------|
| Name | `Beacon major` | `Beacon minor` |
| Source / Pattern | `manufacturer:0x004c` / `0215` | `manufacturer:0x004c` / `0215` |
| Value source | `manufacturer:0x004c` | `manufacturer:0x004c` |
| Value offset / length | `18` / `2` | `20` / `2` |
| Byte order | Big endian | Big endian |
| State class | *(none)* | *(none)* |

The synthetic beacon gives major `1`, minor `42`. Leave the state class empty: major and minor are identifiers, and *Measurement* would make Home Assistant keep long-term statistics for them. To tell beacons apart by their UUID instead, put the UUID bytes (offsets 2–17) in the device's **fingerprint**, for example a **Starts with** pattern `0215 00112233445566778899aabbccddeeff`, so the device only matches that beacon and the rules above apply to it alone. A fingerprint on the default `raw` source never matches iBeacon data: `0215…` is at offset 0 of the *manufacturer data*, not of the raw packet (which starts with the flags and length bytes). Set the fingerprint's **Source** to `manufacturer:0x004c` (0x004C is Apple's company id, which the iBeacon protocol uses) so the pattern is read from the same bytes as the rules.

### 5. "Any change" single button

A one-button remote whose every press carries a different packet (a counter, say), and that is silent otherwise, needs no pattern analysis at all: any advertisement from it is a press.

| Field | Value |
|-------|-------|
| Name | `Press` |
| Source | `raw` |
| Pattern | `??` |
| Match mode | Starts with |
| Offset | `0` |

`??` matches any packet with at least one byte. The [duplicate filter](#duplicates-and-timing) collapses the repeated copies of one press into a single event, so you get one event per distinct packet. This works as long as the device is quiet when idle. A device that advertises all the time with changing data (a thermometer, a counter) would fire constantly, so give it a real pattern; a beacon with a constant payload fires once; from Home Assistant 2026.10 it fires again after it has been silent for longer than the repeat window, while on 2026.9 it fires again only when Home Assistant re-dispatches it (its data changes, or Home Assistant forgets it). A device that sends *exactly* the same bytes for every press is covered under [Known limitations](#known-limitations).

## Investigating a new device

You have a device and no idea what it sends. Work through this list; each step uses only built-in tools.

1. **Scan.** This works on a fresh install: add the integration and choose **Scan for nearby devices**, pick the device and finish the device form (rules can wait; you can add them later). Press the device's buttons or wake it during the scan. The *Pick a device* list is sorted by how many different payloads each device sent, so a button that sends a new packet per press rises to the top. Entries show `address · name · N payloads · dBm`. Use **Minimum signal strength** (for example `-70`) to hide far-away devices. If nothing is found you get *No Bluetooth devices were heard*; check that the device is advertising and in range.
2. **Capture while you press.** The `capture` action exists once at least one device is configured (it is registered when the integration loads, so it is not available on a fresh install until step 1 is done). Then run the `ble_adv_rules.capture` action with the device address and `changed_only: true` (see [Actions](#actions)) while you press one key at a time, then repeat for each key. Compare the payloads: bytes that never change are good pattern material, bytes that change with every press are counters or scrambled data, bytes that change *per key* are your signal.
3. **Use the suggested pattern.** The capture result (`suggested_pattern`) and the rule form both propose a pattern: literal where every captured packet agrees, `??` where they differ.
4. **Watch live with "Last advertisement".** Once the device exists, enable its diagnostic **Last advertisement** sensor (disabled by default; Settings → Devices & services → the device → the sensor → enable). It shows the newest accepted packet as hex, with attributes for signal, source, the decoded `structures`, which rules matched (`matched`) and when it was received. It is the quickest way to see whether a new rule reacts.
5. **Listen inside the rule flow.** When adding a rule choose **Listen to the device**: it listens for the chosen time, shows each distinct payload under a byte-offset ruler, and the final **Check the rule** step tells you which of them match.
6. **Use Home Assistant's own viewer.** **Settings → Devices & services → Bluetooth** has an advertisement monitor that shows each packet live, including the raw data when available. It is useful to compare with what this integration decodes.
7. **Download diagnostics** from the device (⋮ → **Download diagnostics**) to share the last 20 accepted packets (with `raw` and matched rule names; device and scanner addresses are redacted, though a raw packet or your own patterns and templates can still contain a device address for some formats, and times are given as seconds before the download) when asking for help.

Notes while investigating:

- The integration never changes how the adapter scans. Data that is only sent in *scan responses* is seen only if the adapter scans actively, which is Home Assistant's default for local adapters.
- Rule listening is available only while the device is loaded; otherwise the flow stops with *The device is not loaded, so it cannot be listened to.*
- The "Listen" capture sees the packets that pass the device's address, fingerprint and the duplicate filter. For a device with an address it also adds the packet Home Assistant has cached from the listening window, so a device that always sends the same bytes still shows up on versions that do not deliver identical repeats.

## Entities

Each device creates:

| Entity | When | Details |
|--------|------|---------|
| `event.<device name>` | The device has at least one event rule | One event type per event rule. Device class chosen in **Event type**: *Button press*, *Generic event* or *Motion*. |
| `sensor.<device name>_<rule name>` | One per sensor rule | Value, unit, device class and state class from the rule. |
| `sensor.<device name>_last_advertisement` | Always, but **disabled by default** | Diagnostic: the newest accepted packet as hex. |

### Event entity

A rule's **event type** is the rule name lower-cased with non-alphanumerics replaced by `_` (`Key 1` becomes `key_1`). It is fixed when the rule is created: renaming the rule later changes only its title, never the event type your automations use. Two rule names that give the same event type are refused (*Another event rule of this device already has this name*). Names in non-Latin scripts reduce to the placeholder `event`, so give rules names with Latin letters.

Every event carries these attributes:

| Attribute | Content |
|-----------|---------|
| `event_type` | The rule's event type (`key_1`, …). |
| `rule` | The rule's title. |
| `address` | The device address. |
| `rssi` | Signal strength in dBm. |
| `source` | The adapter or proxy that received the packet. |
| `data` | Hex of the bytes of the rule's data source (grouped in 4-byte blocks), or `null`. |
| `raw` | Hex of the whole packet, or `null` when there is no raw packet. |

When several rules match one advertisement, each fires its own event.

### Sensors

A sensor rule with a matcher updates only for advertisements that match it. If the value cannot be read (the data is too short, a template gives nothing) the sensor is left alone. With *Expire after* set, a sensor turns unavailable when no advertisement matching its rule has been heard for that many seconds; `0` keeps the last value. Repeated identical packets count as heard, so a thermometer that keeps sending the same reading stays available. For devices with an address this also holds on Home Assistant versions that only deliver changed data (before 2026.10): the integration asks Home Assistant when the device was last heard, and every 30 s it looks at the packet Home Assistant has cached. A sensor that expired comes back by itself when the same bytes are heard again, with the value it had. A device recognized only by its fingerprint (no address) is limited there: on every version a sensor can expire even though the device keeps repeating the same bytes.

After a reload or restart a sensor starts from the device's last advertisement that Home Assistant remembers (if it is not older than *Expire after*). After a full restart that remembered packet usually has no `raw` bytes, so rules on `manufacturer:` or `service_data:` start with a value at once, while rules on the default `raw` source get theirs from the first live packet: immediately from Home Assistant 2026.10, and within about 30 s of a live packet reaching Home Assistant's cache before that, even if the payload never changes. A remembered packet from a local adapter is stamped with the restart time by Home Assistant, so it counts as fresh for *Expire after*; remote scanners keep the real time. Devices recognized only by a fingerprint start empty until their next changed packet.

### Last advertisement

State: the latest packet as hex (the raw packet, else the first manufacturer or service data), cut at 255 characters. Attributes: `rssi`, `source`, `address`, `name`, `structures` (list of `{type, data}`), `matched` (titles of the rules it matched) and `received`. The bulky attributes (`structures`, `matched`, `received`, `rssi` and `source`) are not stored in the recorder history. After a reload or restart it starts from the last advertisement Home Assistant remembers (`matched` then lists only sensor rules; event rules never fire for it) and `received` shows when that packet was heard, not when the integration started. Packets picked up by the 30 s re-check before Home Assistant 2026.10 are processed like this startup seed (sensors only), so `matched` may omit event rules for them. Home Assistant stamps entries it restores from a local adapter with the restart time, so after a restart `received` shows that time for them (and the expiry check passes); remote scanners keep the real time.

## Automations

An event rule gives you an event entity; automate on it with Home Assistant's built-in **Event received** trigger, which fires only for a real event of the type you choose:

```yaml
automation:
  - alias: "Remote key 1 toggles the lamp"
    triggers:
      - trigger: event.received
        target:
          entity_id: event.living_room_remote
        options:
          event_type: [key_1]
    actions:
      - action: light.toggle
        target:
          entity_id: light.lamp
```

In the automation editor choose **Event received**, then the event entity and the event type(s) (`key_1`, …).

A **state trigger** also works, but an event entity restores its last event after a reload or restart and goes through `unavailable`, so a plain state trigger fires on every reload. Exclude that with `not_from` (the first event ever comes from `unknown`, so keep that one):

```yaml
triggers:
  - trigger: state
    entity_id: event.living_room_remote
    not_from: unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type == 'key_1' }}"
```

To use something the rule saw, read the attributes:

```yaml
actions:
  - action: persistent_notification.create
    data:
      title: "Remote"
      message: >
        {{ trigger.to_state.attributes.rule }} pressed
        (signal {{ trigger.to_state.attributes.rssi }} dBm,
        heard by {{ trigger.to_state.attributes.source }})
```

Sensors are ordinary sensors: use numeric state triggers, history and statistics as usual.

## Actions

### `ble_adv_rules.capture`

Listens to Bluetooth advertisements for a few seconds and returns what it heard: devices, signal strength and distinct payloads. Use it to find the bytes to build a rule from. Run it from **Developer tools → Actions** (the response is shown there) or from a script that uses the response. The action is registered when the integration loads, which happens when you configure the first device; before that it does not exist.

| Field | Default | Meaning |
|-------|---------|---------|
| `duration` | `10` | Seconds to listen, 1 to 120. The capture is bounded by this time. |
| `address` | *(all devices)* | Only capture this Bluetooth address. |
| `min_rssi` | *(none)* | Ignore advertisements weaker than this, in dBm (`-127` to `0`). |
| `changed_only` | `false` | Keep only devices that sent at least two different payloads during the capture. Devices that always send the same bytes are left out. |
| `max_devices` | `20` | Most devices in the result (1 to 100). |
| `max_payloads` | `10` | Most distinct payloads kept per device (1 to 50). |

```yaml
action: ble_adv_rules.capture
data:
  duration: 10
  address: "AA:BB:CC:00:00:01"
  changed_only: true
```

With an `address` on Home Assistant 2026.10 or newer, the capture uses the per-packet callback and also counts byte-identical repeats (one copy per scanner that hears it), so `adverts` can be larger than `distinct`. Without an `address`, or on older versions, only changed advertisements reach the capture, so repeats of an unchanged packet are not counted and `adverts` is closer to `distinct`. At the end of the listening time the capture (and the device scan) also adds what Home Assistant heard but did not deliver because the data never changed: devices not seen yet and payloads not seen yet, each counted once, so a device that always repeats the same bytes still shows up. The response below is synthetic: four key presses, one of them heard twice.

```json
{
  "duration": 10.0,
  "devices": [
    {
      "address": "AA:BB:CC:00:00:01",
      "name": null,
      "adverts": 5,
      "distinct": 4,
      "rssi_max": -59,
      "sources": ["AA:AA:AA:00:00:01"],
      "suggested_pattern": "0201021b 05ffffee 1b112233 445566?? a1b2c3d4 ???????? ???????? ??1234",
      "payloads": [
        {
          "t": 3.1,
          "rssi": -62,
          "source": "AA:AA:AA:00:00:01",
          "raw": "0201021b05ffffee1b1122334455662aa1b2c3d45c10674b76cc013d541234",
          "manufacturer": {},
          "service_data": {}
        },
        {
          "t": 5.1,
          "rssi": -61,
          "source": "AA:AA:AA:00:00:01",
          "raw": "0201021b05ffffee1b1122334455662ba1b2c3d4115d2b063b814c70191234",
          "manufacturer": {},
          "service_data": {}
        }
      ]
    }
  ]
}
```

Per device: `adverts` is how many packets were heard, `distinct` how many different payloads, `rssi_max` the strongest signal, `sources` the adapters or proxies that heard it, and `payloads[].t` the seconds since the capture started. Devices are sorted by `distinct` (most first), then by signal. `manufacturer` keys are `0x`-prefixed company ids and `service_data` keys are full UUIDs; both hold hex of the data after the id or UUID, the same bytes a `manufacturer:` or `service_data:` rule sees. `suggested_pattern` is computed from the raw packets and is empty when there are none.

## Duplicates and timing

- **Repeat window.** Many devices send each press several times in a row. A packet is dropped when the same packet (same bytes) was already seen from that device within the window, among the last 16 different packets it remembers. The window is per device and sliding (default **1.0 s**, configurable between 0 and 10 s in the device's **Repeat window**; `0` turns it off). Every repeat refreshes the window, so a device that keeps repeating a packet stays suppressed until it has been quiet for the window length. Because up to 16 packets are remembered, a packet that comes back after a different one is still dropped if it is inside the window.
- **Several scanners.** The filter runs before any rule, so one press heard by two Bluetooth proxies or adapters fires once. This holds when the scanners deliver the same raw bytes; if one of them delivers raw packets and another does not, the two copies have different signatures and can fire twice (see [Known limitations](#known-limitations)).
- **Rolling counters.** A packet that changes on every press (a counter) is never a duplicate, so each press fires. Remotes like the one in [example 1](#1-a-4-key-remote-with-an-obfuscated-payload) work on every supported version.
- **After a restart.** Advertisements that were already in Home Assistant's cache never fire event rules, so a restart or a reload does not replay old presses as new events. For a device with an address, the last remembered advertisement seeds the sensors and the **Last advertisement** sensor. The repeat filter starts from the moment the device is set up, not from when the remembered packet was heard. From Home Assistant 2026.10, the first live packet whose decoded data (manufacturer data, service data and name) equals the remembered packet's is taken for that press repeating and does not fire event rules (sensors still process it); the cost is small: only a press heard within a short window after the device is set up (the longer of the repeat window and 10 s) whose decoded data equals the remembered one is swallowed, and only the very first live packet is compared. Later presses always fire, however identical. Before 2026.10 Home Assistant compares manufacturer data, service data, service UUIDs and name, so an identical remembered press is not delivered again.
- **Sensors.** A sensor value that has not changed is written at most once per 60 s; a changed value is written immediately.

## Known limitations

- **Identical-payload presses before Home Assistant 2026.10.** Home Assistant versions before 2026.10 do not deliver byte-identical repeated advertisements at all: a device that sends exactly the same packet for every press registers only the first press. Before 2026.10 Home Assistant also drops packets whose raw bytes changed only outside the manufacturer data, service data, service UUIDs and name (for example in the flags, the TX power or unknown AD types). From 2026.10 the integration uses the per-packet callback (for devices with an address), which delivers every packet, and the repeat window then decides what counts as one press. Devices with a rolling counter work on 2026.9 and later.
- **Re-advertising a press (2026.10 and later).** A device that keeps re-advertising its last press more slowly than the repeat window (at most 10 s) fires again on every re-advertisement, because each one looks like a new press. Raise the device's **Repeat window** towards 10 s to cover it; beyond that, a rolling counter or a different pattern is needed to tell the repeats apart.
- **Fingerprint-only devices.** A device recognized only by its fingerprint (no address) is fed by Home Assistant's change-driven callback on every version, so it never sees byte-identical repeats and has no remembered starting state after a restart. Give such a device an address when it has a stable one.
- **Several scanners with mixed raw support.** "One press heard by several scanners fires once" assumes the scanners deliver the same raw bytes. When some deliver `raw` and others do not, the copies are compared by different fields and may both fire.
- **Raw data availability.** `raw` comes with ESPHome Bluetooth proxies and, in practice, with local adapters on Home Assistant OS; on other setups it may be missing. Rules on the `raw` source then never match; use `manufacturer:` or `service_data:`.
- **Merged data without raw.** Without a raw packet Home Assistant merges manufacturer and service data across packets and only adds service UUIDs, so a rule can see the combination of several packets and cannot tell which packet a byte came from.
- **Apple devices.** Home Assistant itself filters Apple manufacturer-only advertisements (except iBeacon-like ones), so such devices are not seen.
- **Passive registration.** The integration never switches an adapter to active scanning. Data only sent in scan responses needs an adapter that scans actively (the default for local adapters).
- **Range.** Local adapters have a short range. Put an ESPHome Bluetooth proxy near the device.
- **No connections.** The integration only listens; it does not pair with devices and cannot read or write GATT characteristics.
- **Event types are frozen.** Renaming an event rule changes its title but not the event type.
- **Templates on address-less devices** run for every advertisement in range; prefer patterns.

## Troubleshooting

Turn on debug logging for the integration (Developer tools → Actions → `logger.set_level`):

```yaml
action: logger.set_level
data:
  custom_components.ble_adv_rules: debug
```

**The device is never found in the scan:**
- The device must be advertising during the scan; press its button while it runs.
- Check range, or place an ESPHome Bluetooth proxy near it.
- Remove the **Minimum signal strength** filter.

**A rule never fires or the sensor stays empty:**
- Enable the **Last advertisement** sensor and press the button: does the hex change? Does `matched` list your rule?
- Check the source: patterns on `manufacturer:` and `service_data:` count from the byte after the company id or UUID, not from the start of the packet.
- Recount the offset with the ruler shown in the rule form (it starts at 0).
- A rule on `raw` needs raw packets. If the **Last advertisement** state stays empty or the capture shows `"raw": null`, use `manufacturer:` or `service_data:` instead.
- Template rules are skipped when the template fails; look for `Template error in rule …` in the log.
- A rule that cannot be compiled is skipped with `Skipping rule …` in the log.

**Only the first press registers:**
- The device sends the same bytes every time and Home Assistant is older than 2026.10. See [Known limitations](#known-limitations).
- Lower the **Repeat window** if you press faster than it (the default is 1 s).
- Right after a restart or a rule change (from 2026.10), a press within the first seconds (the longer of the repeat window and 10 s) that carries the same data as the remembered last press is taken for that press repeating and ignored once.

**One press fires several events:**
- Raise the **Repeat window**, or check whether several rules match the same packet (each rule fires its own event).
- If the packets differ in a counter or timestamp byte, the repeat filter sees different packets; use a template or a more specific rule so only one of the rules matches.

**The sensor shows `unavailable`:**
- *Expire after* ran out without a matching advertisement being heard. Increase it, or set `0`.

**The sensor does not update, and the log says it ignores a non-numeric value:**
- A sensor with a unit, device class or state class accepts numbers only. Fix the value template, or clear those fields.

**Rule setup says the device is not loaded:**
- Wait until the device finishes loading, or reload it from its menu, then try again.

**An event type looks untranslated in the UI:**
- Event types are user-defined (derived from the rule name, for example `key_1`), so they have no translation and are shown as the stored event type.

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE).

Copyright (c) 2026 BLE Adv Rules Contributors
