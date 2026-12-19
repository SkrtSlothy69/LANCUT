# LANCUT — Install & Dependencies

Everything LANCUT can use, what each piece unlocks, and how to install it on Arch
(this box is a Ryoku/Arch desktop). The panel degrades honestly: a missing tool
greys out only the attacks that need it — nothing is faked. Run the built-in
readiness check any time to see your real status:

```
sudo ./lancut --selftest     # CORE LOGIC + OFFLINE CRACK + ONLINE ATTACK READINESS
# or, inside the panel:  4  (Card Check)   ·   i  (Card Advisor)
```

---

## TL;DR — one install line

Official repos (core/extra) + AUR together. Use an AUR helper (`yay`/`paru`) or
enable the BlackArch repo for the pentest packages that aren't in extra.

```bash
# official repositories
sudo pacman -S --needed aircrack-ng iw iproute2 pixiewps reaver hcxdumptool \
    hcxtools hashcat john dnsmasq hostapd wireshark-cli networkmanager \
    iptables wl-clipboard lm_sensors libnotify openssl gzip coreutils psmisc \
    gpsd wireless-regdb

# AUR / BlackArch (pick your helper)
yay -S bully hostapd-wpe hostapd-mana mdk4 seclists routerkeygen

# AMD GPU cracking telemetry (you have ROCm): rocm-smi-lib
# NVIDIA instead? install `cuda` + the nvidia driver for nvidia-smi
```

X11 instead of Wayland? also `sudo pacman -S xclip xsel` (Wayland uses
`wl-clipboard`, already above).

---

## Required — the core RF + crack stack

Without these the panel refuses to arm (see `REQUIRED`/`preflight` in the code).

| Tool | Package | Enables |
|------|---------|---------|
| `iw` | `iw` | radio control, monitor mode, channel/freq tuning, 6E detection |
| `ip` | `iproute2` | interface management |
| `airodump-ng` `aireplay-ng` `aircrack-ng` `airmon-ng` | `aircrack-ng` | scanning, deauth, handshake capture, WEP IV attack, CPU crack |

## Attack modules — install what you want to run

| Capability | Tool(s) | Package(s) |
|-----------|---------|-----------|
| **WPS** scan / PIN / brute | `wash` `reaver` | `reaver` |
| **WPS** second engine | `bully` | `bully` *(AUR/BlackArch)* |
| **Pixie-Dust** (offline WPS) | `pixiewps` | `pixiewps` |
| **PMKID / clientless capture** | `hcxdumptool` | `hcxdumptool` |
| **Convert + hash tools** | `hcxpcapngtool` `hcxhashtool` `hcxpsktool` | `hcxtools` |
| **GPU crack** (WPA2/WPA3 PSK) | `hashcat` | `hashcat` |
| **CPU crack / rules** | `aircrack-ng` `john` | `aircrack-ng` `john` |
| **Strong deauth / flood** | `mdk4` | `mdk4` *(AUR/BlackArch)* |
| **Evil twin / captive portal** | `hostapd` `dnsmasq` | `hostapd` `dnsmasq` |
| **Enterprise (802.1X) EAP steal** | `hostapd-wpe` | `hostapd-wpe` *(AUR/BlackArch)* |
| **MANA / karma rogue-AP lure** | `hostapd-mana` | `hostapd-mana` *(AUR/BlackArch)* |
| **PMF / 802.11w detection** | `tshark` | `wireshark-cli` |
| **WPA3-SAE online + key verify** | `nmcli` | `networkmanager` |
| **NAT / portal firewalling** | `iptables` | `iptables` (or `iptables-nft`) |

## Support / quality-of-life

| Purpose | Tool | Package |
|---------|------|---------|
| Desktop notifications on a hit | `notify-send` | `libnotify` |
| Copy keys/results to clipboard | `wl-copy` (Wayland) / `xclip` `xsel` (X11) | `wl-clipboard` / `xclip` `xsel` |
| GPU temp + crack telemetry (AMD) | `rocm-smi` | `rocm-smi-lib` |
| GPU temp telemetry (NVIDIA) | `nvidia-smi` | `cuda` + nvidia driver |
| CPU/system temps | `sensors` | `lm_sensors` |
| Decompress `.gz` wordlists | `gunzip` | `gzip` |
| Cert gen for the portal | `openssl` | `openssl` |
| Regulatory DB (channel/TX unlock) | — | `wireless-regdb` |

## Optional extras

| Purpose | Tool | Package |
|---------|------|---------|
| GPS-tagged wardriving (fills the lat/lon columns) | `gpsd` | `gpsd` |
| Extra vendor default-PIN source | `routerkeygen-cli` | `routerkeygen` *(AUR)* |
| Big wordlists (6k+ WiFi lists) | — | `seclists` *(AUR/BlackArch)* |
| Canonical wordlist | `rockyou.txt` | `seclists` / download separately |

LANCUT ships its own per-OUI WPS PIN database (`bin/known_pins.db`) and computes
every vendor default-PIN algorithm itself, so `routerkeygen` is a bonus, not a
requirement.

## Wordlists (crack ammo)

LANCUT auto-discovers lists under `/usr/share/wordlists`, `/usr/share/seclists`,
`~/wordlists`, `~/Downloads`, and its own `wordlists/` folder, then ranks them
best-first for WPA. `seclists` gives you thousands of WiFi lists out of the box.
To add rockyou:

```bash
yay -S seclists          # includes rockyou + WiFi-WPA probable lists
# or drop any list into:  AIRCRACK/LANCUT/wordlists/
```

---

## Hardware

- **Adapter:** an injection-capable monitor-mode card. This box uses an **Alfa
  AWUS036ACM (MediaTek MT7612U)** — dual-band 2.4/5 GHz, driver `mt76x2u` (in the
  mainline kernel, no out-of-tree build). It injects on 2.4 GHz and 5 GHz
  **UNII-1 (ch 36-48)** and **UNII-3 (ch 149-165)**; 5 GHz **DFS (ch 52-144)** is
  receive-only under the US regdomain — LANCUT warns and falls back to passive
  there instead of silently failing.
- **6 GHz (Wi-Fi 6E)** attacks are implemented and auto-enable **only** with a 6E
  card (e.g. Alfa AWUS036AXML / MT7921AU). The ACM is 2.4/5 GHz, so 6 GHz stays
  correctly gated off for it.
- **GPU:** any hashcat-supported GPU. This box cracks on **AMD HIP/ROCm**
  (`rocm-smi-lib`); the panel passes `--backend-ignore-opencl` to use it cleanly.

---

## Current status on this machine (verified 2026-12-06)

Everything required and every attack module is **installed and confirmed** by
`--selftest` (core logic ALL VERIFIED, offline crack PROVEN on the GPU, all online
attack tools present):

```
CORE          iw ip aircrack-ng (airodump/aireplay/airmon) ..... ✓
WPS           wash reaver bully pixiewps ........................ ✓
PMKID/convert hcxdumptool hcxtools(hcxpcapngtool/hash/psk) ...... ✓
CRACK         hashcat (AMD/ROCm) john aircrack-ng ............... ✓
DoS           mdk4 ............................................. ✓   (mdk3 not needed — mdk4 supersedes it)
ROGUE-AP      hostapd dnsmasq hostapd-wpe hostapd-mana .......... ✓
SUPPORT       tshark nmcli iptables notify-send openssl ........ ✓
CLIPBOARD     wl-clipboard (Wayland) ........................... ✓   (xclip/xsel only needed on X11)
GPU TELEM     rocm-smi lm_sensors .............................. ✓   (nvidia-smi N/A — AMD box)
WORDLISTS     6,163 lists found (seclists WiFi-WPA + more) ...... ✓
```

Not installed, and **not needed** for any attack:

- `mdk3` — superseded by `mdk4` (the panel prefers mdk4).
- `xclip` / `xsel` — X11 clipboards; this is a Wayland desktop (`wl-clipboard`).
- `nvidia-smi` — NVIDIA-only; this box is AMD/ROCm.
- `gpsd` — only for optional GPS wardriving (the report's lat/lon columns stay
  blank honestly without it).
- `routerkeygen` — optional bonus PIN source; LANCUT computes PINs itself.

Nothing is missing that blocks an attack or a crack. Re-run `sudo ./lancut
--selftest` after any change to re-verify.
