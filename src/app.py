#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Cyclone - fan speed, temperature, lighting and "AI game" stress tests for your PC.

Double-click Cyclone.pyw on Windows (Python 3.10+). The first run sets itself up:
it copies itself to %LOCALAPPDATA%\\Cyclone, installs the parts it needs, downloads
LibreHardwareMonitor (the sensor library), and opens a setup wizard.

Run with --sim to try it with pretend hardware (works on any OS).

DISCLAIMER: Cyclone is provided "AS IS", without warranty of any kind. It changes fan
speeds and lighting on your hardware and runs stress tests that make your CPU and GPU hot.
You use it entirely at your own risk. The authors are not responsible for any damage,
overheating, data loss, voided warranties or other problems. See LICENSE and DISCLAIMER.md.
"""
import base64
import ctypes
import glob
import hashlib
import io
import json
import math
import os
import platform
import random
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

APP = "Cyclone"
VERSION = "1.1.0"
PORT = 47821
IS_WIN = os.name == "nt"
LHM_VERSION = "0.9.6"
UPDATE_URL = os.environ.get("CYCLONE_UPDATE_URL",
                            "https://raw.githubusercontent.com/h6frfm866w-web/cyclone/main/version.json")
PIP_PACKAGES = ["psutil", "pythonnet", "pystray", "pillow", "openrgb-python"]
SIM = "--sim" in sys.argv

# ---- embedded files (filled in by build.py) ---------------------------------
UI_HTML = r"""__UI_HTML__"""
ICON_PNG_B64 = "__ICON_PNG_B64__"

# ---- paths ------------------------------------------------------------------
if IS_WIN:
    DATA_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), APP)
else:
    DATA_DIR = os.path.join(os.path.expanduser("~"), ".cyclone")
if SIM:
    DATA_DIR = os.path.join(DATA_DIR, "sim")
LIB_DIR = os.path.join(DATA_DIR, "lhm")
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")
TOKEN_PATH = os.path.join(DATA_DIR, "token.txt")
LOG_PATH = os.path.join(DATA_DIR, "cyclone.log")
os.makedirs(DATA_DIR, exist_ok=True)

NO_WINDOW = 0x08000000 if IS_WIN else 0

_log_lock = threading.Lock()
LOG_LINES = []


def log(*a):
    line = time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a)
    with _log_lock:
        LOG_LINES.append(line)
        del LOG_LINES[:-300]
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
    if not IS_WIN or sys.stdout:
        try:
            print(line, flush=True)
        except Exception:
            pass


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


# ============================================================================
# Settings
# ============================================================================
DEFAULT_CURVES = {
    "quiet": [[30, 20], [50, 30], [65, 45], [75, 65], [85, 100]],
    "balanced": [[30, 30], [50, 40], [65, 60], [75, 80], [85, 100]],
    "turbo": [[30, 50], [50, 65], [65, 85], [75, 100], [85, 100]],
}

DEFAULTS = {
    "setup_done": False,
    "agreed": False,                # must click "I agree - use at your own risk" before anything is controlled
    "theme": "dark",
    "ui_mode": "easy",
    "units": "C",
    "profile": "balanced",          # auto | quiet | balanced | turbo | max
    "boost": 0,                     # extra % added to every fan (0-40)
    "curves": DEFAULT_CURVES,
    "fans": {},                     # per-fan settings keyed by fan id
    "limits": {"cpu_crit": 90, "gpu_crit": 85},
    "rgb": {"effect": "rainbow", "colors": ["#00e5ff", "#ff2bd6", "#7c4dff"],
            "brightness": 70, "speed": 5, "led_count": 12,
            "use_openrgb": True, "openrgb_host": "127.0.0.1",
            "openrgb_port": 6742},
    "test": {"seconds": 60},
    "auto_update_check": True,
    "autostart": False,
    "desktop_shortcut": True,
    "history": [],
}


def deep_merge(base, patch):
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            deep_merge(base[k], v)
        else:
            base[k] = v
    return base


class Settings:
    def __init__(self):
        self.lock = threading.RLock()
        self.data = json.loads(json.dumps(DEFAULTS))
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                deep_merge(self.data, json.load(f))
        except FileNotFoundError:
            pass
        except Exception as e:
            log("settings unreadable, using defaults:", e)

    def save(self):
        with self.lock:
            tmp = SETTINGS_PATH + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1)
            os.replace(tmp, SETTINGS_PATH)

    def get(self, k, d=None):
        with self.lock:
            return self.data.get(k, d)

    def patch(self, p):
        with self.lock:
            deep_merge(self.data, p)
            self.save()

    def fan(self, fid):
        with self.lock:
            f = self.data["fans"].setdefault(fid, {})
            f.setdefault("mode", "profile")   # profile | auto | fixed | custom
            f.setdefault("fixed", 60)
            f.setdefault("curve", [list(p) for p in DEFAULT_CURVES["balanced"]])
            return f


S = Settings()


# ============================================================================
# Hardware backends
# ============================================================================
class FanChannel:
    """One fan (or pump) the app knows about."""

    def __init__(self, fid, name, hw_name, kind, rpm_key=None, control=None):
        self.id = fid
        self.name = name
        self.hw_name = hw_name
        self.kind = kind            # cpu | gpu | case | pump
        self.rpm_key = rpm_key      # key into the sensor dict for RPM
        self.control = control      # object with set(pct), default(), min, max, or None
        self.rpm = None
        self.duty = None            # last duty we set (or read)
        self.target = None
        self.software = False       # True when we are driving it

    @property
    def controllable(self):
        return self.control is not None


class LhmControl:
    def __init__(self, sensor, lock):
        self.s = sensor
        self.lock = lock
        try:
            self.min = float(sensor.Control.MinSoftwareValue)
            self.max = float(sensor.Control.MaxSoftwareValue)
        except Exception:
            self.min, self.max = 0.0, 100.0
        if self.max <= self.min:
            self.min, self.max = 0.0, 100.0

    def set(self, pct):
        with self.lock:
            self.s.Control.SetSoftware(float(clamp(pct, self.min, self.max)))

    def default(self):
        with self.lock:
            self.s.Control.SetDefault()

    def read(self):
        try:
            v = self.s.Value
            return None if v is None else float(v)
        except Exception:
            return None


class HardwareBase:
    name = "none"

    def __init__(self):
        self.sensors = {}   # key -> {name,type,value,hw,hwtype}
        self.fans = []      # FanChannel list
        self.lock = threading.RLock()
        self.cpu_name = "CPU"
        self.gpu_name = "GPU"
        self.notes = []

    def update(self):
        pass

    def close(self):
        pass


def _hw_type(h):
    try:
        return str(h.HardwareType)
    except Exception:
        return "?"


class LhmHardware(HardwareBase):
    name = "LibreHardwareMonitor"

    def __init__(self):
        super().__init__()
        import pythonnet  # noqa
        try:
            pythonnet.load("netfx")
        except Exception:
            pass  # already loaded
        import clr  # noqa
        import System
        from System.Reflection import Assembly

        def resolve(sender, args):
            nm = str(args.Name).split(",")[0]
            p = os.path.join(LIB_DIR, nm + ".dll")
            if os.path.exists(p):
                return Assembly.LoadFrom(p)
            return None

        self._resolver = System.ResolveEventHandler(resolve)
        System.AppDomain.CurrentDomain.AssemblyResolve += self._resolver
        clr.AddReference(os.path.join(LIB_DIR, "LibreHardwareMonitorLib.dll"))
        from LibreHardwareMonitor.Hardware import Computer
        c = Computer()
        c.IsCpuEnabled = True
        c.IsGpuEnabled = True
        c.IsMotherboardEnabled = True
        c.IsControllerEnabled = True
        c.Open()
        self.c = c
        self._sensor_objs = {}
        self.update()
        self._build_fans()

    def _walk(self):
        out = []

        def rec(h):
            out.append(h)
            for sh in h.SubHardware:
                rec(sh)
        for h in self.c.Hardware:
            rec(h)
        return out

    def update(self):
        with self.lock:
            sens = {}
            for h in self._walk():
                try:
                    h.Update()
                except Exception:
                    pass
                ht = _hw_type(h)
                for s in h.Sensors:
                    try:
                        key = str(s.Identifier)
                        v = s.Value
                        sens[key] = {"name": str(s.Name), "type": str(s.SensorType),
                                     "value": None if v is None else float(v),
                                     "hw": str(h.Name), "hwtype": ht}
                        self._sensor_objs[key] = s
                    except Exception:
                        pass
            self.sensors = sens
            for h in self._walk():
                ht = _hw_type(h)
                if ht == "Cpu":
                    self.cpu_name = str(h.Name)
                if ht in ("GpuNvidia", "GpuAmd"):
                    self.gpu_name = str(h.Name)
                elif ht == "GpuIntel" and self.gpu_name == "GPU":
                    self.gpu_name = str(h.Name)

    def _build_fans(self):
        fans = []
        for h in self._walk():
            ht = _hw_type(h)
            fan_s, ctl_s = {}, {}
            for s in h.Sensors:
                st = str(s.SensorType)
                if st == "Fan":
                    fan_s[str(s.Name)] = s
                elif st == "Control":
                    try:
                        if s.Control is not None:
                            ctl_s[str(s.Name)] = s
                    except Exception:
                        pass
            names = list(dict.fromkeys(list(fan_s.keys()) + list(ctl_s.keys())))
            for nm in names:
                fs, cs = fan_s.get(nm), ctl_s.get(nm)
                fid = str((cs or fs).Identifier)
                low = nm.lower()
                if ht.startswith("Gpu"):
                    kind = "gpu"
                elif "cpu" in low:
                    kind = "cpu"
                elif "pump" in low or "aio" in low:
                    kind = "pump"
                else:
                    kind = "case"
                ch = FanChannel(fid, nm if not ht.startswith("Gpu") else nm, str(h.Name), kind,
                                rpm_key=str(fs.Identifier) if fs else None,
                                control=LhmControl(cs, self.lock) if cs else None)
                fans.append(ch)
        # Most boards wire CPU_FAN to the first Super I/O channel. Guess it if nothing is named CPU.
        if not any(f.kind == "cpu" for f in fans):
            for f in fans:
                if f.kind == "case" and re.search(r"#\s*1\b", f.name):
                    f.kind = "cpu"
                    f.guess = True
                    break
        self.fans = fans
        if not any(f.kind != "gpu" for f in fans):
            self.notes.append("no_board_fans")

    def close(self):
        try:
            self.c.Close()
        except Exception:
            pass


class NvidiaSmi:
    """Read-only GPU fallback using nvidia-smi (comes with the NVIDIA driver)."""

    def __init__(self):
        self.exe = shutil.which("nvidia-smi")
        if not self.exe and IS_WIN:
            for p in [r"C:\Windows\System32\nvidia-smi.exe",
                      r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"]:
                if os.path.exists(p):
                    self.exe = p
        self.ok = bool(self.exe)

    def read(self):
        if not self.ok:
            return None
        try:
            out = subprocess.run([self.exe, "--query-gpu=name,temperature.gpu,power.draw,fan.speed,"
                                  "utilization.gpu,clocks.gr", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=4, creationflags=NO_WINDOW).stdout
            parts = [p.strip() for p in out.strip().splitlines()[0].split(",")]

            def num(x):
                try:
                    return float(x)
                except Exception:
                    return None
            return {"name": parts[0], "temp": num(parts[1]), "power": num(parts[2]),
                    "fan_pct": num(parts[3]), "load": num(parts[4]), "clock": num(parts[5])}
        except Exception:
            return None


class SimControl:
    def __init__(self, ch, mn=0, mx=100):
        self.ch, self.min, self.max = ch, mn, mx
        self.sw = None

    def set(self, pct):
        self.sw = clamp(pct, self.min, self.max)

    def default(self):
        self.sw = None


class SimHardware(HardwareBase):
    """Pretend PC used for testing and for trying the app without real hardware."""
    name = "Simulator"

    def __init__(self):
        super().__init__()
        self.cpu_name = "Intel Core i5-14400F (sim)"
        self.gpu_name = "NVIDIA GeForce RTX 5050 (sim)"
        self.load_cpu = 4.0
        self.load_gpu = 2.0
        self.t_cpu = 38.0
        self.t_gpu = 36.0
        spec = [("sim/cpufan", "CPU Fan", "Motherboard", "cpu", 2200, 0, 450, 25, True),
                ("sim/gpu/fan1", "GPU Fan 1", self.gpu_name, "gpu", 3200, 30, 0, 0, True),
                ("sim/gpu/fan2", "GPU Fan 2", self.gpu_name, "gpu", 3200, 30, 0, 0, True),
                ("sim/rear", "Fan #2", "Motherboard", "case", 1500, 0, 300, 20, True),
                ("sim/front", "Fan #3", "Motherboard", "case", 1200, 0, 0, 0, False)]
        self.model = {}
        for fid, nm, hw, kind, maxr, mn, stop_rpm, stop_duty, ctl in spec:
            ch = FanChannel(fid, nm, hw, kind, rpm_key=fid + "/rpm")
            if ctl:
                ch.control = SimControl(ch, mn, 100)
            self.model[fid] = {"max": maxr, "stop": stop_duty, "rpm": 800.0}
            self.fans.append(ch)
        self.update()

    def update(self):
        dt = 1.0
        cpu_fan = self._duty("sim/cpufan")
        gpu_fan = (self._duty("sim/gpu/fan1") + self._duty("sim/gpu/fan2")) / 2
        case = self._duty("sim/rear")
        cool_c = 0.6 + 1.4 * cpu_fan / 100 + 0.3 * case / 100
        cool_g = 0.6 + 1.4 * gpu_fan / 100 + 0.2 * case / 100
        tc = 32 + self.load_cpu * 0.62 / cool_c * 1.6
        tg = 30 + self.load_gpu * 0.55 / cool_g * 1.6
        self.t_cpu += (tc - self.t_cpu) * 0.25 * dt + random.uniform(-0.3, 0.3)
        self.t_gpu += (tg - self.t_gpu) * 0.18 * dt + random.uniform(-0.2, 0.2)
        sens = {}
        for ch in self.fans:
            m = self.model[ch.id]
            d = self._duty(ch.id)
            want = 0 if d < m["stop"] else m["max"] * (0.18 + 0.82 * d / 100)
            m["rpm"] += (want - m["rpm"]) * 0.6
            sens[ch.rpm_key] = {"name": ch.name, "type": "Fan", "value": max(0.0, m["rpm"] + random.uniform(-8, 8)),
                                "hw": ch.hw_name, "hwtype": "Sim"}
        cl = clamp(self.load_cpu + random.uniform(-2, 2), 0, 100)
        gl = clamp(self.load_gpu + random.uniform(-2, 2), 0, 100)
        sens["sim/cpu/temp"] = {"name": "CPU Package", "type": "Temperature", "value": self.t_cpu, "hw": self.cpu_name, "hwtype": "Cpu"}
        sens["sim/cpu/power"] = {"name": "CPU Package", "type": "Power", "value": 12 + cl * 1.3, "hw": self.cpu_name, "hwtype": "Cpu"}
        sens["sim/cpu/load"] = {"name": "CPU Total", "type": "Load", "value": cl, "hw": self.cpu_name, "hwtype": "Cpu"}
        sens["sim/cpu/clock"] = {"name": "P-Core #1", "type": "Clock", "value": 2500 + cl * 21, "hw": self.cpu_name, "hwtype": "Cpu"}
        sens["sim/gpu/temp"] = {"name": "GPU Core", "type": "Temperature", "value": self.t_gpu, "hw": self.gpu_name, "hwtype": "GpuNvidia"}
        sens["sim/gpu/power"] = {"name": "GPU Package", "type": "Power", "value": 9 + gl * 1.2, "hw": self.gpu_name, "hwtype": "GpuNvidia"}
        sens["sim/gpu/load"] = {"name": "GPU Core", "type": "Load", "value": gl, "hw": self.gpu_name, "hwtype": "GpuNvidia"}
        sens["sim/gpu/clock"] = {"name": "GPU Core", "type": "Clock", "value": 600 + gl * 20, "hw": self.gpu_name, "hwtype": "GpuNvidia"}
        self.sensors = sens

    def _duty(self, fid):
        ch = next(c for c in self.fans if c.id == fid)
        if ch.control and ch.control.sw is not None:
            return ch.control.sw
        # "BIOS" curve
        t = self.t_gpu if ch.kind == "gpu" else self.t_cpu
        return clamp(25 + (t - 40) * 1.6, 30, 100)


# ============================================================================
# RGB
# ============================================================================
def hex_to_rgb(h):
    h = h.lstrip("#")
    if len(h) != 6:
        return (255, 255, 255)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hsv(h, s=1.0, v=1.0):
    i = int(h * 6) % 6
    f = h * 6 - int(h * 6)
    p, q, t = v * (1 - s), v * (1 - f * s), v * (1 - (1 - f) * s)
    r, g, b = [(v, t, p), (q, v, p), (p, v, t), (p, q, v), (t, p, v), (v, p, q)][i]
    return (int(r * 255), int(g * 255), int(b * 255))


def temp_color(t):
    # blue (cool) -> green -> yellow -> red (hot)
    x = clamp(((t or 40) - 35) / 50.0, 0, 1)
    return hsv(0.62 * (1 - x) if x < 1 else 0.0)


def effect_frame(cfg, n, t, cpu_temp):
    """Colours for n LEDs at time t. Used for OpenRGB and the on-screen preview."""
    eff = cfg["effect"]
    cols = [hex_to_rgb(c) for c in (cfg.get("colors") or ["#ffffff"])] or [(255, 255, 255)]
    br = clamp(cfg.get("brightness", 70), 0, 100) / 100.0
    sp = clamp(cfg.get("speed", 5), 1, 10)
    out = []
    for i in range(n):
        if eff == "off":
            c = (0, 0, 0)
        elif eff == "solid":
            c = cols[0]
        elif eff == "multi":
            c = cols[(i * len(cols)) // max(1, n)]
        elif eff == "rainbow":
            c = hsv((i / max(1, n) + t * sp * 0.05) % 1.0)
        elif eff == "cycle":
            c = hsv((t * sp * 0.03) % 1.0)
        elif eff == "breathe":
            k = (math.sin(t * sp * 0.6) + 1) / 2
            b0 = cols[int(t * sp * 0.6 / (2 * math.pi)) % len(cols)]
            c = tuple(int(x * (0.08 + 0.92 * k)) for x in b0)
        elif eff == "spin":
            pos = (t * sp * 0.8) % n
            d = min(abs(i - pos), n - abs(i - pos))
            k = max(0.0, 1 - d / 2.5)
            c = tuple(int(x * k) for x in cols[0])
        elif eff == "temp":
            c = temp_color(cpu_temp)
        else:
            c = cols[0]
        out.append(tuple(int(x * br) for x in c))
    return out


class RgbManager:
    def __init__(self):
        self.orgb = None
        self.orgb_status = "off"
        self.orgb_devices = []
        self.last_sent = None

    def apply(self):
        cfg = S.get("rgb")
        if cfg.get("use_openrgb"):
            self.connect_openrgb()

    def connect_openrgb(self):
        cfg = S.get("rgb")
        if self.orgb is not None:
            return True
        if SIM:
            self.orgb_status = "connected (sim)"
            self.orgb_devices = [{"name": "Sim RAM RGB", "leds": 10}]
            self.orgb = "sim"
            return True
        try:
            from openrgb import OpenRGBClient
            self.orgb = OpenRGBClient(cfg.get("openrgb_host", "127.0.0.1"), int(cfg.get("openrgb_port", 6742)), APP)
            self.orgb_devices = [{"name": d.name, "leds": len(d.leds)} for d in self.orgb.devices]
            for d in self.orgb.devices:
                try:
                    d.set_mode("direct")
                except Exception:
                    try:
                        d.set_mode("static")
                    except Exception:
                        pass
            self.orgb_status = "connected"
            return True
        except Exception as e:
            self.orgb = None
            self.orgb_status = "not found - open OpenRGB and turn on its SDK Server"
            log("OpenRGB:", e)
            return False

    def run(self):
        """Own thread: ~20 fps for moving effects, one send for still ones."""
        t0 = time.time()
        last_static = None
        while True:
            cfg = S.get("rgb")
            if not cfg.get("use_openrgb") or self.orgb in (None, "sim"):
                last_static = None
                time.sleep(0.5)
                continue
            moving = cfg.get("effect") in ("rainbow", "cycle", "breathe", "spin", "temp")
            key = json.dumps(cfg, sort_keys=True)
            if not moving and key == last_static:
                time.sleep(0.2)
                continue
            try:
                from openrgb.utils import RGBColor
                temp = CORE.metrics.get("cpu_temp") if CORE else None
                for d in self.orgb.devices:
                    fr = effect_frame(cfg, len(d.leds) or 1, time.time() - t0, temp)
                    d.set_colors([RGBColor(*c) for c in fr], fast=True)
                last_static = None if moving else key
            except Exception as e:
                log("OpenRGB lost:", e)
                self.orgb = None
                self.orgb_status = "lost connection - press Find my lights"
            time.sleep(0.05 if moving else 0.2)


RGB = RgbManager()


# ============================================================================
# Core: sensors, fan control, calibration, tests
# ============================================================================
class Core:
    def __init__(self):
        self.hw = HardwareBase()
        self.nvsmi = None
        self.metrics = {}
        self.history = {"t": [], "cpu": [], "gpu": [], "cpu_load": [], "gpu_load": []}
        self.jobs = {}
        self.warnings = []
        self.alive = True
        self.cal_cancel = threading.Event()
        self.calibrating = set()
        self.test = None
        self.last_temp_ok = time.time()
        self.admin = is_admin()
        self.system = system_info()
        self.lhm_error = ""
        self.boot_hw()

    # ---- hardware boot ----
    def boot_hw(self):
        if SIM:
            self.hw = SimHardware()
            return
        if os.path.exists(os.path.join(LIB_DIR, "LibreHardwareMonitorLib.dll")):
            try:
                self.hw = LhmHardware()
                log("LHM ready:", len(self.hw.sensors), "sensors,", len(self.hw.fans), "fans")
                self.lhm_error = ""
            except Exception as e:
                self.lhm_error = "%s: %s" % (type(e).__name__, e)
                log("LHM failed:", traceback.format_exc())
                self.hw = HardwareBase()
        self.nvsmi = NvidiaSmi()

    def all_fans(self):
        fans = list(self.hw.fans)
        return fans

    def fan_by_id(self, fid):
        return next((f for f in self.all_fans() if f.id == fid), None)

    # ---- metrics ----
    def pick(self, hwtypes, stype, names):
        cands = [s for s in self.hw.sensors.values() if s["hwtype"] in hwtypes and s["type"] == stype and s["value"] is not None]
        for nm in names:
            for s in cands:
                if s["name"] == nm:
                    return s["value"]
        return cands[0]["value"] if cands and not names else None

    def read_metrics(self):
        self.hw.update()
        gpu_types = ("GpuNvidia", "GpuAmd")
        if not any(s["hwtype"] in gpu_types for s in self.hw.sensors.values()):
            gpu_types = ("GpuNvidia", "GpuAmd", "GpuIntel")
        m = {
            "cpu_name": self.hw.cpu_name,
            "gpu_name": self.hw.gpu_name,
            "cpu_temp": self.pick(("Cpu",), "Temperature", ["CPU Package", "Core Max", "Core Average", "Core (Tctl/Tdie)", "CPU Cores"]),
            "cpu_power": self.pick(("Cpu",), "Power", ["CPU Package"]),
            "cpu_load": self.pick(("Cpu",), "Load", ["CPU Total"]),
            "gpu_temp": self.pick(gpu_types, "Temperature", ["GPU Core"]),
            "gpu_hotspot": self.pick(gpu_types, "Temperature", ["GPU Hot Spot"]),
            "gpu_power": self.pick(gpu_types, "Power", ["GPU Package", "GPU Power"]),
            "gpu_load": self.pick(gpu_types, "Load", ["GPU Core"]),
            "gpu_clock": self.pick(gpu_types, "Clock", ["GPU Core"]),
        }
        clocks = [s["value"] for s in self.hw.sensors.values() if s["hwtype"] == "Cpu" and s["type"] == "Clock"
                  and s["value"] and "Bus" not in s["name"]]
        m["cpu_clock"] = sum(clocks) / len(clocks) if clocks else None
        # Fallbacks
        if m["cpu_load"] is None or m["cpu_clock"] is None:
            try:
                import psutil
                if m["cpu_load"] is None:
                    m["cpu_load"] = psutil.cpu_percent(interval=None)
                if m["cpu_clock"] is None:
                    fr = psutil.cpu_freq()
                    m["cpu_clock"] = fr.current if fr else None
            except Exception:
                pass
        if m["gpu_temp"] is None and self.nvsmi and self.nvsmi.ok:
            r = self.nvsmi.read()
            if r:
                m.update({"gpu_name": r["name"], "gpu_temp": r["temp"], "gpu_power": r["power"],
                          "gpu_load": r["load"], "gpu_clock": r["clock"]})
                m["gpu_fan_pct"] = r["fan_pct"]
        if m["cpu_name"] == "CPU":
            m["cpu_name"] = self.system.get("cpu") or "CPU"
        for f in self.all_fans():
            rk = S.fan(f.id).get("rpm_key") or f.rpm_key
            s = self.hw.sensors.get(rk) if rk else None
            f.rpm = s["value"] if s else None
            if f.control is not None and hasattr(f.control, "read") and not f.software:
                f.duty = f.control.read()
        self.metrics = m
        h = self.history
        h["t"].append(time.time())
        for k, src in (("cpu", "cpu_temp"), ("gpu", "gpu_temp"), ("cpu_load", "cpu_load"), ("gpu_load", "gpu_load")):
            h[k].append(m.get(src))
        for k in h:
            del h[k][:-180]
        if m["cpu_temp"] is not None or m["gpu_temp"] is not None:
            self.last_temp_ok = time.time()

    # ---- fan control ----
    @staticmethod
    def curve_at(curve, t):
        pts = sorted(curve)
        if t <= pts[0][0]:
            return pts[0][1]
        for (t0, d0), (t1, d1) in zip(pts, pts[1:]):
            if t <= t1:
                return d0 + (d1 - d0) * (t - t0) / max(1e-6, t1 - t0)
        return pts[-1][1]

    def source_temp(self, f, fs):
        src = fs.get("source") or ("gpu" if f.kind == "gpu" else "cpu" if f.kind in ("cpu", "pump") else "max")
        c, g = self.metrics.get("cpu_temp"), self.metrics.get("gpu_temp")
        if src == "cpu":
            return c if c is not None else g
        if src == "gpu":
            return g if g is not None else c
        vals = [v for v in (c, g) if v is not None]
        return max(vals) if vals else None

    def desired_duty(self, f):
        fs = S.fan(f.id)
        mode = fs.get("mode", "profile")
        prof = S.get("profile")
        if mode == "profile":
            if prof == "auto":
                return None
            if prof == "max":
                return 100.0
            curve = S.get("curves").get(prof) or DEFAULT_CURVES["balanced"]
        elif mode == "auto":
            return None
        elif mode == "fixed":
            return float(fs.get("fixed", 60)) + S.get("boost", 0)
        else:
            curve = fs.get("curve") or DEFAULT_CURVES["balanced"]
        t = self.source_temp(f, fs)
        if t is None:
            return None  # no temperature: let the BIOS / driver handle it
        d = self.curve_at(curve, t) + S.get("boost", 0)
        return d

    def control_tick(self):
        if not S.get("agreed"):
            return
        lim = S.get("limits")
        c, g = self.metrics.get("cpu_temp"), self.metrics.get("gpu_temp")
        emergency = (c is not None and c >= lim["cpu_crit"]) or (g is not None and g >= lim["gpu_crit"])
        temps_lost = time.time() - self.last_temp_ok > 10
        for f in self.all_fans():
            if not f.controllable or f.id in self.calibrating:
                continue
            want = self.desired_duty(f)
            if emergency:
                want = 100.0
            if temps_lost and not emergency:
                want = None
            if want is None:
                if f.software:
                    try:
                        f.control.default()
                    except Exception as e:
                        log("default failed", f.name, e)
                    f.software = False
                    f.target = None
                continue
            cal = S.fan(f.id).get("calib") or {}
            floor = float(cal.get("min_safe", 0) or 0)
            if f.kind in ("cpu", "pump"):
                floor = max(floor, 25.0)
            want = clamp(want, max(floor, f.control.min), f.control.max)
            prev = f.target if f.target is not None else (f.duty if f.duty is not None else want)
            # Smooth: speed up fast, slow down gently (no wobbling noise)
            step = want - prev
            nxt = prev + (step if step > 0 else max(step, -4.0)) if not emergency else want
            nxt = round(clamp(nxt, f.control.min, f.control.max), 1)
            if f.target is None or abs(nxt - f.target) >= 0.5 or not f.software:
                try:
                    f.control.set(nxt)
                    f.software = True
                except Exception as e:
                    log("set failed", f.name, e)
            f.target = nxt
            f.duty = nxt

    def restore_all(self):
        for f in self.all_fans():
            if f.controllable and f.software:
                try:
                    f.control.default()
                except Exception:
                    pass
                f.software = False
                f.target = None

    # ---- calibration ----
    def start_calibration(self, ids):
        if "calibrate" in self.jobs and self.jobs["calibrate"].get("running"):
            return False
        fans = [f for f in self.all_fans() if f.controllable and (not ids or f.id in ids)]
        self.cal_cancel.clear()
        job = {"running": True, "progress": 0, "text": "Starting...", "results": {}, "error": ""}
        self.jobs["calibrate"] = job
        threading.Thread(target=self._calibrate, args=(fans, job), daemon=True).start()
        return True

    def _too_hot(self):
        c, g = self.metrics.get("cpu_temp"), self.metrics.get("gpu_temp")
        return (c is not None and c > 85) or (g is not None and g > 82)

    def _settle(self, f, secs, job):
        """Wait until the fan's RPM stops changing. Returns the RPM."""
        t_end = time.time() + secs
        vals = []
        while time.time() < t_end:
            if self.cal_cancel.is_set():
                raise RuntimeError("Cancelled")
            if self._too_hot():
                f.control.set(100)
                raise RuntimeError("Stopped: PC got too hot - fans set back to normal")
            time.sleep(0.5 if SIM else 1.0)
            if SIM:
                self.read_metrics()
            vals.append(f.rpm or 0)
            if len(vals) >= 3 and max(vals[-3:]) - min(vals[-3:]) < max(40, 0.03 * max(vals[-3:])):
                break
        return vals[-1] if vals else 0

    def _rpm_snapshot(self):
        return {k: (v["value"] or 0) for k, v in self.hw.sensors.items() if v["type"] == "Fan"}

    def _calibrate(self, fans, job):
        total = max(1, len(fans))
        try:
            if not fans:
                raise RuntimeError("No fans that this PC lets software control were found.")
            if self._too_hot():
                raise RuntimeError("PC is too hot to calibrate right now. Let it cool down first.")
            for n, f in enumerate(fans):
                self.calibrating.add(f.id)
                base = n / total * 100
                job["text"] = "%s: finding top speed" % f.name
                job["progress"] = base
                f.control.set(f.control.max)
                f.software = True
                f.target = None
                top = self._settle(f, 10, job)
                snap1 = self._rpm_snapshot()
                # Auto-detect which speed sensor belongs to this fan (biggest change wins)
                if True:
                    f.control.set(max(f.control.min, 30))
                    self._settle(f, 8, job)
                    snap2 = self._rpm_snapshot()
                    deltas = {k: abs(snap1.get(k, 0) - snap2.get(k, 0)) for k in snap1}
                    if deltas:
                        best = max(deltas, key=deltas.get)
                        if deltas[best] > 150 and best != (S.fan(f.id).get("rpm_key") or f.rpm_key):
                            log("calibrate: %s speed sensor re-paired to %s" % (f.name, best))
                            S.fan(f.id)["rpm_key"] = best
                            f.rpm_key = best
                    f.control.set(f.control.max)
                    top = max(top, self._settle(f, 8, job))
                if top < 150:
                    job["results"][f.id] = {"ok": False, "why": "No speed signal (fan may have no RPM wire)"}
                    S.fan(f.id)["calib"] = {"ok": False, "when": time.time()}
                    f.control.default()
                    f.software = False
                    self.calibrating.discard(f.id)
                    continue
                points = [[round(f.control.max), round(top)]]
                stop = None
                steps = [d for d in range(90, -1, -10) if d >= f.control.min]
                if f.control.min > 0 and steps[-1] != f.control.min:
                    steps.append(int(f.control.min))
                for i, d in enumerate(steps):
                    job["text"] = "%s: testing %d%%" % (f.name, d)
                    job["progress"] = base + (i + 1) / (len(steps) + 4) * (100 / total)
                    f.control.set(d)
                    r = self._settle(f, 6, job)
                    points.append([d, round(r)])
                    if r < 150:
                        stop = d
                        break
                start = None
                if stop is not None:
                    for d in range(stop + 5, 61, 5):
                        job["text"] = "%s: finding start-up speed (%d%%)" % (f.name, d)
                        f.control.set(d)
                        r = self._settle(f, 6, job)
                        if r >= 150:
                            start = d
                            break
                    start = start or 40
                min_safe = (start + 5) if start is not None else int(f.control.min)
                res = {"ok": True, "max_rpm": round(top), "points": sorted(points),
                       "stop_duty": stop, "start_duty": start, "min_safe": min_safe, "when": time.time()}
                S.fan(f.id)["calib"] = res
                job["results"][f.id] = res
                f.control.default()
                f.software = False
                f.target = None
                self.calibrating.discard(f.id)
            job["text"] = "Done! %d fan%s calibrated." % (len(fans), "" if len(fans) == 1 else "s")
            job["progress"] = 100
        except Exception as e:
            job["error"] = str(e)
            job["text"] = str(e)
            log("calibration:", e)
            for f in fans:
                if f.id in self.calibrating:
                    try:
                        f.control.default()
                    except Exception:
                        pass
                    f.software = False
                    f.target = None
        finally:
            self.calibrating.clear()
            job["running"] = False
            S.save()

    # ---- game tests ----
    def test_start(self, tier):
        self.test = {"tier": tier, "start": time.time(), "samples": [], "fps": [], "cpu_ops": []}
        if SIM:
            self.hw.load_cpu, self.hw.load_gpu = {"light": (22, 30), "medium": (60, 75), "heavy": (98, 99)}.get(tier, (50, 50))
        return True

    def test_sample(self, fps, ops):
        if not self.test:
            return
        m = self.metrics
        self.test["fps"].append(float(fps or 0))
        self.test["cpu_ops"].append(float(ops or 0))
        fans = {f.name: f.rpm for f in self.all_fans()}
        self.test["samples"].append({k: m.get(k) for k in ("cpu_temp", "gpu_temp", "cpu_power", "gpu_power", "cpu_load", "gpu_load", "cpu_clock", "gpu_clock")} | {"fans": fans})

    def test_stop(self, summary):
        t = self.test
        self.test = None
        if SIM:
            self.hw.load_cpu, self.hw.load_gpu = 4.0, 2.0
        if not t:
            return None

        def mx(k):
            v = [s[k] for s in t["samples"] if s.get(k) is not None]
            return round(max(v), 1) if v else None

        def avg(k):
            v = [s[k] for s in t["samples"] if s.get(k) is not None]
            return round(sum(v) / len(v), 1) if v else None
        fps = [x for x in t["fps"] if x > 0]
        fps_s = sorted(fps)
        avg_fps = sum(fps) / len(fps) if fps else 0
        low1 = fps_s[max(0, int(len(fps_s) * 0.05) - 1)] if fps_s else 0
        ops = [x for x in t["cpu_ops"] if x > 0]
        avg_ops = sum(ops) / len(ops) if ops else 0
        work = float(summary.get("gpu_work", 1.0))
        cpu_score = round(avg_ops / 1e6)
        gpu_score = round(avg_fps * work * 10)
        fan_max = {}
        for s in t["samples"]:
            for k, v in (s.get("fans") or {}).items():
                if v is not None:
                    fan_max[k] = max(fan_max.get(k, 0), round(v))

        def verdict(v, warm, hot, crit):
            if v is None:
                return "no sensor"
            return "Cool" if v < warm else "Warm" if v < hot else "Hot" if v < crit else "Too hot"
        cmax, gmax = mx("cpu_temp"), mx("gpu_temp")
        res = {
            "tier": t["tier"], "when": time.strftime("%Y-%m-%d %H:%M"), "seconds": round(time.time() - t["start"]),
            "avg_fps": round(avg_fps, 1), "low_fps": round(low1, 1), "cpu_score": cpu_score, "gpu_score": gpu_score,
            "score": cpu_score + gpu_score,
            "cpu_temp_max": cmax, "cpu_temp_avg": avg("cpu_temp"), "gpu_temp_max": gmax, "gpu_temp_avg": avg("gpu_temp"),
            "cpu_power_max": mx("cpu_power"), "gpu_power_max": mx("gpu_power"),
            "cpu_load_avg": avg("cpu_load"), "gpu_load_avg": avg("gpu_load"),
            "cpu_clock_avg": avg("cpu_clock"), "gpu_clock_avg": avg("gpu_clock"),
            "cpu_verdict": verdict(cmax, 75, 85, 95), "gpu_verdict": verdict(gmax, 70, 80, 87),
            "fans_max": fan_max, "agents": summary.get("agents"), "threads": summary.get("threads"),
            "resolution": summary.get("resolution"), "profile": S.get("profile"),
        }
        hist = S.get("history") or []
        hist.append(res)
        S.patch({"history": hist[-30:]})
        return res

    # ---- main loop ----
    def loop(self):
        while self.alive:
            t = time.time()
            try:
                self.read_metrics()
                self.control_tick()
            except Exception:
                log("loop error:", traceback.format_exc())
            dt = time.time() - t
            time.sleep(max(0.15, (0.35 if SIM else 1.0) - dt))


# ============================================================================
# System helpers (Windows)
# ============================================================================
def is_admin():
    if not IS_WIN:
        return os.geteuid() == 0 if hasattr(os, "geteuid") else False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def system_info():
    info = {"os": platform.platform(), "maker": "", "model": "", "cpu": platform.processor()}
    if IS_WIN:
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS")
            info["maker"] = winreg.QueryValueEx(k, "SystemManufacturer")[0]
            info["model"] = winreg.QueryValueEx(k, "SystemProductName")[0]
            k2 = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            info["cpu"] = winreg.QueryValueEx(k2, "ProcessorNameString")[0].strip()
        except Exception:
            pass
    elif SIM:
        info.update({"maker": "HP", "model": "Victus 15L Gaming Desktop TG02-2xxx (sim)"})
    return info


def pythonw_exe():
    exe = sys.executable
    if IS_WIN:
        d = os.path.dirname(exe)
        w = os.path.join(d, "pythonw.exe")
        if os.path.exists(w):
            return w
    return exe


def python_exe():
    exe = sys.executable
    if IS_WIN and exe.lower().endswith("pythonw.exe"):
        p = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(p):
            return p
    return exe


def installed_script():
    return os.path.join(DATA_DIR, "Cyclone.pyw")


def pawnio_installed():
    if not IS_WIN:
        return SIM
    try:
        import winreg
        for view in (0, winreg.KEY_WOW64_64KEY):
            try:
                winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                               r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\PawnIO", 0, winreg.KEY_READ | view)
                return True
            except OSError:
                pass
    except Exception:
        pass
    return False


def have_module(name):
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


# ---- NuGet download of LibreHardwareMonitorLib + its .NET Framework dependencies ----
FW_PREF = ["net472", "net471", "net47", "net462", "net461", "net46", "net452", "net451", "net45",
           "netstandard2.0", "netstandard1.6", "netstandard1.3", "netstandard1.1", "netstandard1.0"]


def _min_version(v):
    v = v.strip().strip("[]()")
    return v.split(",")[0].strip() if v else v


def _fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": APP + "/" + VERSION})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def download_lhm(job):
    os.makedirs(LIB_DIR, exist_ok=True)
    todo = [("LibreHardwareMonitorLib", LHM_VERSION)]
    seen = set()
    skip = {"microsoft.windows.cswin32", "microsoft.netframework.referenceassemblies"}
    n = 0
    while todo:
        pid, ver = todo.pop(0)
        if pid.lower() in seen or pid.lower() in skip:
            continue
        seen.add(pid.lower())
        n += 1
        job["text"] = "Downloading %s %s" % (pid, ver)
        url = "https://api.nuget.org/v3-flatcontainer/%s/%s/%s.%s.nupkg" % (pid.lower(), ver.lower(), pid.lower(), ver.lower())
        try:
            data = _fetch(url)
        except Exception as e:
            if pid == "LibreHardwareMonitorLib":
                raise
            log("skip dependency", pid, ver, e)
            continue
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        # dependencies for .NET Framework 4.7.2
        nus = [x for x in names if x.endswith(".nuspec") and "/" not in x]
        if nus:
            root = ET.fromstring(z.read(nus[0]))
            groups = [el for el in root.iter() if el.tag.endswith("group")]
            chosen = None
            for g in groups:
                tf = (g.get("targetFramework") or "").lower().replace(".netframework", "net").replace(".", "")
                if tf in ("net472", "net47", "net471", "net462", "net461", "net46", "net45", "net452"):
                    chosen = g
                    break
            if chosen is None:
                for g in groups:
                    if (g.get("targetFramework") or "").lower() in (".netstandard2.0", "netstandard2.0"):
                        chosen = g
                        break
            if chosen is not None:
                for d in chosen:
                    if d.tag.endswith("dependency"):
                        todo.append((d.get("id"), _min_version(d.get("version", ""))))
            elif not groups:
                for d in root.iter():
                    if d.tag.endswith("dependency"):
                        todo.append((d.get("id"), _min_version(d.get("version", ""))))
        libs = {}
        for x in names:
            parts = x.split("/")
            if len(parts) == 3 and parts[0] == "lib":
                libs.setdefault(parts[1].lower(), []).append(x)
        for fw in FW_PREF:
            if fw in libs:
                for x in libs[fw]:
                    if x.lower().endswith(".dll"):
                        with open(os.path.join(LIB_DIR, os.path.basename(x)), "wb") as f:
                            f.write(z.read(x))
                break
    job["text"] = "Sensor library ready (%d packages)" % n
    return True


def make_shortcuts(desktop=True, autostart=False):
    if not IS_WIN:
        return "skipped (not Windows)"
    target = pythonw_exe()
    script = installed_script()
    ico = os.path.join(DATA_DIR, "cyclone.ico")
    msgs = []
    if desktop:
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\\Cyclone.lnk');"
              "$s.TargetPath='%s';$s.Arguments='\"%s\"';$s.WorkingDirectory='%s';$s.IconLocation='%s';$s.Description='Cyclone fan + RGB control';$s.Save()"
              % (target, script, DATA_DIR, ico if os.path.exists(ico) else target))
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                           capture_output=True, text=True, creationflags=NO_WINDOW)
        msgs.append("desktop shortcut " + ("made" if r.returncode == 0 else "failed: " + r.stderr[-200:]))
        # Start menu too
        ps2 = ps.replace("[Environment]::GetFolderPath('Desktop')", "[Environment]::GetFolderPath('Programs')")
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps2],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    if autostart:
        # Task Scheduler runs it with admin rights at log-in, so no UAC box every boot
        r = subprocess.run(["schtasks", "/Create", "/TN", "Cyclone", "/TR", '"%s" "%s" --background' % (target, script),
                            "/SC", "ONLOGON", "/RL", "HIGHEST", "/F"], capture_output=True, text=True, creationflags=NO_WINDOW)
        msgs.append("start with Windows " + ("on" if r.returncode == 0 else "failed: " + (r.stderr or r.stdout)[-200:]))
    else:
        subprocess.run(["schtasks", "/Delete", "/TN", "Cyclone", "/F"], capture_output=True, creationflags=NO_WINDOW)
        msgs.append("start with Windows off")
    return "; ".join(msgs)


def write_icon():
    try:
        png = base64.b64decode(ICON_PNG_B64)
        with open(os.path.join(DATA_DIR, "cyclone.png"), "wb") as f:
            f.write(png)
        # ICO wrapper around the PNG (Vista+ supports PNG-in-ICO)
        hdr = b"\x00\x00\x01\x00\x01\x00" + bytes([0, 0, 0, 0]) + (1).to_bytes(2, "little") + (32).to_bytes(2, "little") + \
            len(png).to_bytes(4, "little") + (22).to_bytes(4, "little")
        with open(os.path.join(DATA_DIR, "cyclone.ico"), "wb") as f:
            f.write(hdr + png)
    except Exception:
        pass


# ---- OpenRGB (free RGB control program; Cyclone talks to its SDK server) ----
def find_openrgb():
    if not IS_WIN:
        return None
    cands = [os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "OpenRGB", "OpenRGB.exe"),
             os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "OpenRGB", "OpenRGB.exe"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "OpenRGB", "OpenRGB.exe")]
    cands += glob.glob(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Packages", "*OpenRGB*", "**", "OpenRGB.exe"), recursive=True)
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def openrgb_running():
    import socket
    try:
        with socket.create_connection(("127.0.0.1", int(S.get("rgb").get("openrgb_port", 6742))), timeout=0.5):
            return True
    except Exception:
        return False


def start_openrgb_server():
    """Start OpenRGB hidden in the tray with its SDK server on, so Cyclone can drive the lights."""
    if SIM or openrgb_running():
        return True
    exe = find_openrgb()
    if not exe:
        return False
    subprocess.Popen([exe, "--server", "--startminimized"], cwd=os.path.dirname(exe), creationflags=NO_WINDOW)
    for _ in range(40):
        time.sleep(0.5)
        if openrgb_running():
            return True
    return False


def job_openrgb(job):
    if SIM:
        time.sleep(1)
        RGB.orgb = None
        RGB.connect_openrgb()
        job["text"] = "Lights ready (sim)"
        return
    if not find_openrgb():
        job["text"] = "Installing OpenRGB with winget (Windows may ask you to allow it)"
        for pkg in ("OpenRGB.OpenRGB", "CalcProgrammer1.OpenRGB"):
            r = subprocess.run(["winget", "install", "-e", "--id", pkg, "--accept-source-agreements",
                                "--accept-package-agreements", "--silent"], capture_output=True, text=True, creationflags=NO_WINDOW)
            job["log"].append((r.stdout or "")[-600:])
            if find_openrgb():
                break
    if not find_openrgb():
        raise RuntimeError("OpenRGB did not install. Get it from openrgb.org, then press Find my lights again.")
    job["text"] = "Starting OpenRGB (first start scans your PC, about 20 seconds)"
    if not start_openrgb_server():
        raise RuntimeError("OpenRGB started but its SDK server is off. In OpenRGB: SDK Server tab > Start Server.")
    RGB.orgb = None
    S.patch({"rgb": {"use_openrgb": True}})
    if not RGB.connect_openrgb():
        raise RuntimeError("Could not talk to OpenRGB.")
    RGB.apply()
    n = len(RGB.orgb_devices)
    job["text"] = "Found %d light device%s" % (n, "" if n == 1 else "s") if n else \
        "OpenRGB is running but found no RGB devices it can control on this PC."


# ============================================================================
# Updates from GitHub
# ============================================================================
UPDATE = {"checked": 0, "latest": None, "notes": "", "available": False, "error": "", "url": "", "sha256": ""}


def vtuple(v):
    try:
        return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])
    except Exception:
        return (0,)


def check_update():
    try:
        req = urllib.request.Request(UPDATE_URL + ("&" if "?" in UPDATE_URL else "?") + "t=%d" % time.time(),
                                     headers={"User-Agent": APP + "/" + VERSION, "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=15) as r:
            info = json.loads(r.read().decode("utf-8"))
        UPDATE.update({"checked": time.time(), "latest": info.get("version"), "notes": info.get("notes", ""),
                       "url": info.get("url", ""), "sha256": (info.get("sha256") or "").lower(), "error": "",
                       "min_python": info.get("min_python", "3.10")})
        UPDATE["available"] = vtuple(info.get("version")) > vtuple(VERSION)
        if UPDATE["available"]:
            log("update available:", info.get("version"))
    except Exception as e:
        UPDATE.update({"checked": time.time(), "error": "Couldn't check for updates (%s)" % type(e).__name__})
    return UPDATE


def running_script():
    return os.path.abspath(sys.argv[0])


def job_update(job):
    job["text"] = "Checking for the newest version"
    check_update()
    if UPDATE["error"]:
        raise RuntimeError(UPDATE["error"])
    if not UPDATE["available"]:
        job["text"] = "You already have the newest version (%s)" % VERSION
        job["progress"] = 100
        return
    url, want = UPDATE["url"], UPDATE["sha256"]
    if not url.startswith("https://") and "CYCLONE_UPDATE_URL" not in os.environ:
        raise RuntimeError("Update link isn't secure, so it was skipped.")
    job["text"], job["progress"] = "Downloading Cyclone %s" % UPDATE["latest"], 20
    data = _fetch(url + ("&" if "?" in url else "?") + "t=%d" % time.time(), timeout=60)
    got = hashlib.sha256(data).hexdigest()
    if not want or got != want:
        raise RuntimeError("The download didn't match its checksum, so nothing was changed. Try again in a few minutes.")
    if b'APP = "Cyclone"' not in data or b'UI_HTML = r"""<!doctype html>' not in data:
        raise RuntimeError("The download doesn't look like a Cyclone app file, so nothing was changed.")
    job["text"], job["progress"] = "Installing", 70
    dst = running_script()
    backup = dst + ".backup"
    try:
        shutil.copy2(dst, backup)
    except Exception:
        pass
    tmp = dst + ".new"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, dst)
    log("updated to", UPDATE["latest"], "- restarting")
    job["text"], job["progress"] = "Restarting Cyclone %s" % UPDATE["latest"], 95
    threading.Thread(target=restart_backend, daemon=True).start()


def restart_backend():
    time.sleep(1.0)
    try:
        CORE.alive = False
        CORE.restore_all()
    except Exception:
        pass
    args = [pythonw_exe(), running_script(), "--backend", "--restart"] + [a for a in sys.argv[1:] if a == "--sim"]
    try:
        SERVER.server_close()
    except Exception:
        pass
    try:
        if TRAY:
            TRAY.stop()
    except Exception:
        pass
    subprocess.Popen(args, creationflags=NO_WINDOW, cwd=DATA_DIR)
    os._exit(0)


def update_loop():
    time.sleep(8)
    while True:
        if S.get("auto_update_check", True) and S.get("agreed"):
            check_update()
        time.sleep(6 * 3600)


# ============================================================================
# Jobs started from the UI
# ============================================================================
CORE = None


def run_job(name, fn, *a):
    job = {"running": True, "text": "Starting...", "error": "", "progress": 0, "log": []}
    CORE.jobs[name] = job

    def go():
        try:
            fn(job, *a)
        except Exception as e:
            job["error"] = str(e)
            job["text"] = str(e)
            log(name, "failed:", traceback.format_exc())
        finally:
            job["running"] = False
    threading.Thread(target=go, daemon=True).start()


def job_setup(job, opts):
    steps = []
    missing = [p for p, mod in zip(PIP_PACKAGES, ["psutil", "pythonnet", "pystray", "PIL", "openrgb"]) if not have_module(mod)]
    if SIM:
        for i, s in enumerate(["Installing parts", "Downloading sensor library", "Finding your hardware", "Making shortcuts"]):
            job["text"], job["progress"] = s + " (sim)", 25 * i
            time.sleep(0.5)
        job["text"], job["progress"] = "All set up", 100
        return
    failed = []
    for i, pkg in enumerate(missing):
        job["text"], job["progress"] = "Installing %s (%d of %d)" % (pkg, i + 1, len(missing)), 5 + 25 * i / max(1, len(missing))
        cmd = [python_exe(), "-m", "pip", "install", "--upgrade", "--disable-pip-version-check", pkg]
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
        if r.returncode != 0:
            r = subprocess.run(cmd + ["--user"], capture_output=True, text=True, creationflags=NO_WINDOW)
        job["log"].append(pkg + ": " + ("ok" if r.returncode == 0 else (r.stderr or "")[-400:]))
        if r.returncode != 0:
            failed.append(pkg)
    if missing:
        import importlib
        importlib.invalidate_caches()
        try:
            import site
            su = site.getusersitepackages()
            if su and su not in sys.path:
                sys.path.append(su)
        except Exception:
            pass
    if "psutil" in failed:
        raise RuntimeError("Could not install Python parts. Check your internet and press Try again.")
    if "pythonnet" in failed:
        job["log"].append("pythonnet has no build for Python %d.%d yet - using the NVIDIA driver for GPU readings only. "
                          "Install Python 3.13 from python.org for full sensors." % sys.version_info[:2])
    steps.append("parts ok")
    job["progress"] = 35
    if not os.path.exists(os.path.join(LIB_DIR, "LibreHardwareMonitorLib.dll")) and have_module("pythonnet"):
        download_lhm(job)
    job["progress"] = 65
    job["text"] = "Finding your hardware"
    CORE.boot_hw()
    CORE.read_metrics()
    job["progress"] = 80
    if opts.get("shortcuts", True):
        job["text"] = "Making shortcuts"
        write_icon()
        msg = make_shortcuts(S.get("desktop_shortcut", True), S.get("autostart", False))
        job["log"].append(msg)
    job["text"] = "Looking for RGB lights (OpenRGB)"
    if S.get("rgb").get("use_openrgb") and find_openrgb():
        start_openrgb_server()
        RGB.connect_openrgb()
        RGB.apply()
    job["progress"] = 100
    job["text"] = "All set up" if CORE.hw.name != "none" else \
        "Set up, but full sensors are off: " + (CORE.lhm_error or "pythonnet is missing (see Settings > Log)")


def job_pawnio(job):
    if SIM:
        time.sleep(1)
        job["text"] = "PawnIO installed (sim)"
        return
    if pawnio_installed():
        job["text"] = "PawnIO is already installed"
        return
    job["text"] = "Installing PawnIO with winget (a Windows box may ask you to allow it)"
    r = subprocess.run(["winget", "install", "-e", "--id", "namazso.PawnIO", "--accept-source-agreements",
                        "--accept-package-agreements"], capture_output=True, text=True, creationflags=NO_WINDOW)
    job["log"].append((r.stdout or "")[-1000:])
    if not pawnio_installed():
        raise RuntimeError("PawnIO did not install. Get it from pawnio.eu, install it, then press Restart sensors.")
    job["text"] = "PawnIO installed - restarting sensors"
    CORE.hw.close()
    CORE.boot_hw()


# ============================================================================
# HTTP API
# ============================================================================
TOKEN = secrets.token_urlsafe(18)
if "--restart" in sys.argv:
    try:
        with open(TOKEN_PATH, "r") as _f:
            _old = _f.read().strip()
            if _old:
                TOKEN = _old  # keep the open window connected after an update
    except Exception:
        pass


def fan_json(f):
    fs = S.fan(f.id)
    return {"id": f.id, "name": fs.get("label") or f.name, "raw_name": f.name, "hw": f.hw_name,
            "kind": fs.get("role") or f.kind, "guess": getattr(f, "guess", False),
            "rpm": None if f.rpm is None else round(f.rpm), "duty": None if f.duty is None else round(f.duty, 1),
            "controllable": f.controllable, "software": f.software,
            "min": f.control.min if f.control else None, "max": f.control.max if f.control else None,
            "mode": fs.get("mode"), "fixed": fs.get("fixed"), "curve": fs.get("curve"), "source": fs.get("source"),
            "calib": fs.get("calib"), "calibrating": f.id in CORE.calibrating}


def state_json():
    c = CORE
    fans = c.all_fans()
    st = {
        "app": APP, "version": VERSION, "sim": SIM, "admin": c.admin, "system": c.system,
        "backend": c.hw.name, "lhm_present": os.path.exists(os.path.join(LIB_DIR, "LibreHardwareMonitorLib.dll")),
        "lhm_error": c.lhm_error, "pawnio": pawnio_installed(),
        "pip_missing": [p for p, mod in zip(PIP_PACKAGES, ["psutil", "pythonnet", "pystray", "PIL", "openrgb"]) if not have_module(mod)],
        "metrics": c.metrics, "history": c.history, "fans": [fan_json(f) for f in fans],
        "settings": {k: v for k, v in S.data.items() if k != "fans"},
        "jobs": c.jobs, "notes": c.hw.notes,
        "openrgb": {"status": RGB.orgb_status, "devices": RGB.orgb_devices, "installed": SIM or bool(find_openrgb())},
        "test_running": c.test is not None, "log": LOG_LINES[-30:], "update": UPDATE,
    }
    return st


class Handler(BaseHTTPRequestHandler):
    server_version = APP

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, default=str).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _auth(self):
        return self.headers.get("X-Cyclone-Token") == TOKEN

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/index.html"):
            return self._send(200, UI_HTML, "text/html; charset=utf-8")
        if path == "/icon.png":
            return self._send(200, base64.b64decode(ICON_PNG_B64), "image/png")
        if path == "/api/ping":
            return self._send(200, {"ok": True, "app": APP, "version": VERSION})
        if not self._auth():
            return self._send(403, {"error": "bad token"})
        if path == "/api/state":
            return self._send(200, state_json())
        if path == "/api/rgb/preview":
            cfg = S.get("rgb")
            fr = effect_frame(cfg, int(cfg.get("led_count", 12)), time.time(), CORE.metrics.get("cpu_temp"))
            return self._send(200, ["#%02x%02x%02x" % c for c in fr])
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if not self._auth():
            return self._send(403, {"error": "bad token"})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            body = {}
        try:
            out = self.route(path, body)
            return self._send(200, out if out is not None else {"ok": True})
        except Exception as e:
            log("api error", path, traceback.format_exc())
            return self._send(500, {"error": str(e)})

    def route(self, path, b):
        c = CORE
        if path == "/api/agree":
            S.patch({"agreed": True, "agreed_at": time.strftime("%Y-%m-%d %H:%M"), "agreed_version": VERSION})
            log("user accepted the disclaimer")
            return {"ok": True}
        if not S.get("agreed") and path not in ("/api/quit",):
            raise PermissionError("Please accept the disclaimer first")
        if path == "/api/settings":
            p = b.get("patch") or {}
            p.pop("history", None)
            p.pop("agreed", None)
            S.patch(p)
            if "rgb" in p:
                RGB.apply()
            return {"ok": True}
        if path == "/api/profile":
            prof = b.get("profile")
            if prof not in ("auto", "quiet", "balanced", "turbo", "max"):
                raise ValueError("unknown profile")
            S.patch({"profile": prof})
            # Easy mode: one tap puts every fan on the chosen profile
            if b.get("all"):
                for f in c.all_fans():
                    S.fan(f.id)["mode"] = "profile"
                S.save()
            return {"ok": True}
        if path == "/api/boost":
            S.patch({"boost": int(clamp(int(b.get("value", 0)), 0, 40))})
            return {"ok": True}
        if path == "/api/fan":
            fid = b.get("id")
            if not c.fan_by_id(fid):
                raise ValueError("no such fan")
            fs = S.fan(fid)
            for k in ("mode", "fixed", "curve", "label", "role", "source"):
                if k in b:
                    v = b[k]
                    if k == "curve":
                        v = sorted([[clamp(float(x), 0, 110), clamp(float(y), 0, 100)] for x, y in v])[:8]
                    if k == "fixed":
                        v = clamp(float(v), 0, 100)
                    if k == "mode" and v not in ("profile", "auto", "fixed", "custom"):
                        raise ValueError("bad mode")
                    fs[k] = v
            S.save()
            return {"ok": True}
        if path == "/api/calibrate":
            return {"ok": c.start_calibration(b.get("ids") or [])}
        if path == "/api/calibrate/cancel":
            c.cal_cancel.set()
            return {"ok": True}
        if path == "/api/rgb":
            cfg = dict(S.get("rgb"))
            for k in ("effect", "colors", "brightness", "speed", "led_count", "use_openrgb"):
                if k in b:
                    cfg[k] = b[k]
            if cfg.get("use_openrgb") and not S.get("rgb").get("use_openrgb"):
                RGB.orgb = None
            S.patch({"rgb": cfg})
            RGB.apply()
            return {"ok": True}
        if path == "/api/update/check":
            return check_update()
        if path == "/api/update/install":
            run_job("update", job_update)
            return {"ok": True}
        if path == "/api/rgb/setup":
            run_job("openrgb", job_openrgb)
            return {"ok": True}
        if path == "/api/setup/run":
            run_job("setup", job_setup, b)
            return {"ok": True}
        if path == "/api/setup/pawnio":
            run_job("pawnio", job_pawnio)
            return {"ok": True}
        if path == "/api/setup/shortcuts":
            S.patch({"desktop_shortcut": bool(b.get("desktop", True)), "autostart": bool(b.get("autostart", False))})
            write_icon()
            return {"ok": True, "msg": make_shortcuts(bool(b.get("desktop", True)), bool(b.get("autostart", False)))}
        if path == "/api/setup/done":
            S.patch({"setup_done": True})
            return {"ok": True}
        if path == "/api/setup/reset":
            c.restore_all()
            S.patch({"setup_done": False})
            return {"ok": True}
        if path == "/api/sensors/restart":
            c.hw.close()
            c.boot_hw()
            return {"ok": True}
        if path == "/api/test/start":
            return {"ok": c.test_start(b.get("tier", "light"))}
        if path == "/api/test/sample":
            c.test_sample(b.get("fps"), b.get("ops"))
            return {"ok": True, "m": c.metrics, "fans": [{"name": fan_json(f)["name"], "rpm": f.rpm} for f in c.all_fans()]}
        if path == "/api/test/stop":
            return {"ok": True, "result": c.test_stop(b)}
        if path == "/api/history/clear":
            S.patch({"history": []})
            S.data["history"] = []
            S.save()
            return {"ok": True}
        if path == "/api/quit":
            threading.Thread(target=shutdown, daemon=True).start()
            return {"ok": True}
        raise ValueError("unknown endpoint " + path)


# ============================================================================
# Launch, tray, shutdown
# ============================================================================
SERVER = None


def shutdown():
    log("shutting down - fans back to automatic")
    try:
        CORE.alive = False
        CORE.restore_all()
    except Exception:
        pass
    time.sleep(0.3)
    try:
        if TRAY:
            TRAY.stop()
    except Exception:
        pass
    os._exit(0)


TRAY = None


def start_tray():
    global TRAY
    try:
        import pystray
        from PIL import Image
    except Exception:
        return
    try:
        img = Image.open(io.BytesIO(base64.b64decode(ICON_PNG_B64)))

        def setp(p):
            return lambda icon, item: S.patch({"profile": p})
        menu = pystray.Menu(
            pystray.MenuItem("Open Cyclone", lambda i, it: open_window(), default=True),
            pystray.MenuItem("Quiet", setp("quiet")),
            pystray.MenuItem("Balanced", setp("balanced")),
            pystray.MenuItem("Turbo", setp("turbo")),
            pystray.MenuItem("Max", setp("max")),
            pystray.MenuItem("Auto (BIOS)", setp("auto")),
            pystray.MenuItem("Quit (fans back to auto)", lambda i, it: shutdown()))
        TRAY = pystray.Icon(APP, img, "Cyclone", menu)
        threading.Thread(target=TRAY.run, daemon=True).start()
    except Exception as e:
        log("tray failed:", e)


def find_browser():
    if not IS_WIN:
        return None
    for p in [os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), r"Microsoft\Edge\Application\msedge.exe"),
              os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), r"Microsoft\Edge\Application\msedge.exe"),
              os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), r"Google\Chrome\Application\chrome.exe"),
              os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe")]:
        if os.path.exists(p):
            return p
    return None


def read_token():
    try:
        with open(TOKEN_PATH, "r") as f:
            return f.read().strip()
    except Exception:
        return ""


def open_window():
    url = "http://127.0.0.1:%d/#t=%s" % (PORT, read_token() or TOKEN)
    b = find_browser()
    if b:
        prof = os.path.join(DATA_DIR, "window")
        args = [b, "--app=" + url, "--user-data-dir=" + prof, "--window-size=1320,860",
                "--no-first-run", "--no-default-browser-check", "--disable-features=Translate"]
        if is_admin():
            # Open the window as the normal user (not admin): Explorer runs a tiny script for us.
            vbs = os.path.join(DATA_DIR, "open_window.vbs")
            cmd = " ".join('""%s""' % a for a in args)
            with open(vbs, "w", encoding="utf-8") as f:
                f.write('CreateObject("WScript.Shell").Run "%s", 1, False\n' % cmd)
            subprocess.Popen(["explorer.exe", vbs], creationflags=NO_WINDOW)
        else:
            subprocess.Popen(args, creationflags=NO_WINDOW)
    else:
        import webbrowser
        webbrowser.open(url)


def backend_alive():
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % PORT, timeout=0.8) as r:
            return json.loads(r.read()).get("app") == APP
    except Exception:
        return False


def install_self():
    """Copy this file to %LOCALAPPDATA%\\Cyclone so shortcuts keep working wherever the download was."""
    me = os.path.abspath(sys.argv[0])
    dst = installed_script()
    if not me.lower().endswith((".pyw", ".py")) or os.path.normcase(me) == os.path.normcase(dst):
        return me
    try:
        with open(me, "rb") as f:
            mine = f.read()
        old = open(dst, "rb").read() if os.path.exists(dst) else b""
        if mine != old:
            with open(dst, "wb") as f:
                f.write(mine)
            log("installed to", dst)
        return dst
    except Exception as e:
        log("install copy failed:", e)
        return me


def launch():
    """Normal double-click: start the admin backend (one UAC box) then open the window as you."""
    if backend_alive():
        open_window()
        return
    script = install_self()
    args = [script, "--backend"] + [a for a in sys.argv[1:] if a in ("--sim",)]
    started = False
    if IS_WIN and not SIM and not is_admin():
        params = " ".join('"%s"' % a for a in args)
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", pythonw_exe(), params, DATA_DIR, 0)
        started = r > 32
        if not started:
            log("admin refused - running with limited sensors")
    if not started:
        subprocess.Popen([pythonw_exe()] + args, creationflags=NO_WINDOW, cwd=DATA_DIR)
    for _ in range(60):
        time.sleep(0.4)
        if backend_alive():
            break
    time.sleep(0.2)
    open_window()


def backend(open_ui=True):
    global CORE, SERVER
    for attempt in range(40 if "--restart" in sys.argv else 1):
        try:
            SERVER = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
            break
        except OSError:
            time.sleep(0.5)
    else:
        log("already running")
        return
    with open(TOKEN_PATH, "w") as f:
        f.write(TOKEN)
    log("%s %s backend starting (admin=%s, sim=%s)" % (APP, VERSION, is_admin(), SIM))
    write_icon()
    CORE = Core()
    import atexit
    atexit.register(lambda: CORE.restore_all())
    threading.Thread(target=CORE.loop, daemon=True).start()
    threading.Thread(target=RGB.run, daemon=True).start()
    threading.Thread(target=update_loop, daemon=True).start()
    if S.get("rgb").get("use_openrgb"):
        threading.Thread(target=lambda: (start_openrgb_server(), RGB.connect_openrgb(), RGB.apply()), daemon=True).start()
    start_tray()
    log("listening on http://127.0.0.1:%d" % PORT)
    if open_ui and "--background" not in sys.argv and "--no-window" not in sys.argv:
        threading.Thread(target=lambda: (time.sleep(0.6), open_window()), daemon=True).start()
    try:
        SERVER.serve_forever()
    except KeyboardInterrupt:
        shutdown()


def main():
    global PORT
    for i, a in enumerate(sys.argv):
        if a == "--port" and i + 1 < len(sys.argv):
            PORT = int(sys.argv[i + 1])
    if "--backend" in sys.argv or "--background" in sys.argv or not IS_WIN:
        # The backend opens the window itself only when started directly (not by launch()).
        backend(open_ui=("--backend" not in sys.argv) and IS_WIN)
    else:
        launch()


if __name__ == "__main__":
    main()
