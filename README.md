# 🌀 Cyclone

**Fan speed, temperature, RGB lighting and AI-game stress tests for your Windows PC — in one file.**

[![Support me on Ko-fi](https://img.shields.io/badge/Support%20me%20on-Ko--fi-FF5E5B?logo=ko-fi&logoColor=white&style=for-the-badge)](https://ko-fi.com/voltbench)

> ## ⚠️ USE AT YOUR OWN RISK
> Cyclone changes **fan speeds** and **RGB lighting** on your hardware, and its game tests run your **CPU and graphics card at full power**.
> It is provided **"AS IS", with NO WARRANTY of any kind**. The authors are **not responsible** for any damage, overheating, data loss, voided warranty or other problems.
> When you first open Cyclone you must tick a box and click **"I agree"** before it will change anything. Read the full [DISCLAIMER](DISCLAIMER.md) first.

![Easy mode](screenshots/easy.png)

## What it does

| | |
|---|---|
| **Fans** | Finds every fan in your PC and shows its RPM. One-tap profiles: **Auto, Quiet, Balanced, Turbo, Max**, plus an extra speed boost slider. |
| **Auto-detect + calibrate** | Tests each fan from full speed down to learn its real RPM range, its slowest safe speed, and which speed sensor belongs to it. |
| **Per-fan control** | Custom temperature curves you drag with the mouse, fixed speed, or automatic. Each fan can follow the CPU, the GPU, or whichever is hotter. |
| **Temperatures** | CPU and GPU temperature, load, power and clock speed, with a 3-minute graph. |
| **AI Games** | Three good-looking stress tests. Swarms of AI drones think on your CPU cores while your graphics card draws a 3D world:<br>**Light – Drone Swarm**, **Medium – Neon City**, **Heavy – Storm Core**. You get a CPU score, a GPU score and the hottest temperatures. |
| **Lighting** | Solid, multi-colour, RGB rainbow, colour cycle, breathe, spin, temperature colours and off. Uses [OpenRGB](https://openrgb.org). |
| **Two looks** | **Easy** (big simple buttons) or **Cool** (full dashboard), in **Dark** or **Light**. |
| **Auto setup** | A setup wizard installs everything it needs on the first run. Run it again any time from Settings. |

## Safety built in
- Nothing is changed until you accept the disclaimer.
- If the CPU or GPU reaches its emergency temperature, every controlled fan goes to **100%**.
- If Cyclone loses temperature readings, crashes or quits, fans go back to **automatic** (BIOS / graphics driver control).
- The CPU fan is never set below 25%. Calibration stops if your PC gets hot.
- Game tests stop on their own if temperatures go too high.

These features help, but **they are not guaranteed**. Watch your temperatures.

## Install

1. Install **Python 3.10 – 3.13** from [python.org](https://www.python.org/downloads/) (tick *Add Python to PATH*).
2. Download **[`Cyclone.pyw`](Cyclone.pyw)**.
3. Double-click it. Allow the Windows admin prompt (it needs admin rights to read sensors and set fans).
4. Read the disclaimer, tick the box, click **I agree**, then follow the setup wizard.

The setup wizard will:
- install Python packages: `psutil`, `pythonnet`, `pystray`, `pillow`, `openrgb-python`
- download [LibreHardwareMonitorLib](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) (sensors) from NuGet
- offer to install the [PawnIO](https://pawnio.eu) driver (needed for CPU temperature and motherboard fans)
- offer to install [OpenRGB](https://openrgb.org) for lighting
- create a desktop shortcut and (optionally) start with Windows

**Updates:** Cyclone checks this GitHub page for new versions (you can turn that off in Settings). When one is out, an **Update now** bar appears. It downloads the new `Cyclone.pyw`, checks its SHA-256 fingerprint against `version.json`, keeps a backup of the old file, and restarts.

Cyclone copies itself to `%LOCALAPPDATA%\Cyclone`. It keeps running in the system tray so your fan settings keep working when the window is closed. Use **Quit** in the tray or in Settings to stop it, and the fans go back to automatic.

**Try it without touching any hardware:** `python Cyclone.pyw --sim` runs a pretend PC.

## Things to know
- **Some PCs lock their fans.** Many prebuilt PCs (HP Victus / OMEN, Dell, Lenovo and others) let only the BIOS control the CPU and case fans. Cyclone can still show their speed, and can usually control the **graphics card** fans. Cyclone tells you when this happens.
- **A 4-pin fan plug controls speed, not colour.** Cooler lights change colour only if the cooler has its own RGB cable (3-pin 5V ARGB or 4-pin 12V RGB) plugged into an RGB header that OpenRGB supports. If the LEDs only run off the fan's power, their colour is fixed.
- Game scores compare runs **on the same PC**. They are not a standard benchmark.

## Screenshots

| | |
|---|---|
| ![Disclaimer](screenshots/agree.png) | ![Dashboard](screenshots/dashboard.png) |
| ![Fans](screenshots/fans.png) | ![Lighting](screenshots/lighting.png) |
| ![Storm Core](screenshots/storm-core.png) | ![Result](screenshots/result.png) |

*Screenshots were taken in demo mode (`--sim`), so the numbers are pretend.*

## Releasing an update (for the maintainer)
1. Change `VERSION` in `src/app.py` and run `python build.py`.
2. Update `version.json`: the new version, short notes, and the SHA-256 of the new `Cyclone.pyw`
   (`python -c "import hashlib;print(hashlib.sha256(open('Cyclone.pyw','rb').read()).hexdigest())"`).
3. Commit both files together.

## Building from source
`Cyclone.pyw` is built from `src/app.py` and `src/ui.html`:

```
pip install pillow
python build.py
```

## Third-party software
Cyclone does not include these. It downloads or installs them only with your setup:
- [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) — MPL-2.0
- [PawnIO](https://pawnio.eu) driver
- [OpenRGB](https://openrgb.org) — GPL-2.0
- [pythonnet](https://github.com/pythonnet/pythonnet), [psutil](https://github.com/giampaolo/psutil), [pystray](https://github.com/moses-palmer/pystray), [Pillow](https://python-pillow.org), [openrgb-python](https://github.com/jath03/openrgb-python)

Cyclone is not affiliated with HP, NVIDIA, Intel, AMD, OpenRGB or LibreHardwareMonitor.

## ☕ Support Cyclone
Cyclone is free. If it helped your PC, you can buy me a coffee on **[Ko-fi](https://ko-fi.com/voltbench)**. It's totally optional, and thank you! There's also a Ko-fi button in the app under **Settings**.

## License
[MIT](LICENSE) — free to use, change and share. **No warranty.** See [DISCLAIMER.md](DISCLAIMER.md).
