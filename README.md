# LANCUT — WiFi WPA Panel

> This README covers LANCUT (`Aircrack panel.py`). For the defensive AEGIS
> panel (`aegis.py`), see [AEGIS.md](AEGIS.md).

A single-file, clean-themed terminal panel that wraps the **aircrack-ng** suite
(plus optional **hcxtools**, **hashcat**, and **reaver**) into one guided,
**OPSEC-first** workflow: find networks → grab a handshake or PMKID → recover
the key — without ever faking a result.

Pure Python 3, **standard library only — no `pip install` needed**. Everything
is in `Aircrack panel.py`.

> **Authorized use only.** Run this against networks and devices you own or
> have explicit, written permission to test. Deauthentication frames disconnect
> real clients, and capturing/cracking other people's traffic is illegal in
> most places. You are responsible for staying inside your engagement scope.

> **Honesty rule.** LANCUT never fabricates output. Every status, capture,
> crack, and OPSEC indicator reflects something that actually happened on your
> hardware. If the driver refuses a MAC change, if a card can't inject, if a
> handshake isn't crackable — it says so, plainly, instead of pretending.

---

## Quick start (download & run)

```bash
# 1. get it (single file — copy it anywhere)
cp "Aircrack panel.py" lancut.py          # optional: a friendlier name

# 2. install the toolchain (Arch/EndeavourOS/Manjaro — one line)
sudo pacman -S aircrack-ng iw iproute2 hcxtools hcxdumptool hashcat \
               reaver pixiewps bully john kismet

# 3. run it (root = full RF mode; no root = offline mode)
sudo python lancut.py

# prove the whole crack pipeline works, no radio needed:
python lancut.py --selftest
```

Debian/Ubuntu/Kali:

```bash
sudo apt install aircrack-ng iw iproute2 hcxtools hcxdumptool hashcat \
                 reaver pixiewps bully john kismet
```

On start it detects root, the aircrack suite, and your wireless interfaces, puts
the card into monitor mode (**with a spoofed MAC by default**), and restores
everything automatically on exit.

---

## Requirements

**Runtime:** Linux with Python 3.8+. Most RF features need **root**.

**Required** (the RF/capture core):

| Tool | Package (Arch) | Used for |
|------|----------------|----------|
| `iw`, `ip` | `iw`, `iproute2` | interface / monitor-mode control |
| `airodump-ng`, `aireplay-ng`, `aircrack-ng` | `aircrack-ng` | scan, deauth, capture, verify |

**Optional** (unlock extra features — the panel greys out what's missing):

| Tool | Package | Unlocks |
|------|---------|---------|
| `hcxdumptool` | `hcxdumptool` | clientless **PMKID** capture |
| `hcxpcapngtool` | `hcxtools` | convert `.cap` → hashcat `.hc22000`, verify |
| `hashcat` | `hashcat` | GPU cracking + the smart pipeline + **self-test** |
| `wash`, `reaver`, `pixiewps` | `reaver`, `pixiewps` | **WPS / Pixie-Dust** attack |
| `bully` | `bully` | WPS fallback engine |
| `john` | `john` | extra cracking engine |
| `kismet` | `kismet` | *(companion)* fully passive detection + GPS war-driving |

### Recommended hardware

A **monitor-mode + injection-capable** adapter is required for capture/attacks.
Best-supported on mainline Linux:

- **Alfa AWUS036ACM (MT7612U)** — dual-band 2.4/5 GHz, mainline driver, clean
  injection. The easy default.
- **Alfa AWUS036NHA (AR9271)** — 2.4 GHz only, but bulletproof injection.
- **RTL8812AU (AWUS036ACH)** — powerful, needs the out-of-tree `dkms` driver.
- A **second adapter** if you want **Evil Twin** (rogue AP on one card + deauth
  on the other).
- A **directional antenna (Yagi/panel)** reaches farther *quietly* — far better
  OPSEC than cranking TX power.

Use **Card check (`4`)** in the panel (it includes the adapter advisor) to see
exactly what your card can do — real tests, not assumptions.

---

## Running

```bash
sudo python "Aircrack panel.py"        # full RF mode
python  "Aircrack panel.py" --offline  # force offline mode
python  "Aircrack panel.py" --selftest # core-logic + known-answer crack test
```

### Offline mode

Without root, without the aircrack suite, or with `--offline`, LANCUT launches
in **offline mode**: RF actions are disabled, but everything that doesn't need a
radio still works — wordlist forge, crack, convert, verify, results, report, and
wordlists. Handy on any machine for working with captures you already have.

---

## The panel

Drive it however you like — **arrow keys + mouse + letters/numbers** all work at
once (see [Navigation](#navigation)).

**One-Enter flows.** Prompt-heavy actions (like Scan) show the plan built from
your current settings and run on a single **Enter** — press **`e`** to tune
every value by hand instead. Target pickers default to the **best** target
(strongest, with clients, in scope), so Enter takes it. Fast when you want fast,
full control when you want it.

```
RECON     1 Scan networks   4 Card check      i What I need      f Switch adapter
          u Inspect target
ATTACK    z Silent capture★  a Auto-attack     2 Capture         3 Deauth
          5 PMKID            p WPS             e Evil Twin
CRACK     x Smart crack      v Verify          6 Convert         g Forge wordlist
          w Wordlists        r Results         8 Captures
ENGAGE    c Scope            o Report
SYSTEM    n Noise map        j New identity    k Panic★
          ? Help             s Settings        q Quit
```

A context-aware **▶ suggested** line under the menu points you to the next
useful step. **★** marks the max-OPSEC / safety actions. A few keys fold two
modes behind one prompt — nothing was lost, just unified:

- **`z` Silent capture** → *one target* **or** *wide-net harvest* (every AP).
- **`a` Auto-attack** → *one target* **or** *batch* every in-scope AP.
- **`x` Smart crack** → *auto best-first pipeline* **or** *manual wordlists*.
- **`4` Card check** → audit, then optional *adapter advisor*.
- **`?` Help** → every function **plus** the full methodology / kill-chain.

### Recon
- **Scan networks** — live map of nearby APs + associated clients; multi-pass
  sweeps accumulate weak/distant devices (strongest signal kept). With **MAC
  rotation = per-scan**, each sweep rolls a fresh identity first.
- **Card check** — real capability audit (monitor, driver, bands, injection),
  then an optional adapter advisor: what works now and what unlocks the rest.
- **What I need** — an honest requirements board read straight from your real
  card + tools: **what works now**, **what's blocked** (e.g. *injection not
  working on this card right now*), and the **exact adapter or package** that
  unlocks each blocked thing. Works offline too. Never guesses — it's driven by
  the same live model the menu greys out from, so it can't disagree with the
  panel.
- **Switch adapter** — hot-swap radios mid-session, no restart.
- **Inspect target** — full intel + a card-aware recommended attack path. Every
  row in the inspect list now also carries a **recommended attack + confidence**
  (`recommend_attack`): from the AP's real profile — security kind, live clients,
  signal, WPS state — it names the single fastest *viable* attack with a one-line
  why and a 0–100 confidence, colour-graded, so the whole map reads as a target
  profiler at a glance. It's advice/ordering only and never fabricates a result;
  the named attack still runs its own real capture/crack. Auto-attack announces
  the same recommendation for the target it picks before it acts.

### Attack
- **Silent capture ★** — zero-TX passive handshake/PMKID grab; choose one target
  or a **wide-net harvest** across every AP. The AP never sees you.
- **Auto-attack** — one key: capture (PMKID first) → crack; one target or
  **batch** every in-scope AP with clients, strongest-first.
- **Capture / Deauth / PMKID / WPS / Evil Twin** — the full active toolkit, each
  honestly gated by what your card can actually do.
- **Client fingerprinting** — the client picker names each station's vendor and
  device class (Apple / laptop / IoT / randomized-MAC), so you pick the client
  that gives the fastest handshake instead of guessing from a bare MAC.
- **Target memory** — the AP picker flags networks you've **★cracked** or
  **•captured** already this engagement (derived from your captures + results on
  disk, no extra state file), so you never redo a network.
- **Vendor-aware WPS default PINs** — every WPS target is matched to its OUI
  vendor and that family's own default-PIN algorithm (D-Link, ASUS,
  Airocon-Realtek, EasyBox, ComputePIN) is named and **floated to the top** of
  the candidate list, so the single most-likely PIN for that exact router is
  tried first. The **Arcadyan/Vodafone** family, whose algorithm needs the
  device serial (not in the BSSID), gets a passive `wash -j` serial fetch. Every
  PIN is real — checksum-valid computed or documented factory defaults; the
  vendor match only reorders and labels, never drops a candidate. During the
  known-PIN run each attempt shows **which algorithm it came from**
  (`ComputePIN` / `D-Link` / `ASUS` / …) with a **★ on the vendor's own pick**,
  and the passive `wash -j` fetch now also surfaces the target's **model /
  device name** for the report — not just the serial.

### Crack
- **Smart crack** — fast best-first pipeline: **name-derived guesses** (instant:
  the SSID + common digits/years/"wifi", the #1 hit for home WiFi) → profile list
  → profile×rules → quick list → vendor/default-key masks → rockyou-class →
  list×rules. Stops the instant a stage cracks. GPU-aware, vendor-aware, reuses
  hashcat's potfile.
  Pick **manual wordlists** instead if you'd rather drive it yourself.
- **Verify / Convert / Forge / Wordlists / Results / Captures** — the offline
  toolchain; works with no radio.

### Engagement
- **Scope** — lock to authorized ESSIDs/BSSIDs; out-of-scope targets require
  confirmation before any attack. Matching is **exact** (case-insensitive) so an
  allow-list entry can't accidentally authorize a look-alike SSID; use `*`/`?`
  globs (`Corp-*`) or a BSSID / OUI prefix when you want broader coverage.
- **Report** — export a client-ready **HTML** deliverable (clean dark theme, the
  version you actually hand someone) plus `.txt` + CSV. CSV fields are
  **formula-injection-safe** (an attacker-named SSID like `=HYPERLINK(...)` can't
  execute when the client opens it in Excel) and the HTML escapes all
  attacker-controlled text (XSS-safe). Each network carries its passively-
  identified **model / device name** when WPS recon got it.
- **Chain-of-custody log** — every frame-*transmitting* action (deauth, PMKID,
  WPS, mdk4, evil-twin) is recorded to `<workdir>/rf_actions.jsonl` with the real
  target, channel and in-scope flag — proof every on-air action stayed inside the
  ROE. Passive/listen-only work is never logged. Each record is also mirrored to a
  shared cross-panel bus (`~/.local/share/wifi-arsenal/activity.jsonl`) so a
  defensive tool (AEGIS) can score its own detection coverage against what was
  actually sent.
- **Beacon spam pin/hop** — the mdk4 beacon flood offers **[p]in** to one channel
  (for a fixed sniffer) or **[h]op** across every TX channel the card supports
  (2.4 + 5 GHz) via a background interface hopper, so the fakes spray all bands.

### Reliability
- **No-hang guarantee** — every helper command runs under a timeout, so a wedged
  tool (a stuck `aireplay --test`, a driver lockup) can never freeze the panel;
  a missing tool degrades to "no output" instead of crashing.
- **Always restores the card** — monitor mode + spoofed MAC are torn down on
  quit, Ctrl-C *and* on a startup failure (no window where the adapter is left
  in monitor mode).
- **Comma-safe scan parsing** — networks whose SSID contains a comma are parsed
  by airodump's exact ID-length, never truncated or dropped.
- **Always-on capability readout** — the panel header shows, live, exactly what
  your card can do: `card 2.4✓ 5✓ 6✗GHz · mon✓ · inject✓ · AP✓` (✓ yes · ✗ no ·
  ? untested). Every flag comes from a real `iw` probe — nothing assumed — and
  Card Check (`4`) refines injection with a full per-channel test.
- **Built-in self-test** (`--selftest`) — known-answer checks on every core
  function (PIN math + checksums, vendor routing, scan parsing, scope precision,
  deliverable safety) **plus** a real PMKID crack on your engine. One command
  proves the brains and the pipeline, no radio needed.

---

## OPSEC features

LANCUT is built to keep you quiet and hard to attribute — honestly. Nothing here
is theater; each item does a real system action and tells you if it couldn't.

| Feature | What it really does |
|---------|---------------------|
| **Vendor-OUI MAC spoofing** *(default on)* | Spoofs your card to a **real vendor OUI** (Apple/Samsung/Intel/…), so you look like one more phone in the room instead of an obvious `02:..` randomized address a WIDS flags on sight. Low 3 bytes randomized per session; verified it actually took. |
| **New identity (`j`)** | Rolls a **fresh spoofed MAC** on the live interface on demand — breaks linkage between successive activity. |
| **MAC rotation = per-scan** | Automatically re-spoofs before **every scan**, so sweeps can't be tied to one identity. |
| **Panic / kill-switch (`k`) ★** | One key: terminates every running capture/attack tool **by name**, restores your real MAC + managed mode, and exits immediately. Reports exactly what it stopped. |
| **Timing jitter** *(default on)* | Inserts random delays between transmitted bursts so your activity isn't a scriptable, periodic signature. |
| **TX-stealth** | Clamps transmit power **low** (minimum viable reach) — quieter than boosting, and reports the card's actual resulting dBm. |
| **Noise map (`n`)** | Rates every action silent → loud on air, live-aware (card injection + active-probe), plus a **WIDS detectability** note. `silent` truly means it transmits nothing. |
| **Honest OPSEC row** | The header shows your true state: `● MAC spoofed · vendor OUI · Apple`, or a **red `REAL MAC EXPOSED`** that can never be hidden while it's actually true. |

**OPSEC playbook:** prefer **PMKID / Silent capture** (no deauth — deauth floods
are the #1 WIDS trigger) · keep **vendor-OUI MAC** + **jitter** on · use
**TX-stealth** or a directional antenna instead of boosting power · **Scope** your
targets · hit **Panic** when you're done.

---

## Settings

Open with **`s`**. Saved to `~/.config/lancut/settings.json` (reloads next
launch; a reset never touches your interface, workdir, or scan results).

- **Range & reach:** one-knob **Range profile** (stealth / close / balanced /
  far / wardrive), regulatory domain, max-range TX boost, sweep passes, scan
  duration, per-channel dwell, active discovery.
- **Capture & attack:** capture timeout, deauth bursts/round, WPS anti-lock delay.
- **General · OPSEC:** theme, panel layout, layout width, density, targets block,
  OPSEC row, scan band, boot animation, output dir, **randomize MAC**, **MAC
  spoof style** (vendor OUI ↔ `02:..`), **MAC rotation** (off ↔ per-scan),
  **timing jitter**, **TX-stealth**.
- **Navigation:** **mode** (hybrid ↔ classic), **mouse** on/off, **arrow keys**
  on/off.

### Navigation

The main menu is a real interactive deck:

- **↑ ↓** (and the mouse **wheel**) move the highlight; **Enter** runs it.
- **Click** any row to run it (mouse).
- Type a **letter or number** to jump straight to that action — instantly.
- **q** quits; **PgUp/PgDn/Home/End** jump around the list.

It auto-detects a real terminal; over SSH it just works. When output is piped,
redirected, or the terminal can't do raw input, it **falls back to classic typed
keys** automatically — so scripts and headless runs never hang. Turn the whole
thing off (pure typed keys), or disable just mouse or just arrows, in
**Settings → Navigation**.

### Looks — 15 curated themes × 5 layouts

Two independent axes: **color theme** and **panel layout** — mix and match.
**Press `t` to cycle themes and `l` to cycle layouts right on the panel**, live —
no menus. Both pickers group the options and mark a **★ Recommended** set.

**Themes (15):**
- **Pro (muted/modern):** `slate` *(default)* · `nord` · `carbon` · `catppuccin`
  · `gruvbox` · `midnight` · `mono`
- **Neon:** `synthwave` · `outrun` · `cyberpunk`
- **Retro/themed:** `aurora` · `tokyo` · `dracula` · `matrix` · `mrrobot`
  *(ships its own fsociety boot animation)*

**Layouts (5):** `aurora` *(default — flagship, colour-coded, animated)* ·
`console` *(clean mid-detail)* · `classic` *(framed HUD)* · `hairline`
*(frameless, detailed)* · `zen` *(super-minimal)*.

---

## Output files

Captures and reports land in your chosen output directory:

- `*.cap` / `*.pcapng` — captures, named `<essid>_<last3octets>_<timestamp>`
- `*.hc22000` — hashcat-ready hashes
- `forge_*.txt` — generated wordlists
- `report_*.txt`, `report_*_networks.csv`, `report_*_keys.csv` — deliverables

---

## Notes & limits

- **Range** is ultimately bounded by your adapter's receiver — software can
  unlock channels and raise TX power, but it can't make the card hear a signal
  it physically can't.
- **Vendor-OUI spoofing** defeats naive "is this MAC locally-administered?"
  checks; it is not invisibility — a determined WIDS correlates behavior, so
  keep deauth minimal and prefer passive capture.
- **Panic** kills tools *LANCUT knows by name*; a tool you launched by hand
  outside the panel may need a manual stop.
- **Mask attacks** are GPU-only by design; on CPU they're skipped (they'd take
  days).
- The card is always restored to managed mode and networking restarted on exit,
  even on Ctrl-C or Panic.
