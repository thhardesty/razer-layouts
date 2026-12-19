# razer-layouts

Per-key lighting layouts for Razer keyboards that expose a **6×16 LED matrix** through
[OpenRazer](https://openrazer.github.io/) — 29 ready-made layouts, a CLI to apply them,
and a small PyQt6 picker with live previews, an animation-speed slider and a tray icon.

Developed against a **Razer Blade 14 (2023)** (`1532:029D`), but everything works on the
matrix rather than on individual keys, so any OpenRazer device reporting a 6×16 matrix
should work unchanged.

![The layout picker](docs/app.png)

## Features

- **29 layouts** — gradients (including seven matched to the hexworld wallpaper colour schemes),
  barcodes, key zones and six animated effects (see the gallery below)
- **Real per-key colour** — writes the whole 6×16 framebuffer at 10 fps, no vendor software
- **Animated effects** that actually look animated: an ember bed with flames rising, a rolling
  swell, falling droplets, Matrix-style digital rain, a spinning bar and a snake
- **Honest previews** — each card renders the same pixels the keyboard gets, at the same frame rate
- **Hover to fast-forward** any preview
- **Speed slider** (5%–300%) that scales previews and hardware together, and is remembered
- **Brightness control** and a *Lights off* button
- **Mouse sync** — a Razer mouse takes the active layout's dominant colour, at the keyboard's
  brightness or its own
- **Closes to the system tray** — the animation keeps running with no window open
- **One instance only** — launching it again raises the running window instead of starting
  a second animator
- **Remembers what was applied** across restarts, and the CLI and GUI share that state

## Requirements

| | |
|---|---|
| OS | Linux (tested on openSUSE Tumbleweed; any distro with OpenRazer works) |
| Hardware | Any Razer device OpenRazer exposes with a 6×16 matrix (Blade 14 2023 tested) |
| Runtime | `openrazer-daemon` running, `python3-openrazer` |
| GUI only | PyQt6 (`python3-pyqt6` / `python3-PyQt6`) |

You must already have OpenRazer installed and working — check with:

```bash
lsusb | grep -i razer          # device present
systemctl --user status openrazer-daemon
```

## Install

### openSUSE (packaged)

```bash
sudo zypper install --allow-unsigned-rpm razer-layouts-1.2-0.noarch.rpm
```

Grab the RPM from [Releases](https://github.com/thhardesty/razer-layouts/releases/latest).
It installs to `/usr/bin` with a menu entry, and declares its dependencies
(`python3-PyQt6`, `python3-openrazer`, `openrazer-daemon`) so zypper treats them as
required rather than orphaned. Rebuild it yourself with `./packaging/build-rpm.sh`
(needs `rpm-build`). Don't also run `install.sh` — that would be a second install.

### Any distro (user install)

```bash
git clone https://github.com/thhardesty/razer-layouts.git
cd razer-layouts
./install.sh
```

That copies both programs into `~/.local/bin`, writes a menu entry
(*Razer Layouts* under Settings), and warns you if a dependency is missing.
Make sure `~/.local/bin` is on your `PATH`.

Or run straight from the checkout, no install:

```bash
./razer_layouts_gui.py                 # the picker
./razer_layouts.py --list              # the CLI
```

## GUI

Click a card to apply it. Cards marked **always animated** start moving the moment you pick
them; the others have an **Animate** switch for the still version.

- **Brightness** — device brightness, 0–100%
- **Speed** — how fast animations run, 5–300% (100% = real time). The setting is saved
- **Hover a card** — plays that preview at 6× so you can see the whole cycle
- **Close the window** — keeps running in the tray; right-click the tray icon for
  *Show window*, *Pause animation* or *Quit*. Left-click restores the window

![Every layout](docs/layouts.png)

`●` = always animated · `○` = animated, on a switch

## CLI

```bash
razer-layouts --list                     # every layout, with a description
razer-layouts --set aurora               # apply a static frame
razer-layouts --set aurora --brightness 80
razer-layouts --animate ocean            # animate until Ctrl-C
razer-layouts --animate fire --speed 0.5 # slower than real time
razer-layouts --animate spin --duration 30
razer-layouts --off                      # lights off
razer-layouts --calibrate                # paint each matrix row a distinct colour
```

`--animate` uses your saved speed setting unless you pass `--speed`.

Because it needs no GUI toolkit, the CLI is the way to run an animation with no session at
all — cron, SSH, or a `systemd --user` unit:

```ini
# ~/.config/systemd/user/razer-ocean.service
[Unit]
Description=Razer keyboard ocean animation
After=graphical-session.target

[Service]
ExecStart=%h/.local/bin/razer-layouts --animate ocean
Restart=on-failure

[Install]
WantedBy=default.target
```

## Mouse sync

A mouse has one or two LEDs, not a 96-cell matrix, so the most it can inherit from a layout
is its colour. Turn on **Sync to layout colour** and the mouse is set to the layout's
dominant hue:

- the frame is bucketed by hue and the heaviest bucket wins, weighted towards saturated,
  bright cells — a plain average turns mud (green + magenta → grey)
- the winner is then lifted to a saturation/value floor, because the honest average of a
  mostly-dark layout (`rain` → `#164477`) reads as mud at logo size; the hue is untouched,
  so it still matches
- it re-evaluates as an animation plays, throttled to ~2 Hz so the mouse breathes with the
  keyboard instead of strobing at 10 fps
- **same brightness** follows the keyboard slider; untick it to give the mouse its own level
- *Lights off* turns the mouse off too

From the CLI:

```bash
razer-layouts --set fire --mouse                # layout + matching mouse colour
razer-layouts --set fire --mouse-brightness 30  # mouse dimmer than the keyboard
razer-layouts --mouse                           # resync to the active layout
razer-layouts --mouse-off                       # mouse lighting off
```

**Polychromatic conflict:** both programs write the same device, so if Polychromatic is
running it will re-apply its own effect over yours. Quit it (or leave the mouse alone in it)
while this app owns the mouse; the app warns you in its status line when it detects
Polychromatic.

## Layouts

| Static (16) | Animated (13) |
|---|---|
| `razer-green` classic #00FF00 | `aurora` diagonal teal → green → violet |
| `night-ops` dark amber, lit function row | `heatmap` blue→red across the columns |
| `deep-sea` navy at top, aqua at bottom | `scanlines` barcode columns of green |
| `keycaps` bright rim, dark interior | `sunset` orange → pink → purple |
| `checker` alternating soft-green cells | `neon-veins` magenta ribs on near-black |
| `gamer` WASD + space + mods, red Esc | `matrix` soft-green churn |
| `homerow` lit home row, white F/J bumps | `wasd-pulse` WASD breathing, rest dim |
| `esc-alert` amber function row, red Esc | `ocean` rolling swell, bright crests |
| `fkeys` F-row split green / blue | `fire` ember bed below, flames rising |
| `alien` navy → teal → cyan → magenta | `rain` droplets falling, fading tails |
| `desert` gold sand → amber → turquoise oasis | `digital-rain` tight falling columns |
| `fall` autumn gold → rust → lake blue | `spin` solid bar sweeping the rim |
| `forest` sunlit cream → forest green → blue water | `snake` trailing green snake |
| `volcanic` ash → scorched brown → lava red | |
| `winter` icy white → steel blue → slate shadows | |
| `winter-variant` deep navy → cobalt → frosted blue | |

The seven wallpaper gradients (`alien`, `desert`, `fall`, `forest`, `volcanic`, `winter`,
`winter-variant`) are static colour schemes matched to the hexworld wallpaper series; the
three winter variant wallpapers share one deep-night-blue palette, so there is one
`winter-variant` layout for them.

## Adding a layout

Layouts are plain functions of `(row, col, t)` returning an `(r, g, b)` tuple, registered in
one dict in `razer_layouts.py`:

```python
def lay_my_idea(r, c, t=0.0):
    return hsv((c / COLS + t * 0.1) % 1.0, 0.9, 0.9)

LAYOUTS = {
    ...
    "my-idea": (lay_my_idea, "one-line description for the card"),
}
```

To animate it in the GUI, add the name to `ANIMATED`. Add it to `ALWAYS_ANIMATED` too if it
only makes sense in motion — that removes the per-card switch and animates it on selection.
Keep `t=0` as a sensible still frame, since that is what `--set` paints.

## How it works

- `razer_layouts.py` is the engine: it owns the layouts, the state file
  (`~/.config/razer-layouts/state.json`) and all device I/O through the OpenRazer D-Bus daemon.
- `razer_layouts_gui.py` imports it (`SourceFileLoader`) so there is exactly one source of
  truth, and paints the same functions into a `QPixmap` for each card.
- A frame is a flat list of 96 `(r, g, b)` triples handed to `setKeyRow`; at 10 fps that is
  ~1 KB/s over D-Bus, which is why no kernel module or `lighting_custom` capability is needed.

Known rough edges on the Blade 14 (2023):

- The device reports `lighting_led_matrix` but **not** `lighting_custom`, so reading `effect`
  back gives a stale value — trust the state file, not the readback.
- Polychromatic's devicemaps for Blade models number columns `1..15` while the OpenRazer
  matrix is `0..15`, and no official row/col → physical-key map is published. That is why the
  layouts are gradients and zones rather than key art; `tools/keymap_from_svg.py` extracts a
  best-effort map from a devicemap SVG if you want to try key-specific effects, and
  `--calibrate` paints the rows so you can verify it.

## Troubleshooting

**The keyboard flickers between two patterns, or a layout you didn't pick keeps coming back.**
That is two copies of the app (or an old install) animating at once — each one writes its own
frame to the same 96 LEDs, so they overwrite each other. Current versions refuse to start a
second copy, but a copy started before you updated still counts:

```bash
ps -eo pid,cmd | grep '[r]azer-layouts-gui'   # list them
pkill -f razer-layouts-gui                    # stop them all, then start one
```

**`--set` reports success but nothing changes.** Another animator is still writing frames;
stop it as above. Static layouts are a single frame, so anything painting continuously wins.

**`effect` reads back as `none` even though the LEDs are lit.** Expected on this device — it
exposes `lighting_led_matrix` without `lighting_custom` (see *How it works*).

## License

**GPL-3.0-or-later** — see [LICENSE](LICENSE). The full text is the standard GNU GPL v3;
the "or later" part is expressed by the `SPDX-License-Identifier` headers in each source file.

Why copyleft rather than permissive: the layouts themselves are just matrices of colour, but
`razer_layouts.py` imports `openrazer.client` in-process, and OpenRazer is
GPL-2.0-or-later. Treating that import as linking a GPL library, the combined work has to be
GPL-compatible — hence GPLv3, which is the version compatible with the dependency.

**What this means in practice:** you're free to reuse these layouts in your own project,
including a KDE plasmoid, as long as that project is GPL-3.0-compatible (GPL-2.0-or-later,
LGPL-2.1-or-later, GPL-3.0, …). It does not permit folding the code into closed-source
software. If you only want the colour functions, they have no dependencies at all and are
easy to copy into anything copyleft-compatible.

Commits before the license change were published under MIT — those copies keep their MIT
terms, as that grant can't be revoked.
