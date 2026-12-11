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
UI_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Cyclone</title>
<link rel="icon" href="/icon.png">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{
  --font: "Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Roboto,sans-serif;
  --r: 16px;
}
body[data-theme=dark]{
  --bg:#070a12; --bg2:#0c1220; --card:rgba(20,28,46,.72); --card2:rgba(28,38,62,.8); --line:rgba(120,160,255,.13);
  --text:#e8eefc; --muted:#8a97b6; --a1:#22d3ee; --a2:#a78bfa; --a3:#ff4fd8; --good:#34d399; --warn:#fbbf24; --bad:#f43f5e;
  --shadow:0 10px 40px rgba(0,0,0,.45); --glow:0 0 24px rgba(34,211,238,.25);
}
body[data-theme=light]{
  --bg:#eef2f9; --bg2:#e3e9f5; --card:rgba(255,255,255,.86); --card2:#f5f7fc; --line:rgba(30,50,100,.12);
  --text:#121a2c; --muted:#5d6984; --a1:#0891b2; --a2:#7c3aed; --a3:#db2777; --good:#059669; --warn:#d97706; --bad:#e11d48;
  --shadow:0 8px 28px rgba(30,50,100,.12); --glow:none;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{font-family:var(--font);background:var(--bg);color:var(--text);overflow:hidden;font-size:14px;transition:background .3s,color .3s}
body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;
  background:radial-gradient(900px 500px at 85% -10%, color-mix(in srgb,var(--a2) 22%,transparent), transparent 60%),
             radial-gradient(800px 500px at -10% 110%, color-mix(in srgb,var(--a1) 18%,transparent), transparent 60%)}
body[data-theme=dark]::after{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;opacity:.35;
  background-image:linear-gradient(var(--line) 1px,transparent 1px),linear-gradient(90deg,var(--line) 1px,transparent 1px);
  background-size:44px 44px;mask-image:radial-gradient(ellipse at 50% 0%,#000 20%,transparent 75%)}
#app{position:relative;z-index:1;display:flex;flex-direction:column;height:100%}
button{font:inherit;color:inherit;cursor:pointer}
input,select{font:inherit;color:var(--text)}
.top{display:flex;align-items:center;gap:14px;padding:12px 20px;border-bottom:1px solid var(--line);backdrop-filter:blur(10px)}
.logo{display:flex;align-items:center;gap:10px;font-weight:800;font-size:19px;letter-spacing:.5px}
.logo svg{width:32px;height:32px;animation:spin 6s linear infinite}
.logo b{background:linear-gradient(90deg,var(--a1),var(--a2),var(--a3));-webkit-background-clip:text;background-clip:text;color:transparent}
.pills{display:flex;gap:8px;margin-left:8px;flex-wrap:wrap}
.pill{font-size:12px;padding:4px 10px;border-radius:99px;border:1px solid var(--line);background:var(--card);color:var(--muted);display:flex;align-items:center;gap:6px}
.pill i{width:7px;height:7px;border-radius:50%;background:var(--muted)}
.pill.ok i{background:var(--good);box-shadow:0 0 8px var(--good)} .pill.warn i{background:var(--warn)} .pill.bad i{background:var(--bad)}
.spacer{flex:1}
.seg{display:inline-flex;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:3px;gap:2px}
.seg button{border:0;background:transparent;padding:7px 14px;border-radius:9px;color:var(--muted);font-weight:600}
.seg button.on{background:linear-gradient(135deg,var(--a1),var(--a2));color:#fff;box-shadow:var(--glow)}
.iconbtn{border:1px solid var(--line);background:var(--card);border-radius:12px;width:38px;height:38px;display:grid;place-items:center}
.shell{flex:1;display:flex;min-height:0}
.side{width:210px;padding:16px 12px;border-right:1px solid var(--line);display:flex;flex-direction:column;gap:4px}
body[data-mode=easy] .side{display:none}
.side button{display:flex;align-items:center;gap:12px;border:0;background:transparent;padding:11px 14px;border-radius:12px;color:var(--muted);font-weight:600;text-align:left}
.side button svg{width:20px;height:20px}
.side button:hover{background:var(--card)}
.side button.on{background:var(--card2);color:var(--text);box-shadow:inset 3px 0 0 var(--a1)}
main{flex:1;overflow:auto;padding:22px 26px 40px}
.page{display:none;animation:fade .25s ease}
.page.on{display:block}
@keyframes fade{from{opacity:0;transform:translateY(6px)}to{opacity:1}}
@keyframes spin{to{transform:rotate(360deg)}}
h1{font-size:24px;margin:0 0 4px} h2{font-size:16px;margin:0 0 12px} h3{font-size:14px;margin:0 0 8px}
.sub{color:var(--muted);margin:0 0 18px}
.grid{display:grid;gap:16px}
.g2{grid-template-columns:repeat(2,minmax(0,1fr))} .g3{grid-template-columns:repeat(3,minmax(0,1fr))} .g4{grid-template-columns:repeat(4,minmax(0,1fr))}
@media(max-width:1100px){.g4{grid-template-columns:repeat(2,1fr)}.g3{grid-template-columns:repeat(2,1fr)}}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:18px;box-shadow:var(--shadow);backdrop-filter:blur(14px);position:relative}
.card.tight{padding:14px}
.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.btn{border:1px solid var(--line);background:var(--card2);padding:9px 16px;border-radius:11px;font-weight:600}
.btn:hover{border-color:var(--a1)}
.btn.primary{border:0;background:linear-gradient(135deg,var(--a1),var(--a2));color:#fff;box-shadow:var(--glow)}
.btn.danger{color:var(--bad)}
.btn.big{padding:14px 20px;font-size:15px;border-radius:14px}
.btn:disabled{opacity:.5;cursor:default}
.muted{color:var(--muted)} .small{font-size:12px}
.big-num{font-size:34px;font-weight:800;letter-spacing:-1px}
.kv{display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px dashed var(--line)} .kv:last-child{border:0}
.kv span:first-child{color:var(--muted)}
.gauge{display:flex;flex-direction:column;align-items:center}
.gauge svg{width:100%;max-width:220px}
.gauge .lbl{color:var(--muted);font-weight:600;margin-top:-6px}
.gauge .det{font-size:12px;color:var(--muted);margin-top:6px;text-align:center}
.presets{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}
.preset{border:1px solid var(--line);background:var(--card2);border-radius:14px;padding:14px 8px;display:flex;flex-direction:column;align-items:center;gap:6px;font-weight:700}
.preset small{font-weight:500;color:var(--muted);font-size:11px}
.preset svg{width:28px;height:28px}
.preset.on{border-color:transparent;background:linear-gradient(135deg,color-mix(in srgb,var(--a1) 30%,transparent),color-mix(in srgb,var(--a2) 30%,transparent));box-shadow:0 0 0 2px var(--a1),var(--glow)}
.fanrow{display:flex;align-items:center;gap:12px;padding:10px 0;border-bottom:1px solid var(--line)}
.fanrow:last-child{border:0}
.fanico{width:38px;height:38px;flex:none;color:var(--a1)}
.fanico.spin{animation:spin 1s linear infinite}
.fanrow .nm{font-weight:700} .fanrow .rpm{margin-left:auto;font-variant-numeric:tabular-nums;font-weight:700;font-size:16px}
.bar{height:6px;background:var(--card2);border-radius:9px;overflow:hidden;margin-top:6px}
.bar > i{display:block;height:100%;background:linear-gradient(90deg,var(--a1),var(--a2));border-radius:9px;transition:width .6s}
.tag{font-size:11px;padding:2px 8px;border-radius:99px;background:var(--card2);border:1px solid var(--line);color:var(--muted)}
.tag.ok{color:var(--good)} .tag.warn{color:var(--warn)} .tag.bad{color:var(--bad)}
.swatches{display:flex;gap:10px;flex-wrap:wrap}
.sw{width:40px;height:40px;border-radius:12px;border:2px solid transparent;box-shadow:0 2px 10px rgba(0,0,0,.25)}
.sw.on{border-color:var(--text);transform:scale(1.08)}
.chips{display:flex;gap:8px;flex-wrap:wrap}
.chip{border:1px solid var(--line);background:var(--card2);padding:8px 14px;border-radius:99px;font-weight:600}
.chip.on{background:linear-gradient(135deg,var(--a1),var(--a2));color:#fff;border-color:transparent}
.tests{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.test{border-radius:16px;padding:18px;color:#fff;border:0;text-align:left;position:relative;overflow:hidden;min-height:150px;display:flex;flex-direction:column;justify-content:flex-end;gap:4px}
.test b{font-size:20px} .test span{opacity:.85;font-size:12px}
.test .lvl{position:absolute;top:14px;left:18px;font-size:11px;font-weight:800;letter-spacing:2px;opacity:.9}
.test.light{background:linear-gradient(135deg,#0ea5e9,#22d3ee 60%,#67e8f9)}
.test.medium{background:linear-gradient(135deg,#7c3aed,#a855f7 60%,#ec4899)}
.test.heavy{background:linear-gradient(135deg,#f43f5e,#f97316 60%,#fbbf24)}
.test:hover{filter:brightness(1.1);transform:translateY(-2px)} .test{transition:.2s}
.test canvas{position:absolute;inset:0;width:100%;height:100%;opacity:.35}
input[type=range]{width:100%;accent-color:var(--a1)}
.field{display:flex;flex-direction:column;gap:6px;margin-bottom:12px}
.field label{font-weight:600;font-size:13px}
select,input[type=text],input[type=number]{background:var(--card2);border:1px solid var(--line);border-radius:10px;padding:8px 10px}
.switch{position:relative;width:44px;height:24px;flex:none}
.switch input{display:none}
.switch i{position:absolute;inset:0;background:var(--card2);border:1px solid var(--line);border-radius:99px;transition:.2s}
.switch i::after{content:"";position:absolute;top:3px;left:3px;width:16px;height:16px;border-radius:50%;background:var(--muted);transition:.2s}
.switch input:checked + i{background:linear-gradient(135deg,var(--a1),var(--a2));border-color:transparent}
.switch input:checked + i::after{left:23px;background:#fff}
.note{border-left:3px solid var(--a1);background:var(--card2);padding:12px 14px;border-radius:10px;margin:10px 0;line-height:1.5}
.note.warn{border-color:var(--warn)} .note.bad{border-color:var(--bad)}
canvas.chart{width:100%;height:180px;display:block}
.fancard .head{display:flex;align-items:center;gap:12px;margin-bottom:12px}
.fancard .head input{background:transparent;border:0;font-weight:800;font-size:16px;padding:2px 0;width:100%}
.curvebox{border-radius:12px;background:var(--card2);border:1px solid var(--line)}
.curvebox canvas{width:100%;height:190px;display:block;cursor:crosshair}
.prog{height:10px;background:var(--card2);border-radius:99px;overflow:hidden;border:1px solid var(--line)}
.prog i{display:block;height:100%;background:linear-gradient(90deg,var(--a1),var(--a2),var(--a3));transition:width .4s}
table{width:100%;border-collapse:collapse} td,th{padding:8px 6px;text-align:left;border-bottom:1px solid var(--line);font-size:13px} th{color:var(--muted);font-weight:600}
.overlay{position:fixed;inset:0;z-index:50;display:none;align-items:center;justify-content:center;background:color-mix(in srgb,var(--bg) 70%,transparent);backdrop-filter:blur(8px)}
.overlay.on{display:flex}
.modal{width:min(720px,94vw);max-height:92vh;overflow:auto;background:var(--bg2);border:1px solid var(--line);border-radius:22px;padding:28px;box-shadow:var(--shadow)}
.steps{display:flex;gap:6px;margin-bottom:20px}
.steps i{flex:1;height:4px;border-radius:9px;background:var(--card2)}
.steps i.on{background:linear-gradient(90deg,var(--a1),var(--a2))}
.wstep{display:none} .wstep.on{display:block;animation:fade .25s}
.choice{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:10px 0 18px}
.choice button{border:2px solid var(--line);background:var(--card);border-radius:14px;padding:14px;text-align:left}
.choice button.on{border-color:var(--a1);box-shadow:var(--glow)}
.mini{height:70px;border-radius:10px;margin-bottom:10px;display:grid;grid-template-columns:1fr 1fr 1fr;gap:5px;padding:7px}
.mini i{border-radius:5px}
#game{background:#000;z-index:60}
#game canvas{position:absolute;inset:0;width:100%;height:100%}
.hud{position:absolute;top:14px;left:14px;right:14px;display:flex;gap:10px;align-items:flex-start;pointer-events:none;font-family:var(--font);color:#fff}
.hud .box{background:rgba(0,0,0,.55);border:1px solid rgba(255,255,255,.15);border-radius:12px;padding:8px 14px;backdrop-filter:blur(6px)}
.hud .box b{display:block;font-size:22px;font-variant-numeric:tabular-nums}
.hud .box span{font-size:11px;opacity:.7;text-transform:uppercase;letter-spacing:1px}
.hud .stop{pointer-events:auto;margin-left:auto;background:rgba(244,63,94,.85);border:0;color:#fff;border-radius:12px;padding:12px 18px;font-weight:700}
.countdown{position:absolute;inset:0;display:grid;place-items:center;font-size:120px;font-weight:900;color:#fff;text-shadow:0 0 40px var(--a1);pointer-events:none}
.gtitle{position:absolute;bottom:22px;left:0;right:0;text-align:center;color:#fff;opacity:.85;font-weight:700;letter-spacing:3px;text-transform:uppercase;font-size:13px;pointer-events:none}
.score{font-size:64px;font-weight:900;background:linear-gradient(90deg,var(--a1),var(--a2),var(--a3));-webkit-background-clip:text;background-clip:text;color:transparent;line-height:1}
#toast{position:fixed;bottom:22px;left:50%;transform:translateX(-50%) translateY(120px);background:var(--bg2);border:1px solid var(--line);padding:12px 20px;border-radius:12px;box-shadow:var(--shadow);transition:.3s;z-index:90}
#toast.on{transform:translateX(-50%)}
.ring{display:grid;place-items:center}
.ring svg{width:220px;height:220px}
.hidden{display:none!important}
.linkish{background:none;border:0;color:var(--a1);padding:0;font-weight:600;text-decoration:underline}
</style>
</head>
<body data-theme="dark" data-mode="easy">
<svg width="0" height="0" style="position:absolute">
  <defs>
    <symbol id="fan" viewBox="0 0 48 48"><circle cx="24" cy="24" r="22" fill="none" stroke="currentColor" stroke-width="2" opacity=".35"/><g fill="currentColor"><path d="M24 24c-2-7 0-15 6-17 5-1 6 5 2 9-3 3-6 5-8 8z"/><path d="M24 24c7-2 15 0 17 6 1 5-5 6-9 2-3-3-5-6-8-8z"/><path d="M24 24c2 7 0 15-6 17-5 1-6-5-2-9 3-3 6-5 8-8z"/><path d="M24 24c-7 2-15 0-17-6-1-5 5-6 9-2 3 3 5 6 8 8z"/></g><circle cx="24" cy="24" r="4" fill="var(--bg)" stroke="currentColor" stroke-width="2"/></symbol>
    <symbol id="i-dash" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2" d="M4 13a8 8 0 1 1 16 0M12 13l4-4M4 19h16"/></symbol>
    <symbol id="i-fans" viewBox="0 0 24 24"><use href="#fan"/></symbol>
    <symbol id="i-light" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2" d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0 0 12 3z"/></symbol>
    <symbol id="i-game" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2" d="M6 9h12a4 4 0 0 1 4 4v1a3 3 0 0 1-5.4 1.8L15 14H9l-1.6 1.8A3 3 0 0 1 2 14v-1a4 4 0 0 1 4-4zM7 11v3M5.5 12.5h3M16 12h.01M18 13.5h.01"/></symbol>
    <symbol id="i-set" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2" d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/></symbol>
    <symbol id="i-moon" viewBox="0 0 24 24"><path fill="none" stroke="currentColor" stroke-width="2" d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></symbol>
    <symbol id="i-sun" viewBox="0 0 24 24"><g fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></g></symbol>
  </defs>
</svg>

<div id="app">
  <header class="top">
    <div class="logo"><svg viewBox="0 0 48 48" style="color:var(--a1)"><use href="#fan"/></svg><b>CYCLONE</b></div>
    <div class="pills" id="pills"></div>
    <div class="spacer"></div>
    <div class="seg" id="modeSeg"><button data-m="easy">Easy</button><button data-m="cool">Cool</button></div>
    <button class="iconbtn" id="themeBtn" title="Dark / light"><svg width="18" height="18"><use href="#i-moon"/></svg></button>
  </header>
  <div id="updBar" class="hidden" style="display:flex;align-items:center;gap:12px;padding:10px 20px;background:linear-gradient(90deg,color-mix(in srgb,var(--a1) 22%,var(--bg2)),color-mix(in srgb,var(--a2) 22%,var(--bg2)));border-bottom:1px solid var(--line)">
    <b>⬆ Update available:</b><span id="updBarText"></span><div class="spacer"></div>
    <button class="btn primary" onclick="installUpdate()">Update now</button><button class="btn" onclick="this.parentElement.classList.add('hidden');UPD_HIDE=1">Later</button>
  </div>
  <div class="shell">
    <nav class="side" id="side">
      <button data-p="dash"><svg><use href="#i-dash"/></svg>Dashboard</button>
      <button data-p="fans"><svg><use href="#i-fans"/></svg>Fans</button>
      <button data-p="light"><svg><use href="#i-light"/></svg>Lighting</button>
      <button data-p="games"><svg><use href="#i-game"/></svg>AI Games</button>
      <button data-p="settings"><svg><use href="#i-set"/></svg>Settings</button>
      <div class="spacer"></div>
      <div class="small muted" id="sideInfo" style="padding:0 10px;line-height:1.5"></div>
    </nav>
    <main id="main">

      <!-- ================= EASY ================= -->
      <section class="page" id="p-easy">
        <div class="row" style="margin-bottom:16px"><div><h1 id="easyHello">Your PC</h1><p class="sub" style="margin:0" id="easySys"></p></div></div>
        <div class="grid g3" style="grid-template-columns:1fr 1fr 1.25fr">
          <div class="card gauge" id="eg-cpu"></div>
          <div class="card gauge" id="eg-gpu"></div>
          <div class="card">
            <h2>Fans</h2>
            <div id="easyFans"></div>
          </div>
        </div>
        <div class="card" style="margin-top:16px">
          <div class="row" style="justify-content:space-between"><h2 style="margin:0">Fan speed</h2><span class="small muted" id="easyProfNote"></span></div>
          <div class="presets" id="easyPresets" style="margin-top:12px"></div>
          <div class="row" style="margin-top:16px;gap:16px">
            <div style="flex:1"><div class="row" style="justify-content:space-between"><b>Extra speed boost</b><span id="boostVal" class="muted">+0%</span></div>
              <input type="range" min="0" max="40" step="5" id="boostE"></div>
          </div>
        </div>
        <div class="grid g2" style="margin-top:16px">
          <div class="card">
            <div class="row" style="justify-content:space-between"><h2 style="margin:0">Cooler lights</h2><span class="tag" id="easyRgbTag">-</span></div>
            <div class="chips" id="easyFx" style="margin:14px 0"></div>
            <div class="swatches" id="easySw"></div>
            <div class="row" style="margin-top:14px"><span class="muted small" style="width:80px">Brightness</span><input type="range" min="0" max="100" id="easyBr" style="flex:1"></div>
            <div id="easyRgbHelp"></div>
          </div>
          <div class="card">
            <h2>Test my PC</h2>
            <p class="muted small" style="margin-top:-6px">An AI game runs your CPU and graphics card hard, then shows a score and how hot they got.</p>
            <div class="tests" id="easyTests"></div>
            <div class="small muted" id="easyLast" style="margin-top:10px"></div>
          </div>
        </div>
      </section>

      <!-- ================= DASHBOARD ================= -->
      <section class="page" id="p-dash">
        <h1>Dashboard</h1><p class="sub">Live readings, refreshed every second.</p>
        <div class="grid g4">
          <div class="card gauge" id="g-cpu"></div>
          <div class="card gauge" id="g-gpu"></div>
          <div class="card gauge" id="g-cl"></div>
          <div class="card gauge" id="g-gl"></div>
        </div>
        <div class="grid g2" style="margin-top:16px;grid-template-columns:1.4fr 1fr">
          <div class="card"><div class="row" style="justify-content:space-between"><h2 style="margin:0">Temperatures, last 3 minutes</h2>
            <div class="row small"><span style="color:var(--a1)">● CPU</span><span style="color:var(--a3)">● GPU</span></div></div>
            <canvas class="chart" id="chartT"></canvas></div>
          <div class="card"><h2>Details</h2><div id="details"></div></div>
        </div>
        <div class="grid g2" style="margin-top:16px;grid-template-columns:1fr 1.4fr">
          <div class="card"><h2>Profile</h2><div class="presets" id="dashPresets" style="grid-template-columns:repeat(5,1fr)"></div>
            <div style="margin-top:14px"><div class="row" style="justify-content:space-between"><b>Extra speed boost</b><span id="boostVal2" class="muted">+0%</span></div>
            <input type="range" min="0" max="40" step="5" id="boostC"></div></div>
          <div class="card"><h2>Fans</h2><div id="dashFans"></div></div>
        </div>
      </section>

      <!-- ================= FANS ================= -->
      <section class="page" id="p-fans">
        <div class="row" style="justify-content:space-between;align-items:flex-start">
          <div><h1>Fans</h1><p class="sub">Every fan Cyclone found. Set each one, or let the profile run them all.</p></div>
          <div class="row"><button class="btn primary" id="calAll">Auto-detect + calibrate all</button></div>
        </div>
        <div id="calBox" class="card hidden" style="margin-bottom:16px"></div>
        <div id="fanNotes"></div>
        <div class="grid g2" id="fanCards"></div>
      </section>

      <!-- ================= LIGHTING ================= -->
      <section class="page" id="p-light">
        <h1>Lighting</h1><p class="sub">Colours for your CPU cooler and other RGB parts.</p>
        <div class="grid g2" style="grid-template-columns:320px 1fr">
          <div class="card ring"><div id="ringWrap"></div><div class="small muted" id="ringNote" style="text-align:center"></div></div>
          <div class="card">
            <h2>Effect</h2><div class="chips" id="fxChips"></div>
            <h2 style="margin-top:20px">Colours</h2>
            <div class="row" id="colorRow"></div>
            <div class="grid g2" style="margin-top:18px">
              <div class="field"><label>Brightness <span class="muted" id="brV"></span></label><input type="range" min="0" max="100" id="lBr"></div>
              <div class="field"><label>Speed <span class="muted" id="spV"></span></label><input type="range" min="1" max="10" id="lSp"></div>
            </div>
          </div>
        </div>
        <div class="card" style="margin-top:16px">
          <div class="row" style="justify-content:space-between"><h2 style="margin:0">Your RGB parts</h2>
            <div class="row"><span class="tag" id="orgbTag">-</span><button class="btn primary" id="orgbFind">Find my lights</button></div></div>
          <div id="orgbList" style="margin-top:10px"></div>
          <div class="note" id="rgbExplain"></div>
          <pre class="small muted" id="orgbLog" style="white-space:pre-wrap"></pre>
        </div>
      </section>

      <!-- ================= GAMES ================= -->
      <section class="page" id="p-games">
        <h1>AI Games</h1><p class="sub">Three good-looking AI games that push your PC. Swarms of AI drones think on every CPU core while the graphics card draws the world. You get a CPU score, a GPU score and the top temperatures.</p>
        <div class="tests" id="coolTests"></div>
        <div class="row" style="margin-top:14px"><span class="muted">Length</span>
          <div class="seg" id="lenSeg"><button data-s="30">30 s</button><button data-s="60">1 min</button><button data-s="120">2 min</button><button data-s="300">5 min</button></div>
          <span class="small muted">Move your mouse in the game: the drones chase it. Click to scatter them.</span></div>
        <div class="card" style="margin-top:16px">
          <div class="row" style="justify-content:space-between"><h2 style="margin:0">Past results</h2><button class="btn small" id="histClear">Clear</button></div>
          <div id="hist" style="margin-top:10px"></div>
        </div>
      </section>

      <!-- ================= SETTINGS ================= -->
      <section class="page" id="p-settings">
        <h1>Settings</h1><p class="sub">How Cyclone looks and behaves.</p>
        <div class="grid g2">
          <div class="card">
            <h2>Look</h2>
            <div class="field"><label>Theme</label><div class="seg" id="setTheme"><button data-v="dark">Dark</button><button data-v="light">Light</button></div></div>
            <div class="field"><label>Layout</label><div class="seg" id="setMode"><button data-v="easy">Easy</button><button data-v="cool">Cool</button></div></div>
            <div class="field"><label>Temperature</label><div class="seg" id="setUnits"><button data-v="C">°C</button><button data-v="F">°F</button></div></div>
          </div>
          <div class="card">
            <h2>Start up</h2>
            <div class="row kv"><span>Start with Windows (fans keep working in the tray)</span><label class="switch"><input type="checkbox" id="setAuto"><i></i></label></div>
            <div class="row kv"><span>Desktop shortcut</span><label class="switch"><input type="checkbox" id="setDesk"><i></i></label></div>
            <div class="row" style="margin-top:12px"><button class="btn" id="setApplyStart">Save start-up options</button><span class="small muted" id="setStartMsg"></span></div>
          </div>
          <div class="card">
            <h2>Safety</h2>
            <p class="small muted" style="margin-top:-6px">If a chip reaches these temperatures, every fan Cyclone controls goes to 100% at once.</p>
            <div class="field"><label>CPU emergency at <span id="cpuCritV"></span></label><input type="range" min="75" max="100" id="cpuCrit"></div>
            <div class="field"><label>GPU emergency at <span id="gpuCritV"></span></label><input type="range" min="70" max="92" id="gpuCrit"></div>
            <p class="small muted">If Cyclone loses the temperature readings or closes, the fans go back to automatic (BIOS / graphics driver control).</p>
          </div>
          <div class="card">
            <h2>Setup and parts</h2>
            <div id="setParts"></div>
            <div class="row" style="margin-top:12px">
              <button class="btn" id="setRerun">Run setup again</button>
              <button class="btn" id="setRestart">Restart sensors</button>
              <button class="btn danger" id="setQuit">Quit Cyclone</button>
            </div>
          </div>
          <div class="card" style="grid-column:1/-1">
            <div class="row" style="justify-content:space-between"><h2 style="margin:0">Updates</h2><span class="tag" id="updTag">-</span></div>
            <p class="muted" id="updText" style="margin:10px 0"></p>
            <div class="note hidden" id="updNotes" style="white-space:pre-wrap"></div>
            <div class="prog hidden" id="updProg" style="margin:10px 0"><i style="width:0"></i></div>
            <div class="row">
              <button class="btn" id="updCheck">Check for updates</button>
              <button class="btn primary hidden" id="updInstall" onclick="installUpdate()">Update now</button>
              <span class="row small muted" style="margin-left:auto;gap:8px">Check automatically<label class="switch"><input type="checkbox" id="updAuto"><i></i></label></span>
            </div>
            <p class="small muted" style="margin-bottom:0">Updates come from the official GitHub page. Cyclone checks the download's fingerprint (SHA-256) before installing, keeps a backup of the old version, then restarts. Fans go back to automatic for a few seconds while it restarts.</p>
          </div>
          <div class="card" style="grid-column:1/-1;display:flex;align-items:center;gap:18px;flex-wrap:wrap;background:linear-gradient(135deg,color-mix(in srgb,#ff5e5b 18%,var(--card)),color-mix(in srgb,#ffdd00 14%,var(--card)))">
            <div style="font-size:42px;line-height:1">☕</div>
            <div style="flex:1;min-width:220px"><h2 style="margin:0 0 4px">Enjoying Cyclone?</h2>
              <div class="muted">Cyclone is free. If it helped your PC, you can buy me a coffee on Ko-fi. Totally optional, and thank you!</div></div>
            <a class="btn big" id="kofiBtn" href="https://ko-fi.com/voltbench" target="_blank" rel="noopener" style="background:#ff5e5b;color:#fff;border:0;text-decoration:none;box-shadow:0 6px 20px rgba(255,94,91,.35)">☕ Support me on Ko-fi</a>
          </div>
          <div class="card" style="grid-column:1/-1">
            <h2>Log</h2><pre class="small muted" id="logBox" style="white-space:pre-wrap;max-height:200px;overflow:auto;margin:0"></pre>
          </div>
        </div>
        <p class="small muted" style="margin-top:18px">Cyclone is provided as is, with no warranty. You agreed to use it at your own risk<span id="agreedAt"></span>.</p>
      </section>
    </main>
  </div>
</div>

<!-- ================= AGREEMENT ================= -->
<div class="overlay" id="agree" style="z-index:95"><div class="modal">
  <div class="row" style="gap:12px;margin-bottom:6px"><svg viewBox="0 0 48 48" style="width:40px;height:40px;color:var(--warn)"><use href="#fan"/></svg><h1 style="margin:0">Before you start</h1></div>
  <p class="sub">Please read this. Cyclone can change how your PC cools itself.</p>
  <div class="note warn" style="line-height:1.6">
    <b>Use at your own risk.</b> Cyclone is free software provided <b>"as is", with no warranty</b>.<br>
    • It changes <b>fan speeds</b>. A fan set too slow can let parts overheat.<br>
    • The <b>AI game tests</b> run your CPU and graphics card at full power and make them hot.<br>
    • It installs a hardware driver (PawnIO) and lighting software (OpenRGB) if you choose to.<br>
    • Changing fans or lighting may not be supported by your PC's maker and could affect your warranty.<br>
    • Safety features (emergency full speed, return to automatic when it closes) help but <b>are not guaranteed</b>.
  </div>
  <p class="small muted">The authors and contributors are not responsible for any damage, overheating, data loss, lost warranty, or other problems that come from using Cyclone. Keep an eye on your temperatures, and if anything seems wrong, press Quit (fans go back to automatic).</p>
  <label class="row" style="margin:16px 0;cursor:pointer"><input type="checkbox" id="agreeChk" style="width:20px;height:20px;accent-color:var(--a1)"><b>I have read this and I agree to use Cyclone at my own risk.</b></label>
  <div class="row" style="justify-content:flex-end"><button class="btn danger" id="agreeNo">I don't agree (quit)</button><button class="btn primary big" id="agreeYes" disabled>I agree</button></div>
</div></div>

<!-- ================= SETUP WIZARD ================= -->
<div class="overlay" id="wizard"><div class="modal">
  <div class="steps" id="wsteps"></div>
  <div class="wstep" data-w="0">
    <h1>Welcome to Cyclone</h1>
    <p class="sub">Setup takes about two minutes. First, pick how it looks. You can change this any time in Settings.</p>
    <h3>Theme</h3>
    <div class="choice" id="wTheme">
      <button data-v="dark"><div class="mini" style="background:#0c1220"><i style="background:#22d3ee"></i><i style="background:#a78bfa"></i><i style="background:#1c2640"></i></div><b>Dark</b><div class="small muted">Neon on black</div></button>
      <button data-v="light"><div class="mini" style="background:#eef2f9"><i style="background:#0891b2"></i><i style="background:#7c3aed"></i><i style="background:#fff"></i></div><b>Light</b><div class="small muted">Clean and bright</div></button>
    </div>
    <h3>Layout</h3>
    <div class="choice" id="wMode">
      <button data-v="easy"><b>Easy</b><div class="small muted">One screen with big buttons: Quiet, Balanced, Turbo, lights and tests.</div></button>
      <button data-v="cool"><b>Cool</b><div class="small muted">Full control: gauges, graphs, fan curves you can drag, per-fan settings.</div></button>
    </div>
    <div class="row" style="justify-content:flex-end"><button class="btn primary big" data-next>Next</button></div>
  </div>
  <div class="wstep" data-w="1">
    <h1>Setting things up</h1>
    <p class="sub">Installing the parts Cyclone needs and the sensor library (LibreHardwareMonitor). This happens automatically.</p>
    <div class="prog"><i id="wProg" style="width:0"></i></div>
    <p id="wProgText" class="muted">Starting...</p>
    <div id="wSetupErr"></div>
    <div class="row" style="justify-content:flex-end"><button class="btn" id="wRetry" style="display:none">Try again</button><button class="btn primary big" data-next id="wSetupNext" disabled>Next</button></div>
  </div>
  <div class="wstep" data-w="2">
    <h1>Sensor driver</h1>
    <p class="sub">To read your CPU temperature and motherboard fans, Windows needs a small signed driver called <b>PawnIO</b>. It is the driver LibreHardwareMonitor uses. Your graphics card works without it.</p>
    <div id="wPawn"></div>
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn" data-next>Skip</button><button class="btn primary big" id="wPawnBtn">Install PawnIO</button></div>
  </div>
  <div class="wstep" data-w="3">
    <h1>Here's what I found</h1>
    <p class="sub" id="wHwSub"></p>
    <div id="wHw"></div>
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn primary big" data-next>Next</button></div>
  </div>
  <div class="wstep" data-w="4">
    <h1>Calibrate fans</h1>
    <p class="sub">Cyclone tests each fan it can control, from top speed down, to learn its real RPM range, the slowest safe speed and which speed sensor belongs to it. Fans will get loud for about 1 minute each. If anything gets hot, it stops and gives control back.</p>
    <div id="wCal"></div>
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn" data-next id="wCalSkip">Skip</button><button class="btn primary big" id="wCalBtn">Calibrate now</button></div>
  </div>
  <div class="wstep" data-w="5">
    <h1>Lights</h1>
    <p class="sub">Cyclone changes RGB colours through <b>OpenRGB</b>, a free program that talks to RGB parts plugged into your PC. Setup installs it and runs it hidden in the background.</p>
    <div id="wRgb"></div>
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn" data-next>Skip</button><button class="btn primary big" id="wRgbBtn">Find my lights</button></div>
  </div>
  <div class="wstep" data-w="6">
    <h1>All set</h1>
    <p class="sub">A couple of last choices.</p>
    <div class="row kv"><span>Desktop shortcut</span><label class="switch"><input type="checkbox" id="wDesk" checked><i></i></label></div>
    <div class="row kv"><span>Start with Windows, so your fan settings work right after you log in</span><label class="switch"><input type="checkbox" id="wAuto" checked><i></i></label></div>
    <div class="row" style="justify-content:flex-end;margin-top:18px"><button class="btn primary big" id="wFinish">Start using Cyclone</button></div>
  </div>
</div></div>

<!-- ================= GAME ================= -->
<div class="overlay" id="game">
  <canvas id="gc"></canvas>
  <div class="hud">
    <div class="box"><span>Time</span><b id="hTime">-</b></div>
    <div class="box"><span>FPS</span><b id="hFps">-</b></div>
    <div class="box"><span>CPU</span><b id="hCpu">-</b></div>
    <div class="box"><span>GPU</span><b id="hGpu">-</b></div>
    <div class="box"><span>AI thoughts / s</span><b id="hOps">-</b></div>
    <div class="box"><span>Fans</span><b id="hFan" style="font-size:15px">-</b></div>
    <button class="stop" id="hStop">Stop (Esc)</button>
  </div>
  <div class="countdown" id="cd"></div>
  <div class="gtitle" id="gTitle"></div>
</div>

<!-- ================= RESULT ================= -->
<div class="overlay" id="result"><div class="modal" id="resBody"></div></div>
<div id="toast"></div>

<script>
"use strict";
// ---------------------------------------------------------------- basics
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
let TOKEN = sessionStorage.getItem("cy_t") || "";
const hm = location.hash.match(/t=([^&]+)/);
if (hm) { TOKEN = decodeURIComponent(hm[1]); sessionStorage.setItem("cy_t", TOKEN); history.replaceState(null, "", "/"); }
let ST = null, PAGE = "dash", wStep = 0, fanIds = "";
const api = async (path, body) => {
  const o = { headers: { "X-Cyclone-Token": TOKEN } };
  if (body !== undefined) { o.method = "POST"; o.body = JSON.stringify(body); o.headers["Content-Type"] = "application/json"; }
  const r = await fetch(path, o);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.status);
  return j;
};
const toast = (m) => { const t = $("#toast"); t.textContent = m; t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("on"), 2600); };
const set = (p) => api("/api/settings", { patch: p }).then(refresh);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const units = () => ST?.settings?.units || "C";
const T = (v, d = 0) => v == null ? "--" : (units() === "F" ? (v * 9 / 5 + 32).toFixed(d) + "°F" : v.toFixed(d) + "°C");
const N = (v, u = "", d = 0) => v == null ? "--" : (+v).toFixed(d) + u;
const tempCol = (t, crit) => t == null ? "var(--muted)" : t < crit - 25 ? "var(--a1)" : t < crit - 12 ? "var(--good)" : t < crit - 4 ? "var(--warn)" : "var(--bad)";

// ---------------------------------------------------------------- gauges
function gauge(el, v, max, label, text, color, det) {
  const pct = v == null ? 0 : Math.max(0, Math.min(1, v / max));
  const R = 80, C = Math.PI * R * 1.5, off = C * (1 - pct);
  if (!el._init) {
    el.innerHTML = `<svg viewBox="0 0 200 170"><defs><linearGradient id="gg${el.id}" x1="0" x2="1"><stop offset="0" stop-color="var(--a1)"/><stop offset="1" stop-color="var(--a3)"/></linearGradient></defs>
      <circle cx="100" cy="100" r="${R}" fill="none" stroke="var(--card2)" stroke-width="14" stroke-linecap="round" stroke-dasharray="${C} 999" transform="rotate(135 100 100)"/>
      <circle class="arc" cx="100" cy="100" r="${R}" fill="none" stroke-width="14" stroke-linecap="round" stroke-dasharray="${C} 999" transform="rotate(135 100 100)" style="transition:stroke-dashoffset .8s,stroke .5s;filter:drop-shadow(0 0 6px currentColor)"/>
      <text class="val" x="100" y="108" text-anchor="middle" font-size="34" font-weight="800" fill="var(--text)"></text>
      <text class="sub2" x="100" y="134" text-anchor="middle" font-size="12" fill="var(--muted)"></text></svg><div class="lbl"></div><div class="det"></div>`;
    el._init = true;
  }
  const a = el.querySelector(".arc");
  a.style.strokeDashoffset = off; a.style.stroke = color; a.style.color = color;
  el.querySelector(".val").textContent = text;
  el.querySelector(".lbl").textContent = label;
  el.querySelector(".det").innerHTML = det || "";
}

// ---------------------------------------------------------------- fan icon helpers
function fanIcon(f) {
  const spin = f.rpm > 50;
  const dur = spin ? Math.max(0.15, Math.min(3, 1200 / f.rpm)) : 0;
  return `<svg class="fanico ${spin ? "spin" : ""}" style="animation-duration:${dur}s;color:${f.kind === "gpu" ? "var(--a3)" : "var(--a1)"}"><use href="#fan"/></svg>`;
}
const KIND = { cpu: "CPU fan", gpu: "Graphics card fan", case: "Case fan", pump: "Pump" };
function fanRows(el, fans) {
  if (!fans.length) { el.innerHTML = `<p class="muted">No fan speed sensors found yet.${ST.backend === "none" ? " Finish setup to load the sensor library." : ""}</p>`; return; }
  el.innerHTML = fans.map(f => {
    const pct = f.max_rpm ? f.rpm / f.max_rpm * 100 : Math.min(100, (f.rpm || 0) / 30);
    return `<div class="fanrow">${fanIcon(f)}<div style="flex:1;min-width:0"><div class="nm">${esc(f.name)}</div>
      <div class="small muted">${KIND[f.kind] || f.kind}${f.controllable ? (f.software ? " · Cyclone " + N(f.duty, "%") : " · automatic") : " · read only"}</div>
      <div class="bar"><i style="width:${pct}%"></i></div></div><div class="rpm">${f.rpm == null ? "--" : f.rpm.toLocaleString()} <span class="small muted">RPM</span></div></div>`;
  }).join("");
}

// ---------------------------------------------------------------- presets
const PRESETS = [
  ["auto", "Auto", "BIOS decides", 0], ["quiet", "Quiet", "Low noise", 1], ["balanced", "Balanced", "Best mix", 2],
  ["turbo", "Turbo", "Faster fans", 3], ["max", "Max", "Full speed", 4]];
function presetHtml(cur) {
  return PRESETS.map(([k, n, s, lv]) => `<button class="preset ${cur === k ? "on" : ""}" data-prof="${k}">
    <svg viewBox="0 0 48 48" style="color:${["var(--muted)", "var(--a1)", "var(--good)", "var(--a2)", "var(--a3)"][lv]}"><use href="#fan"/></svg>${n}<small>${s}</small></button>`).join("");
}
document.addEventListener("click", e => {
  const b = e.target.closest("[data-prof]");
  if (b) api("/api/profile", { profile: b.dataset.prof, all: ST.settings.ui_mode === "easy" }).then(() => { toast(b.textContent.trim().split("\n")[0] + " fans"); refresh(); });
});

// ---------------------------------------------------------------- layout, theme
function applyLook() {
  const s = ST.settings;
  document.body.dataset.theme = s.theme; document.body.dataset.mode = s.ui_mode;
  $("#themeBtn use").setAttribute("href", s.theme === "dark" ? "#i-sun" : "#i-moon");
  $$("#modeSeg button").forEach(b => b.classList.toggle("on", b.dataset.m === s.ui_mode));
  showPage(s.ui_mode === "easy" ? "easy" : (PAGE === "easy" ? "dash" : PAGE));
}
function showPage(p) {
  if (PAGE !== p) $("#main").scrollTop = 0;
  PAGE = p;
  $$(".page").forEach(x => x.classList.toggle("on", x.id === "p-" + p));
  $$("#side button").forEach(b => b.classList.toggle("on", b.dataset.p === p));
  render();
}
$("#modeSeg").onclick = e => { const b = e.target.closest("button"); if (b) set({ ui_mode: b.dataset.m }); };
$("#themeBtn").onclick = () => set({ theme: ST.settings.theme === "dark" ? "light" : "dark" });
$("#side").onclick = e => { const b = e.target.closest("button[data-p]"); if (b) showPage(b.dataset.p); };

// ---------------------------------------------------------------- render
function pills() {
  const p = [];
  p.push(ST.sim ? ["warn", "Demo mode (pretend PC)"] : ST.admin ? ["ok", "Admin"] : ["warn", "No admin: fewer sensors"]);
  p.push(ST.backend === "none" ? ["bad", "Sensors not loaded"] : ["ok", ST.backend === "Simulator" ? "Sim sensors" : "Sensors on"]);
  const nc = ST.fans.filter(f => f.controllable).length;
  p.push([nc ? "ok" : "warn", nc + " fan" + (nc === 1 ? "" : "s") + " controllable"]);
  p.push([ST.openrgb.status.startsWith("connected") ? "ok" : "", ST.openrgb.status.startsWith("connected") ? "Lights linked" : "Lights off"]);
  $("#pills").innerHTML = p.map(([c, t]) => `<span class="pill ${c}"><i></i>${esc(t)}</span>`).join("");
}

function render() {
  if (!ST) return;
  const m = ST.metrics || {}, s = ST.settings, lim = s.limits;
  pills();
  $("#sideInfo").innerHTML = `${esc(ST.system.model || "")}<br>Cyclone ${ST.version}`;
  if (PAGE === "easy") renderEasy(m, s, lim);
  if (PAGE === "dash") renderDash(m, s, lim);
  if (PAGE === "fans") renderFans();
  if (PAGE === "light") renderLight();
  if (PAGE === "games") renderGames();
  if (PAGE === "settings") renderSettings();
}

function profNote(s) {
  const p = s.profile, nc = ST.fans.filter(f => f.controllable).length;
  if (!nc) return "Your PC's BIOS is in charge of the fans (see Fans page)";
  return p === "auto" ? "BIOS / graphics driver control" : `${nc} fan${nc > 1 ? "s" : ""} following ${p}` + (s.boost ? ` +${s.boost}%` : "");
}

function renderEasy(m, s, lim) {
  $("#easyHello").textContent = ST.system.model ? ST.system.model.replace(/\s*\(sim\)/, "") : "Your PC";
  $("#easySys").textContent = [m.cpu_name, m.gpu_name].filter(Boolean).join("  ·  ");
  gauge($("#eg-cpu"), m.cpu_temp, 100, "CPU", T(m.cpu_temp), tempCol(m.cpu_temp, lim.cpu_crit),
    `${N(m.cpu_load, "%")} busy · ${N(m.cpu_power, " W")}`);
  gauge($("#eg-gpu"), m.gpu_temp, 100, "Graphics card", T(m.gpu_temp), tempCol(m.gpu_temp, lim.gpu_crit),
    `${N(m.gpu_load, "%")} busy · ${N(m.gpu_power, " W")}`);
  fanRows($("#easyFans"), ST.fans.map(withMax));
  const pr = $("#easyPresets"); const k = s.profile + s.boost;
  if (pr._k !== k) { pr.innerHTML = presetHtml(s.profile); pr._k = k; }
  $("#easyProfNote").textContent = profNote(s);
  syncRange("#boostE", s.boost); $("#boostVal").textContent = "+" + s.boost + "%";
  renderEasyRgb(s.rgb);
  if (!$("#easyTests")._done) { $("#easyTests").innerHTML = testCards(true); $("#easyTests")._done = 1; }
  const h = (s.history || []).slice(-1)[0];
  $("#easyLast").innerHTML = h ? `Last test: <b>${esc(h.tier)}</b>, score <b>${h.score}</b>, CPU max ${T(h.cpu_temp_max)}, GPU max ${T(h.gpu_temp_max)}` : "";
}
const withMax = f => ({ ...f, max_rpm: f.calib && f.calib.max_rpm });
function syncRange(sel, v) { const el = $(sel); if (document.activeElement !== el) el.value = v; }
$("#boostE").oninput = $("#boostC").oninput = e => { $("#boostVal").textContent = $("#boostVal2").textContent = "+" + e.target.value + "%"; };
$("#boostE").onchange = $("#boostC").onchange = e => api("/api/boost", { value: +e.target.value }).then(refresh);

const SW = ["#ff1f3d", "#ff7a00", "#ffd400", "#22e55a", "#00e5ff", "#2f6bff", "#a33bff", "#ff2bd6", "#ffffff"];
function renderEasyRgb(rgb) {
  const fx = [["solid", "Solid"], ["multi", "Multi"], ["rainbow", "RGB"], ["breathe", "Breathe"], ["off", "Off"]];
  const k = JSON.stringify(rgb);
  if ($("#easyFx")._k !== k) {
    $("#easyFx").innerHTML = fx.map(([v, n]) => `<button class="chip ${rgb.effect === v ? "on" : ""}" data-efx="${v}">${n}</button>`).join("");
    $("#easySw").innerHTML = SW.map(c => `<button class="sw ${rgb.colors[0]?.toLowerCase() === c && ["solid", "breathe"].includes(rgb.effect) ? "on" : ""}" style="background:${c}" data-sw="${c}"></button>`).join("");
    $("#easyFx")._k = k;
  }
  syncRange("#easyBr", rgb.brightness);
  const ok = ST.openrgb.status.startsWith("connected");
  $("#easyRgbTag").textContent = ok ? (ST.openrgb.devices.length + " RGB device(s)") : "not linked";
  $("#easyRgbTag").className = "tag " + (ok && ST.openrgb.devices.length ? "ok" : "warn");
  $("#easyRgbHelp").innerHTML = ok && ST.openrgb.devices.length ? "" :
    `<div class="note warn small">Lights aren't linked yet. <button class="linkish" onclick="findLights()">Find my lights</button></div>`;
}
document.addEventListener("click", e => {
  const f = e.target.closest("[data-efx]"), w = e.target.closest("[data-sw]");
  if (f) {
    const body = { effect: f.dataset.efx };
    if (f.dataset.efx === "multi" && ST.settings.rgb.colors.length < 2) body.colors = ["#00e5ff", "#ff2bd6", "#7c4dff"];
    api("/api/rgb", body).then(refresh);
  }
  if (w) {
    const eff = ["solid", "breathe", "spin"].includes(ST.settings.rgb.effect) ? ST.settings.rgb.effect : "solid";
    api("/api/rgb", { effect: eff, colors: [w.dataset.sw, ...ST.settings.rgb.colors.slice(1)] }).then(refresh);
  }
});
$("#easyBr").onchange = e => api("/api/rgb", { brightness: +e.target.value }).then(refresh);

function renderDash(m, s, lim) {
  gauge($("#g-cpu"), m.cpu_temp, 100, "CPU temp", T(m.cpu_temp), tempCol(m.cpu_temp, lim.cpu_crit), esc(m.cpu_name || ""));
  gauge($("#g-gpu"), m.gpu_temp, 100, "GPU temp", T(m.gpu_temp), tempCol(m.gpu_temp, lim.gpu_crit), esc(m.gpu_name || ""));
  gauge($("#g-cl"), m.cpu_load, 100, "CPU busy", N(m.cpu_load, "%"), "var(--a1)", `${N(m.cpu_clock, " MHz")}`);
  gauge($("#g-gl"), m.gpu_load, 100, "GPU busy", N(m.gpu_load, "%"), "var(--a3)", `${N(m.gpu_clock, " MHz")}`);
  $("#details").innerHTML = [
    ["CPU power", N(m.cpu_power, " W", 1)], ["GPU power", N(m.gpu_power, " W", 1)],
    ["GPU hot spot", T(m.gpu_hotspot)], ["CPU clock", N(m.cpu_clock, " MHz")], ["GPU clock", N(m.gpu_clock, " MHz")],
    ["Sensor source", ST.backend + (ST.backend === "LibreHardwareMonitor" && !ST.pawnio ? " (no PawnIO: CPU temp hidden)" : "")]]
    .map(([a, b]) => `<div class="kv"><span>${a}</span><b>${b}</b></div>`).join("");
  const pr = $("#dashPresets"); if (pr._k !== s.profile) { pr.innerHTML = presetHtml(s.profile); pr._k = s.profile; }
  syncRange("#boostC", s.boost); $("#boostVal2").textContent = "+" + s.boost + "%";
  fanRows($("#dashFans"), ST.fans.map(withMax));
  drawChart($("#chartT"), ST.history, lim);
}

function drawChart(cv, h, lim) {
  const dpr = devicePixelRatio || 1, W = cv.clientWidth, H = cv.clientHeight;
  cv.width = W * dpr; cv.height = H * dpr;
  const g = cv.getContext("2d"); g.scale(dpr, dpr);
  const cs = getComputedStyle(document.body);
  const lo = 20, hi = 100, y = v => H - 16 - (v - lo) / (hi - lo) * (H - 26);
  g.strokeStyle = cs.getPropertyValue("--line"); g.fillStyle = cs.getPropertyValue("--muted"); g.font = "11px sans-serif"; g.lineWidth = 1;
  for (let v = 30; v <= 90; v += 20) { g.beginPath(); g.moveTo(34, y(v)); g.lineTo(W, y(v)); g.stroke(); g.fillText(T(v), 0, y(v) + 4); }
  const line = (arr, col) => {
    const n = arr.length; if (n < 2) return;
    g.beginPath(); let started = false;
    arr.forEach((v, i) => { if (v == null) return; const x = 34 + (W - 34) * i / (179); started ? g.lineTo(x, y(v)) : (g.moveTo(x, y(v)), started = true); });
    g.strokeStyle = col; g.lineWidth = 2.2; g.shadowColor = col; g.shadowBlur = 8; g.stroke(); g.shadowBlur = 0;
  };
  const pad = a => Array(Math.max(0, 180 - a.length)).fill(null).concat(a);
  line(pad(h.cpu || []), cs.getPropertyValue("--a1")); line(pad(h.gpu || []), cs.getPropertyValue("--a3"));
}

// ---------------------------------------------------------------- fans page
function renderFans() {
  const notes = [];
  const nc = ST.fans.filter(f => f.controllable).length;
  const board = ST.fans.filter(f => f.kind !== "gpu" && f.controllable).length;
  const hp = /hp|hewlett/i.test(ST.system.maker || "");
  if (ST.backend === "none") notes.push(`<div class="note bad">The sensor library isn't loaded. ${ST.lhm_error ? esc(ST.lhm_error) + ". " : ""}<button class="linkish" onclick="openWizard(1)">Run setup</button></div>`);
  else if (!ST.pawnio && !ST.sim) notes.push(`<div class="note warn">PawnIO driver isn't installed, so CPU temperature and motherboard fans are hidden. <button class="linkish" onclick="installPawn()">Install PawnIO</button></div>`);
  if (ST.backend !== "none" && !board) notes.push(`<div class="note warn"><b>Your motherboard doesn't let software change the CPU or case fans.</b> ${hp ? "HP Victus and OMEN desktops lock these fans to the BIOS. " : ""}Cyclone still shows their speed, and it can control your graphics card fans.<br>
    To make the CPU fan faster on ${hp ? "your HP" : "this PC"}: ${hp ? "open <b>OMEN Gaming Hub</b> > Performance and pick Performance mode, or " : ""}restart into the BIOS (press <b>F10</b> while it starts) and look under Advanced for an idle fan speed setting, then raise it. The Turbo profile here still speeds up every fan that allows it.</div>`);
  $("#fanNotes").innerHTML = notes.join("");
  renderCalBox($("#calBox"), true);
  $("#calAll").disabled = !nc || calRunning();
  const ids = ST.fans.map(f => f.id).join("|");
  if (ids !== fanIds) { fanIds = ids; buildFanCards(); }
  ST.fans.forEach(updateFanCard);
}
const calRunning = () => !!(ST.jobs.calibrate && ST.jobs.calibrate.running);
function renderCalBox(el, hideWhenIdle) {
  const j = ST.jobs.calibrate;
  if (!j) { el.classList.toggle("hidden", hideWhenIdle); el.innerHTML = ""; return; }
  el.classList.remove("hidden");
  el.innerHTML = `<div class="row" style="justify-content:space-between"><b>${j.running ? "Calibrating..." : j.error ? "Calibration stopped" : "Calibration finished"}</b>
     ${j.running ? `<button class="btn small" onclick="api('/api/calibrate/cancel',{})">Cancel</button>` : ""}</div>
     <div class="prog" style="margin:10px 0"><i style="width:${j.progress || 0}%"></i></div><div class="${j.error ? "" : "muted"} small" style="color:${j.error ? "var(--bad)" : ""}">${esc(j.text)}</div>`;
}
$("#calAll").onclick = () => api("/api/calibrate", { ids: [] }).then(() => { toast("Calibrating, fans will get loud"); refresh(); });

function buildFanCards() {
  $("#fanCards").innerHTML = ST.fans.map(f => `
  <div class="card fancard" data-fid="${esc(f.id)}">
    <div class="head">${fanIcon(f)}<div style="flex:1"><input value="${esc(f.name)}" data-k="label" title="Rename">
      <div class="small muted">${esc(f.hw)} · ${esc(f.raw_name)}</div></div>
      <div style="text-align:right"><div class="big-num" style="font-size:24px" data-v="rpm">--</div><div class="small muted">RPM</div></div></div>
    <div class="grid g2" style="gap:10px">
      <div class="field"><label>This fan is</label><select data-k="role">${Object.entries(KIND).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></div>
      ${f.controllable ? `<div class="field"><label>Control</label><select data-k="mode">
        <option value="profile">Follow profile</option><option value="custom">My curve</option><option value="fixed">Fixed speed</option><option value="auto">Automatic (BIOS)</option></select></div>`
      : `<div class="field"><label>Control</label><div class="tag warn" style="padding:8px">Read only: BIOS controls it</div></div>`}
    </div>
    ${f.controllable ? `
    <div class="fixedbox field"><label>Speed <span class="muted" data-v="fixedv"></span></label><input type="range" min="0" max="100" data-k="fixed"></div>
    <div class="curvewrap"><div class="row" style="justify-content:space-between;margin-bottom:6px"><b class="small">Temperature → fan speed</b>
      <div class="row small"><span class="muted">Follows</span><select data-k="source" style="padding:4px 6px"><option value="">Auto</option><option value="cpu">CPU temp</option><option value="gpu">GPU temp</option><option value="max">Hottest</option></select></div></div>
      <div class="curvebox"><canvas data-curve></canvas></div><div class="small muted" style="margin-top:4px">Drag the dots. Double-click adds one, right-click removes one.</div></div>
    <div class="row" style="justify-content:space-between;margin-top:12px"><div class="small muted" data-v="cal"></div>
      <button class="btn small" data-cal>Calibrate this fan</button></div>
    <svg data-calchart viewBox="0 0 300 70" style="width:100%;height:70px;margin-top:6px"></svg>` : ""}
  </div>`).join("");
  $$(".fancard").forEach(card => {
    const id = card.dataset.fid;
    const f = () => ST.fans.find(x => x.id === id);
    card.querySelectorAll("[data-k]").forEach(inp => {
      const k = inp.dataset.k;
      const send = () => {
        let v = inp.value;
        if (k === "fixed") v = +v;
        if (k === "source" && !v) v = null;
        const body = { id, [k]: v };
        if (k === "fixed") body.mode = "fixed";
        api("/api/fan", body).then(refresh);
      };
      if (k === "fixed") { inp.oninput = () => card.querySelector('[data-v=fixedv]').textContent = inp.value + "%"; inp.onchange = send; }
      else if (k === "label") inp.onchange = send;
      else inp.onchange = send;
    });
    const cb = card.querySelector("[data-cal]"); if (cb) cb.onclick = () => api("/api/calibrate", { ids: [id] }).then(() => { toast("Calibrating " + f().name); refresh(); });
    const cv = card.querySelector("[data-curve]"); if (cv) curveEditor(cv, id);
  });
}
function updateFanCard(f) {
  const card = $(`.fancard[data-fid="${CSS.escape(f.id)}"]`); if (!card) return;
  card.querySelector("[data-v=rpm]").textContent = f.rpm == null ? "--" : f.rpm.toLocaleString();
  const ico = card.querySelector(".fanico"); const spin = f.rpm > 50;
  ico.classList.toggle("spin", spin); ico.style.animationDuration = spin ? Math.max(.15, Math.min(3, 1200 / f.rpm)) + "s" : "";
  const sel = (k, v) => { const el = card.querySelector(`[data-k=${k}]`); if (el && document.activeElement !== el) el.value = v ?? ""; };
  sel("role", f.kind); sel("mode", f.mode); sel("source", f.source || "");
  const lab = card.querySelector("[data-k=label]"); if (document.activeElement !== lab) lab.value = f.name;
  if (!f.controllable) return;
  sel("fixed", f.fixed); card.querySelector("[data-v=fixedv]").textContent = Math.round(f.fixed) + "%";
  card.querySelector(".fixedbox").classList.toggle("hidden", f.mode !== "fixed");
  card.querySelector(".curvewrap").classList.toggle("hidden", f.mode !== "custom");
  const c = f.calib;
  card.querySelector("[data-v=cal]").innerHTML = f.calibrating ? "<b>Calibrating now...</b>" : c && c.ok ?
    `Calibrated: up to <b>${c.max_rpm} RPM</b>, safe minimum ${c.min_safe}%${c.stop_duty != null ? `, stops below ${c.stop_duty + 5}%` : ""}` :
    c && !c.ok ? `<span style="color:var(--warn)">No speed signal found for this fan</span>` : "Not calibrated yet";
  card.querySelector("[data-cal]").disabled = calRunning();
  const svg = card.querySelector("[data-calchart]");
  if (c && c.ok && c.points && svg._k !== c.when) {
    svg._k = c.when;
    const pts = c.points.map(([d, r]) => `${10 + d * 2.8},${64 - r / c.max_rpm * 56}`).join(" ");
    svg.innerHTML = `<polyline points="${pts}" fill="none" stroke="var(--a1)" stroke-width="2"/>` +
      c.points.map(([d, r]) => `<circle cx="${10 + d * 2.8}" cy="${64 - r / c.max_rpm * 56}" r="2.5" fill="var(--a2)"/>`).join("") +
      `<text x="10" y="10" font-size="9" fill="var(--muted)">speed vs RPM (0% → 100%)</text>`;
  } else if (!(c && c.ok)) svg.innerHTML = "";
  const cv = card.querySelector("[data-curve]"); if (cv && cv._draw && !cv._drag) cv._draw(f.curve);
}
function curveEditor(cv, id) {
  let pts = null, drag = -1;
  const tx = t => 30 + (t - 20) / 80 * (cv.clientWidth - 40), ty = d => cv.clientHeight - 20 - d / 100 * (cv.clientHeight - 30);
  const ft = x => 20 + (x - 30) / (cv.clientWidth - 40) * 80, fd = y => (cv.clientHeight - 20 - y) / (cv.clientHeight - 30) * 100;
  const draw = (c) => {
    if (c && !cv._drag) pts = c.map(p => [...p]);
    if (!pts) return;
    const dpr = devicePixelRatio || 1; cv.width = cv.clientWidth * dpr; cv.height = cv.clientHeight * dpr;
    const g = cv.getContext("2d"); g.scale(dpr, dpr);
    const cs = getComputedStyle(document.body);
    g.strokeStyle = cs.getPropertyValue("--line"); g.fillStyle = cs.getPropertyValue("--muted"); g.font = "10px sans-serif";
    for (let t = 20; t <= 100; t += 20) { g.beginPath(); g.moveTo(tx(t), 10); g.lineTo(tx(t), cv.clientHeight - 20); g.stroke(); g.fillText(T(t), tx(t) - 10, cv.clientHeight - 6); }
    for (let d = 0; d <= 100; d += 25) { g.beginPath(); g.moveTo(30, ty(d)); g.lineTo(cv.clientWidth - 10, ty(d)); g.stroke(); g.fillText(d + "%", 2, ty(d) + 3); }
    const s = [...pts].sort((a, b) => a[0] - b[0]);
    const grad = g.createLinearGradient(0, 0, cv.clientWidth, 0); grad.addColorStop(0, cs.getPropertyValue("--a1")); grad.addColorStop(1, cs.getPropertyValue("--a3"));
    g.strokeStyle = grad; g.lineWidth = 2.5; g.beginPath(); s.forEach((p, i) => i ? g.lineTo(tx(p[0]), ty(p[1])) : g.moveTo(tx(p[0]), ty(p[1]))); g.stroke();
    s.forEach(p => { g.beginPath(); g.arc(tx(p[0]), ty(p[1]), 6, 0, 7); g.fillStyle = cs.getPropertyValue("--bg2"); g.fill(); g.lineWidth = 2.5; g.strokeStyle = cs.getPropertyValue("--a1"); g.stroke(); });
    const f = ST.fans.find(x => x.id === id), m = ST.metrics;
    const src = (f && f.source) || (f && f.kind === "gpu" ? "gpu" : "cpu"); const t = src === "gpu" ? m.gpu_temp : src === "max" ? Math.max(m.cpu_temp || 0, m.gpu_temp || 0) : m.cpu_temp;
    if (t != null) { g.strokeStyle = cs.getPropertyValue("--warn"); g.setLineDash([4, 4]); g.beginPath(); g.moveTo(tx(t), 10); g.lineTo(tx(t), cv.clientHeight - 20); g.stroke(); g.setLineDash([]); }
  };
  cv._draw = draw;
  const pos = e => { const r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const hit = (x, y) => pts.findIndex(p => Math.hypot(tx(p[0]) - x, ty(p[1]) - y) < 10);
  const save = () => api("/api/fan", { id, curve: pts.map(p => [Math.round(p[0]), Math.round(p[1])]), mode: "custom" }).then(refresh);
  cv.onmousedown = e => { const [x, y] = pos(e); drag = hit(x, y); cv._drag = drag >= 0; };
  cv.onmousemove = e => { if (drag < 0) return; const [x, y] = pos(e); pts[drag] = [Math.max(20, Math.min(100, ft(x))), Math.max(0, Math.min(100, fd(y)))]; draw(); };
  window.addEventListener("mouseup", () => { if (drag >= 0) { drag = -1; cv._drag = false; save(); } });
  cv.ondblclick = e => { const [x, y] = pos(e); if (pts.length < 8) { pts.push([ft(x), fd(y)]); draw(); save(); } };
  cv.oncontextmenu = e => { e.preventDefault(); const [x, y] = pos(e); const i = hit(x, y); if (i >= 0 && pts.length > 2) { pts.splice(i, 1); draw(); save(); } };
}

// ---------------------------------------------------------------- lighting
const FX = [["solid", "Solid"], ["multi", "Multi colour"], ["rainbow", "RGB rainbow"], ["cycle", "Colour cycle"], ["breathe", "Breathe"], ["spin", "Spin"], ["temp", "Temperature"], ["off", "Off"]];
function hexRgb(h) { h = h.replace("#", ""); return [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)); }
function hsv(h) { h = ((h % 1) + 1) % 1; const i = Math.floor(h * 6), f = h * 6 - i, q = 1 - f; return [[1, f, 0], [q, 1, 0], [0, 1, f], [0, q, 1], [f, 0, 1], [1, 0, q]][i % 6].map(x => x * 255); }
function frame(cfg, n, t, temp) {
  const cols = (cfg.colors.length ? cfg.colors : ["#ffffff"]).map(hexRgb), br = cfg.brightness / 100, sp = cfg.speed;
  return Array.from({ length: n }, (_, i) => {
    let c;
    switch (cfg.effect) {
      case "off": c = [0, 0, 0]; break;
      case "solid": c = cols[0]; break;
      case "multi": c = cols[Math.floor(i * cols.length / n)]; break;
      case "rainbow": c = hsv(i / n + t * sp * .05); break;
      case "cycle": c = hsv(t * sp * .03); break;
      case "breathe": { const k = (Math.sin(t * sp * .6) + 1) / 2; c = cols[Math.floor(t * sp * .6 / (2 * Math.PI)) % cols.length].map(x => x * (.08 + .92 * k)); } break;
      case "spin": { const p = (t * sp * .8) % n; let d = Math.abs(i - p); d = Math.min(d, n - d); c = cols[0].map(x => x * Math.max(0, 1 - d / 2.5)); } break;
      case "temp": { const x = Math.max(0, Math.min(1, ((temp || 40) - 35) / 50)); c = hsv(.62 * (1 - x)); } break;
      default: c = cols[0];
    }
    return c.map(x => Math.round(x * br));
  });
}
function renderLight() {
  const rgb = ST.settings.rgb;
  const k = JSON.stringify(rgb);
  if ($("#fxChips")._k !== k) {
    $("#fxChips")._k = k;
    $("#fxChips").innerHTML = FX.map(([v, n]) => `<button class="chip ${rgb.effect === v ? "on" : ""}" data-efx="${v}">${n}</button>`).join("");
    const needs = { solid: 1, breathe: 3, spin: 1, multi: 6 }[rgb.effect];
    $("#colorRow").innerHTML = !needs ? `<span class="muted small">${rgb.effect === "temp" ? "Blue when cool, green, yellow, red when hot (CPU temperature)." : rgb.effect === "off" ? "Lights off." : "This effect makes its own colours."}</span>` :
      rgb.colors.slice(0, needs).map((c, i) => `<label style="position:relative"><input type="color" value="${c}" data-ci="${i}" style="width:54px;height:54px;border:0;padding:0;background:none;border-radius:14px;cursor:pointer"></label>`).join("") +
      (rgb.colors.length < needs ? `<button class="btn" data-addc>+ colour</button>` : "") +
      (rgb.colors.length > 1 && needs > 1 ? `<button class="btn" data-remc>−</button>` : "");
    $$("[data-ci]").forEach(inp => inp.onchange = () => { const cs = [...rgb.colors]; cs[+inp.dataset.ci] = inp.value; api("/api/rgb", { colors: cs }).then(refresh); });
    const a = $("[data-addc]"); if (a) a.onclick = () => api("/api/rgb", { colors: [...rgb.colors, SW[(rgb.colors.length * 3) % SW.length]] }).then(refresh);
    const r = $("[data-remc]"); if (r) r.onclick = () => api("/api/rgb", { colors: rgb.colors.slice(0, -1) }).then(refresh);
  }
  syncRange("#lBr", rgb.brightness); syncRange("#lSp", rgb.speed);
  $("#brV").textContent = rgb.brightness + "%"; $("#spV").textContent = rgb.speed;
  const o = ST.openrgb, ok = o.status.startsWith("connected");
  $("#orgbTag").textContent = ok ? "OpenRGB linked" : o.installed ? "OpenRGB not running" : "OpenRGB not installed";
  $("#orgbTag").className = "tag " + (ok ? "ok" : "warn");
  $("#orgbList").innerHTML = ok ? (o.devices.length ? o.devices.map(d => `<div class="kv"><span>${esc(d.name)}</span><b>${d.leds} LEDs</b></div>`).join("") :
    `<p class="muted">OpenRGB is running but found no RGB parts it can control.</p>`) : `<p class="muted">${esc(o.status)}</p>`;
  const j = ST.jobs.openrgb;
  $("#orgbFind").disabled = j && j.running;
  $("#orgbLog").textContent = j ? (j.running ? "⏳ " : j.error ? "⚠ " : "✓ ") + j.text : "";
  $("#ringNote").textContent = ok && o.devices.length ? "Preview of your lights" : "Preview (lights not linked yet)";
  $("#rgbExplain").innerHTML = `<b>About your 4-pin cooler:</b> the 4-pin plug (black, yellow, green, blue wires) only sets the fan's <i>speed</i>, so Cyclone uses it on the Fans page.
    Colours come through a separate RGB cable on the cooler, usually a <b>3-pin 5V ARGB</b> plug (one pin missing) or a <b>4-pin 12V RGB</b> plug, going into an RGB header on the motherboard.
    If that cable is plugged in, press <b>Find my lights</b>. If your cooler has no RGB cable, its LEDs run off the fan power and have one fixed colour that software can't change.`;
}
function findLights() { api("/api/rgb/setup", {}).then(() => { toast("Looking for your lights..."); refresh(); }); }
$("#orgbFind").onclick = findLights;
$("#lBr").onchange = e => api("/api/rgb", { brightness: +e.target.value }).then(refresh);
$("#lSp").onchange = e => api("/api/rgb", { speed: +e.target.value }).then(refresh);
// animated ring preview
(function ring() {
  const N = 16, wrap = $("#ringWrap");
  wrap.innerHTML = `<svg viewBox="0 0 220 220"><circle cx="110" cy="110" r="88" fill="none" stroke="var(--card2)" stroke-width="20"/>
    <g>${Array.from({ length: N }, (_, i) => { const a = i / N * Math.PI * 2 - Math.PI / 2; return `<circle data-led="${i}" cx="${110 + Math.cos(a) * 88}" cy="${110 + Math.sin(a) * 88}" r="9"/>`; }).join("")}</g>
    <use href="#fan" x="72" y="72" width="76" height="76" style="color:var(--muted)"/></svg>`;
  const leds = [...wrap.querySelectorAll("[data-led]")], t0 = performance.now();
  const tick = () => {
    if (ST && PAGE === "light") {
      const fr = frame(ST.settings.rgb, N, (performance.now() - t0) / 1000, ST.metrics.cpu_temp);
      fr.forEach((c, i) => { const col = `rgb(${c})`; leds[i].setAttribute("fill", c.every(x => x < 6) ? "var(--card2)" : col); leds[i].style.filter = `drop-shadow(0 0 6px ${col})`; });
    }
    requestAnimationFrame(tick);
  };
  tick();
})();

// ---------------------------------------------------------------- games page
const TIER_INFO = {
  light: { name: "Drone Swarm", lvl: "LIGHT", desc: "A few hundred AI drones over a glowing nebula. Easy warm-up." },
  medium: { name: "Neon City", lvl: "MEDIUM", desc: "Thousands of drones on half your CPU cores, flying a 3D neon city." },
  heavy: { name: "Storm Core", lvl: "HEAVY", desc: "Every CPU core thinking, plus a 3D fractal storm. Full stress." }
};
function testCards(small) {
  return Object.entries(TIER_INFO).map(([k, v]) => `<button class="test ${k}" data-test="${k}" ${small ? 'style="min-height:110px"' : ""}><span class="lvl">${v.lvl}</span><b>${v.name}</b>${small ? "" : `<span>${v.desc}</span>`}</button>`).join("");
}
document.addEventListener("click", e => { const b = e.target.closest("[data-test]"); if (b) runGame(b.dataset.test); });
function renderGames() {
  if (!$("#coolTests")._done) { $("#coolTests").innerHTML = testCards(false); $("#coolTests")._done = 1; }
  $$("#lenSeg button").forEach(b => b.classList.toggle("on", +b.dataset.s === ST.settings.test.seconds));
  const h = (ST.settings.history || []).slice().reverse();
  const k = h.length + (h[0] && h[0].when);
  if ($("#hist")._k === k) return; $("#hist")._k = k;
  $("#hist").innerHTML = h.length ? `<table><tr><th>When</th><th>Game</th><th>Score</th><th>CPU</th><th>GPU</th><th>FPS</th><th>CPU max</th><th>GPU max</th><th>Fans</th></tr>` +
    h.map(r => `<tr><td>${esc(r.when)}</td><td>${TIER_INFO[r.tier]?.name || r.tier}</td><td><b>${r.score}</b></td><td>${r.cpu_score}</td><td>${r.gpu_score}</td><td>${r.avg_fps}</td>
      <td style="color:${tempCol(r.cpu_temp_max, ST.settings.limits.cpu_crit)}">${T(r.cpu_temp_max)}</td><td style="color:${tempCol(r.gpu_temp_max, ST.settings.limits.gpu_crit)}">${T(r.gpu_temp_max)}</td><td>${esc(r.profile)}</td></tr>`).join("") + "</table>"
    : `<p class="muted">No tests yet. Pick a game above.</p>`;
}
$("#lenSeg").onclick = e => { const b = e.target.closest("button"); if (b) set({ test: { seconds: +b.dataset.s } }); };
$("#histClear").onclick = () => api("/api/history/clear", {}).then(refresh);

// ---------------------------------------------------------------- settings page
function segSync(sel, v) { $$(sel + " button").forEach(b => b.classList.toggle("on", b.dataset.v === v)); }
function renderSettings() {
  const s = ST.settings;
  renderUpdate();
  $("#agreedAt").textContent = s.agreed_at ? " on " + s.agreed_at : "";
  segSync("#setTheme", s.theme); segSync("#setMode", s.ui_mode); segSync("#setUnits", s.units);
  if (document.activeElement !== $("#setAuto")) $("#setAuto").checked = s.autostart;
  if (document.activeElement !== $("#setDesk")) $("#setDesk").checked = s.desktop_shortcut;
  syncRange("#cpuCrit", s.limits.cpu_crit); syncRange("#gpuCrit", s.limits.gpu_crit);
  $("#cpuCritV").textContent = T(s.limits.cpu_crit); $("#gpuCritV").textContent = T(s.limits.gpu_crit);
  const ok = (b, t) => `<div class="kv"><span>${t}</span><b class="tag ${b ? "ok" : "warn"}">${b ? "ready" : "missing"}</b></div>`;
  $("#setParts").innerHTML = ok(!ST.pip_missing.length, "Python parts" + (ST.pip_missing.length ? " (" + ST.pip_missing.join(", ") + ")" : "")) +
    ok(ST.lhm_present, "Sensor library (LibreHardwareMonitor)") + ok(ST.pawnio, "PawnIO driver (CPU temp, board fans)") +
    ok(ST.openrgb.installed, "OpenRGB (lights)") + ok(ST.admin, "Running as admin");
  const lb = $("#logBox"); const atBottom = lb.scrollTop + lb.clientHeight >= lb.scrollHeight - 5;
  lb.textContent = ST.log.join("\n"); if (atBottom) lb.scrollTop = lb.scrollHeight;
}
$("#setTheme").onclick = e => { const b = e.target.closest("button"); if (b) set({ theme: b.dataset.v }); };
$("#setMode").onclick = e => { const b = e.target.closest("button"); if (b) set({ ui_mode: b.dataset.v }); };
$("#setUnits").onclick = e => { const b = e.target.closest("button"); if (b) set({ units: b.dataset.v }); };
$("#cpuCrit").onchange = e => set({ limits: { cpu_crit: +e.target.value } });
$("#gpuCrit").onchange = e => set({ limits: { gpu_crit: +e.target.value } });
$("#setApplyStart").onclick = () => api("/api/setup/shortcuts", { desktop: $("#setDesk").checked, autostart: $("#setAuto").checked }).then(r => { $("#setStartMsg").textContent = r.msg; refresh(); });
$("#setRerun").onclick = () => openWizard(0);
$("#setRestart").onclick = () => api("/api/sensors/restart", {}).then(() => { fanIds = ""; toast("Sensors restarted"); refresh(); });
$("#setQuit").onclick = () => { if (confirm("Quit Cyclone? Fans go back to automatic.")) api("/api/quit", {}).then(() => document.body.innerHTML = "<h2 style='padding:40px'>Cyclone closed. Fans are back on automatic.</h2>"); };
let UPD_HIDE = 0, UPD_WAIT = null;
function renderUpdate() {
  const u = ST.update || {}, j = ST.jobs.update;
  $("#updTag").textContent = "You have " + ST.version;
  $("#updTag").className = "tag " + (u.available ? "warn" : "ok");
  $("#updText").textContent = j && j.running ? j.text :
    j && j.error ? j.error :
    u.error ? u.error :
    u.available ? `Cyclone ${u.latest} is ready to install.` :
    u.checked ? `You have the newest version. Last checked ${new Date(u.checked * 1000).toLocaleTimeString()}.` : "Not checked yet.";
  $("#updText").style.color = (j && j.error) || u.error ? "var(--bad)" : "";
  $("#updNotes").classList.toggle("hidden", !(u.available && u.notes)); $("#updNotes").textContent = u.notes ? "What's new:\n" + u.notes : "";
  $("#updInstall").classList.toggle("hidden", !u.available || !!(j && j.running));
  $("#updInstall").textContent = "Update to " + (u.latest || "");
  $("#updCheck").disabled = !!(j && j.running);
  $("#updProg").classList.toggle("hidden", !(j && j.running)); $("#updProg i").style.width = ((j && j.progress) || 0) + "%";
  if (document.activeElement !== $("#updAuto")) $("#updAuto").checked = ST.settings.auto_update_check !== false;
}
function renderUpdBar() {
  const u = (ST && ST.update) || {};
  $("#updBar").classList.toggle("hidden", !u.available || UPD_HIDE || !ST.settings.agreed);
  if (u.available) $("#updBarText").textContent = `Cyclone ${u.latest} (you have ${ST.version})`;
}
$("#updCheck").onclick = () => api("/api/update/check", {}).then(r => { toast(r.available ? "Update " + r.latest + " found" : r.error || "You're up to date"); refresh(); });
$("#updAuto").onchange = e => set({ auto_update_check: e.target.checked });
async function installUpdate() {
  if (GAME) return;
  await api("/api/update/install", {});
  toast("Updating Cyclone...");
  const from = ST.version;
  UPD_WAIT = setInterval(async () => {
    try {
      const r = await (await fetch("/api/ping", { cache: "no-store" })).json();
      if (r.version && r.version !== from) { clearInterval(UPD_WAIT); location.reload(); }
    } catch (e) { $("#pills").innerHTML = `<span class="pill warn"><i></i>Restarting Cyclone...</span>`; }
  }, 1000);
  setTimeout(() => { if (UPD_WAIT) { clearInterval(UPD_WAIT); UPD_WAIT = null; refresh(); } }, 60000);
}
function installPawn() { api("/api/setup/pawnio", {}).then(() => { toast("Installing PawnIO..."); refresh(); }); }

// ---------------------------------------------------------------- wizard
function openWizard(step) { $("#wizard").classList.add("on"); wGo(step || 0); }
function wGo(n) {
  wStep = n;
  $("#wsteps").innerHTML = Array.from({ length: 7 }, (_, i) => `<i class="${i <= n ? "on" : ""}"></i>`).join("");
  $$(".wstep").forEach(x => x.classList.toggle("on", +x.dataset.w === n));
  if (n === 1 && !(ST.jobs.setup && (ST.jobs.setup.running || !ST.jobs.setup.error && ST.jobs.setup.progress === 100))) api("/api/setup/run", {}).then(refresh);
  if (n === 2 && (ST.pawnio)) return wGo(3);
  renderWizard();
}
function renderWizard() {
  if (!$("#wizard").classList.contains("on")) return;
  const s = ST.settings;
  $$("#wTheme button").forEach(b => b.classList.toggle("on", b.dataset.v === s.theme));
  $$("#wMode button").forEach(b => b.classList.toggle("on", b.dataset.v === s.ui_mode));
  const j = ST.jobs.setup;
  if (wStep === 1 && j) {
    $("#wProg").style.width = (j.progress || 0) + "%";
    $("#wProgText").textContent = j.text;
    $("#wSetupErr").innerHTML = j.error ? `<div class="note bad">${esc(j.error)}</div>` : "";
    $("#wRetry").style.display = j.error ? "" : "none";
    $("#wSetupNext").disabled = j.running;
  }
  if (wStep === 2) {
    const p = ST.jobs.pawnio;
    $("#wPawn").innerHTML = ST.pawnio ? `<div class="note">PawnIO is installed. ✓</div>` : p ? `<div class="note ${p.error ? "bad" : ""}">${p.running ? "⏳ " : ""}${esc(p.text)}</div>` : "";
    $("#wPawnBtn").textContent = ST.pawnio ? "Next" : "Install PawnIO";
    $("#wPawnBtn").disabled = !!(p && p.running);
  }
  if (wStep === 3) {
    const m = ST.metrics, nc = ST.fans.filter(f => f.controllable).length;
    $("#wHwSub").textContent = (ST.system.maker || "") + " " + (ST.system.model || "");
    $("#wHw").innerHTML = `<div class="kv"><span>Processor</span><b>${esc(m.cpu_name || "?")} · ${T(m.cpu_temp)}</b></div>
      <div class="kv"><span>Graphics card</span><b>${esc(m.gpu_name || "?")} · ${T(m.gpu_temp)}</b></div>` +
      ST.fans.map(f => `<div class="kv"><span>${esc(f.name)} <span class="muted small">(${KIND[f.kind] || f.kind}${f.guess ? ", guess" : ""})</span></span><b>${f.rpm == null ? "--" : f.rpm + " RPM"} <span class="tag ${f.controllable ? "ok" : "warn"}">${f.controllable ? "can control" : "read only"}</span></b></div>`).join("") +
      (nc ? "" : `<div class="note warn">None of the fans let software change their speed on this PC. You can still watch everything, run tests and use lights. The Fans page explains how to speed up the CPU fan on this PC.</div>`);
  }
  if (wStep === 4) {
    const nc = ST.fans.filter(f => f.controllable).length, cj = ST.jobs.calibrate;
    const box = $("#wCal"); renderCalBox(box, false);
    if (!cj) box.innerHTML = nc ? `<p>${nc} fan${nc > 1 ? "s" : ""} can be calibrated (about ${nc} min).</p>` : `<div class="note warn">No controllable fans, so there is nothing to calibrate.</div>`;
    $("#wCalBtn").textContent = cj && !cj.running ? "Next" : "Calibrate now";
    $("#wCalBtn").disabled = !nc || calRunning();
    if (!nc) $("#wCalBtn").textContent = "Next", $("#wCalBtn").disabled = false;
  }
  if (wStep === 5) {
    const o = ST.openrgb, oj = ST.jobs.openrgb;
    $("#wRgb").innerHTML = (oj ? `<div class="note ${oj.error ? "bad" : ""}">${oj.running ? "⏳ " : ""}${esc(oj.text)}</div>` : "") +
      (o.status.startsWith("connected") ? o.devices.map(d => `<div class="kv"><span>${esc(d.name)}</span><b>${d.leds} LEDs</b></div>`).join("") : "") +
      `<p class="small muted">Tip: the cooler's colour cable (3-pin or 4-pin RGB) must be plugged into the motherboard. The 4-pin fan plug only controls speed.</p>`;
    $("#wRgbBtn").textContent = oj && !oj.running ? "Next" : "Find my lights";
    $("#wRgbBtn").disabled = !!(oj && oj.running);
  }
}
$("#wTheme").onclick = e => { const b = e.target.closest("button"); if (b) set({ theme: b.dataset.v }); };
$("#wMode").onclick = e => { const b = e.target.closest("button"); if (b) set({ ui_mode: b.dataset.v }); };
$$("[data-next]").forEach(b => b.onclick = () => wGo(wStep + 1));
$("#wRetry").onclick = () => api("/api/setup/run", {}).then(refresh);
$("#wPawnBtn").onclick = () => ST.pawnio ? wGo(3) : installPawn();
$("#wCalBtn").onclick = () => { const cj = ST.jobs.calibrate, nc = ST.fans.filter(f => f.controllable).length; if (!nc || (cj && !cj.running)) wGo(5); else api("/api/calibrate", { ids: [] }).then(refresh); };
$("#wRgbBtn").onclick = () => { const oj = ST.jobs.openrgb; if (oj && !oj.running) wGo(6); else findLights(); };
$("#wFinish").onclick = async () => {
  await api("/api/setup/shortcuts", { desktop: $("#wDesk").checked, autostart: $("#wAuto").checked });
  await api("/api/setup/done", {});
  $("#wizard").classList.remove("on"); toast("You're all set!"); refresh();
};

// ---------------------------------------------------------------- agreement
$("#agreeChk").onchange = e => $("#agreeYes").disabled = !e.target.checked;
$("#agreeYes").onclick = async () => { await api("/api/agree", {}); $("#agree").classList.remove("on"); refresh(); };
$("#agreeNo").onclick = () => api("/api/quit", {}).finally(() => document.body.innerHTML = "<h2 style='padding:40px;font-family:sans-serif'>Cyclone closed. Nothing on your PC was changed.</h2>");

// ---------------------------------------------------------------- polling
async function refresh() {
  try {
    ST = await api("/api/state");
    applyLook();
    if (!ST.settings.agreed) { $("#agree").classList.add("on"); return; }
    renderUpdBar();
    renderWizard();
    if (!ST.settings.setup_done && !$("#wizard").classList.contains("on") && !GAME) openWizard(0);
  } catch (e) {
    $("#pills").innerHTML = `<span class="pill bad"><i></i>Can't reach Cyclone (${esc(e.message)}). Open it from the desktop shortcut.</span>`;
  }
}
setInterval(() => { if (!GAME) refresh(); }, 1000);

// =================================================================== AI GAMES
let GAME = null;
const WORKER_SRC = `
let N=0,P,V,running=false,tx=.5,ty=.5,scat=0,ops=0,seed=1;
const rnd=()=>{seed=(seed*16807)%2147483647;return seed/2147483647};
onmessage=e=>{const d=e.data;
 if(d.init){N=d.n;seed=d.seed;P=new Float32Array(N*2);V=new Float32Array(N*2);
   for(let i=0;i<N;i++){P[i*2]=rnd();P[i*2+1]=rnd();V[i*2]=(rnd()-.5)*.004;V[i*2+1]=(rnd()-.5)*.004}
   running=true;loop()}
 if(d.t){tx=d.t[0];ty=d.t[1];if(d.t[2])scat=40}
 if(d.stop)running=false};
function step(){ // every drone looks at every other drone: separation, alignment, cohesion, chase the player
 const R2=.0025,S2=.0003;
 for(let i=0;i<N;i++){const x=P[i*2],y=P[i*2+1];let cx=0,cy=0,ax=0,ay=0,sx=0,sy=0,c=0;
  for(let j=0;j<N;j++){const dx=P[j*2]-x,dy=P[j*2+1]-y,d2=dx*dx+dy*dy;
   if(d2<R2&&j!==i){c++;cx+=dx;cy+=dy;ax+=V[j*2];ay+=V[j*2+1];if(d2<S2){sx-=dx/(d2+1e-5);sy-=dy/(d2+1e-5)}}}
  let vx=V[i*2],vy=V[i*2+1];
  if(c){vx+=cx/c*.004+(ax/c-vx)*.05+sx*.0000025;vy+=cy/c*.004+(ay/c-vy)*.05+sy*.0000025}
  const gx=tx-x,gy=ty-y,gd=Math.sqrt(gx*gx+gy*gy)+1e-4,k=scat>0?-.0009:.00018;
  vx+=gx/gd*k;vy+=gy/gd*k;
  const sp=Math.sqrt(vx*vx+vy*vy),mx=.0065;if(sp>mx){vx*=mx/sp;vy*=mx/sp}
  V[i*2]=vx;V[i*2+1]=vy;let nx=x+vx,ny=y+vy;
  if(nx<0){nx=0;V[i*2]*=-1}if(nx>1){nx=1;V[i*2]*=-1}if(ny<0){ny=0;V[i*2+1]*=-1}if(ny>1){ny=1;V[i*2+1]*=-1}
  P[i*2]=nx;P[i*2+1]=ny}
 ops+=N*N;if(scat>0)scat--}
let lastPost=0,lastOps=performance.now();
function loop(){if(!running)return;const t0=performance.now();
 while(performance.now()-t0<14)step();
 const now=performance.now();
 if(now-lastPost>15){postMessage({p:P.slice()});lastPost=now}
 if(now-lastOps>=1000){postMessage({ops:ops*1000/(now-lastOps)});ops=0;lastOps=now}
 setTimeout(loop,0)}`;

const VS = `#version 300 es
in vec2 a; out vec2 uv; void main(){uv=a*.5+.5;gl_Position=vec4(a,0,1);}`;
const FS_HEAD = `#version 300 es
precision highp float; in vec2 uv; out vec4 o; uniform vec2 R; uniform float t; uniform vec2 M;
float h21(vec2 p){p=fract(p*vec2(123.34,456.21));p+=dot(p,p+45.32);return fract(p.x*p.y);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h21(i),h21(i+vec2(1,0)),f.x),mix(h21(i+vec2(0,1)),h21(i+vec2(1,1)),f.x),f.y);}
`;
const SCENES = {
  // LIGHT: nebula, 4 octaves of noise
  light: FS_HEAD + `
float fbm(vec2 p){float v=0.,a=.5;for(int i=0;i<4;i++){v+=a*n2(p);p*=2.03;a*=.5;}return v;}
void main(){vec2 p=(gl_FragCoord.xy-.5*R)/R.y;float f=fbm(p*2.5+vec2(t*.05,t*.03)+fbm(p*3.-t*.04));
 vec3 c=mix(vec3(.02,.03,.08),vec3(.05,.5,.7),f);c=mix(c,vec3(.6,.2,.8),smoothstep(.55,.9,fbm(p*4.+t*.02)));
 c+=pow(h21(floor(gl_FragCoord.xy*.5)),40.)*.8; c*=1.-.6*length(p); o=vec4(c,1);}`,
  // MEDIUM: raymarched neon city
  medium: FS_HEAD + `
float box(vec3 p,vec3 b){vec3 q=abs(p)-b;return length(max(q,0.))+min(max(q.x,max(q.y,q.z)),0.);}
float hgt(vec2 id){return 1.5+h21(id)*7.;}
float map(vec3 p){vec2 id=floor(p.xz/4.);vec2 q=mod(p.xz,4.)-2.;float h=hgt(id);
 float d=box(vec3(q.x,p.y-h*.5,q.y),vec3(1.1+h21(id+3.)*.4,h*.5,1.1));return min(d,p.y);}
vec3 nor(vec3 p){vec2 e=vec2(.01,0);return normalize(vec3(map(p+e.xyy)-map(p-e.xyy),map(p+e.yxy)-map(p-e.yxy),map(p+e.yyx)-map(p-e.yyx)));}
void main(){vec2 p=(gl_FragCoord.xy-.5*R)/R.y;float z=t*3.;
 vec3 ro=vec3(sin(t*.2)*.35,5.5+sin(t*.3)*1.5,z),ta=ro+vec3(sin(t*.15+M.x*2.)*.6,-.45+M.y*.4,1.);
 vec3 f=normalize(ta-ro),r=normalize(cross(vec3(0,1,0),f)),u=cross(f,r),rd=normalize(p.x*r+p.y*u+1.3*f);
 float d=0.;vec3 col=vec3(0);int i;for(i=0;i<110;i++){float h=map(ro+rd*d);if(h<.002||d>90.)break;d+=h*.9;}
 vec3 sky=mix(vec3(.15,.02,.25),vec3(.01,.01,.04),rd.y*2.)+vec3(.9,.2,.6)*pow(max(0.,1.-abs(rd.y*6.)),8.)*.6;
 if(d<90.){vec3 q=ro+rd*d,n=nor(q);vec2 id=floor(q.xz/4.);
  float win=step(.5,fract(q.y*2.))*step(.35,fract((q.x+q.z)*1.5))*step(.4,h21(floor(q.xz*1.5)+floor(q.y*2.)));
  vec3 neon=mix(vec3(0,.9,1.),vec3(1,.2,.8),h21(id));
  col=vec3(.03,.03,.06)*(.3+.7*max(0.,dot(n,normalize(vec3(.3,1,-.5)))))+neon*win*(q.y>0.01?1.:0.)*1.2;
  if(q.y<.01){vec2 g=abs(fract(q.xz/4.)-.5);col=vec3(.02)+neon*.6*smoothstep(.47,.5,max(g.x,g.y));}
  col=mix(col,sky,1.-exp(-d*.025));}else col=sky;
 col+=float(i)*.0006*vec3(.3,.6,1.);o=vec4(pow(col,vec3(.85)),1);}`,
  // HEAVY: mandelbulb storm with soft shadows + AO
  heavy: FS_HEAD + `
float de(vec3 p,out float tr){vec3 z=p;float dr=1.,r=0.,pw=8.+sin(t*.25)*1.5;tr=1e9;
 for(int i=0;i<10;i++){r=length(z);if(r>2.)break;float th=acos(clamp(z.z/r,-1.,1.))+t*.1,ph=atan(z.y,z.x);
  dr=pow(r,pw-1.)*pw*dr+1.;float zr=pow(r,pw);z=zr*vec3(sin(th*pw)*cos(ph*pw),sin(ph*pw)*sin(th*pw),cos(th*pw))+p;tr=min(tr,dot(z,z));}
 return .5*log(r)*r/dr;}
float map(vec3 p){float tr;return de(p,tr);}
vec3 nor(vec3 p){vec2 e=vec2(.0008,0);return normalize(vec3(map(p+e.xyy)-map(p-e.xyy),map(p+e.yxy)-map(p-e.yxy),map(p+e.yyx)-map(p-e.yyx)));}
float sh(vec3 ro,vec3 rd){float res=1.,d=.01;for(int i=0;i<40;i++){float h=map(ro+rd*d);res=min(res,10.*h/d);d+=clamp(h,.005,.2);if(h<.0005||d>4.)break;}return clamp(res,0.,1.);}
float ao(vec3 p,vec3 n){float o=0.,s=1.;for(int i=1;i<6;i++){float h=.03*float(i);o+=(h-map(p+n*h))*s;s*=.7;}return clamp(1.-3.*o,0.,1.);}
void main(){vec2 p=(gl_FragCoord.xy-.5*R)/R.y;float a=t*.2+M.x*3.,b=.3+sin(t*.13)*.4+M.y;
 vec3 ro=2.6*vec3(cos(a)*cos(b),sin(b),sin(a)*cos(b)),f=normalize(-ro),r=normalize(cross(vec3(0,1,0),f)),u=cross(f,r),rd=normalize(p.x*r+p.y*u+1.6*f);
 float d=0.,tr;int i;bool hit=false;for(i=0;i<170;i++){float h=de(ro+rd*d,tr);if(h<.0004*d){hit=true;break;}d+=h;if(d>6.)break;}
 vec3 bg=mix(vec3(.02,.0,.05),vec3(.3,.05,.1),pow(max(0.,1.-length(p)),2.))+vec3(1.,.4,.1)*pow(n2(p*3.+t*.3),4.)*.3;
 vec3 col=bg;
 if(hit){vec3 q=ro+rd*d,n=nor(q);de(q,tr);vec3 L=normalize(vec3(.6,.8,-.4));
  vec3 base=mix(vec3(1.,.35,.05),vec3(.2,.5,1.),clamp(tr*.6,0.,1.));
  float dif=max(0.,dot(n,L))*sh(q+n*.002,L),amb=ao(q,n);
  col=base*(.12+dif*1.1)*amb+vec3(1.,.5,.2)*pow(max(0.,dot(reflect(rd,n),L)),24.)*dif+base*pow(1.-max(0.,dot(-rd,n)),3.)*.6;}
 col+=vec3(1.,.3,.1)*float(i)*.0015;o=vec4(pow(col,vec3(.8)),1);}`
};
const AGENT_VS = `#version 300 es
in vec2 p; uniform float s; uniform vec2 R; void main(){gl_Position=vec4(p*2.-1.,0,1);gl_PointSize=s*R.y/900.;}`;
const AGENT_FS = `#version 300 es
precision mediump float; uniform vec3 c; out vec4 o; void main(){vec2 q=gl_PointCoord-.5;float d=length(q);o=vec4(c*smoothstep(.5,.0,d)*1.4,1);}`;

function glProgram(gl, vs, fs) {
  const mk = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
  const p = gl.createProgram(); gl.attachShader(p, mk(gl.VERTEX_SHADER, vs)); gl.attachShader(p, mk(gl.FRAGMENT_SHADER, fs)); gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p)); return p;
}

async function runGame(tier) {
  if (GAME) return;
  const hc = Math.max(2, navigator.hardwareConcurrency || 4);
  const cfg = {
    light: { workers: 1, per: 700, scale: .75, work: 1, size: 9, col: [0, .9, 1] },
    medium: { workers: Math.max(2, Math.floor(hc / 2)), per: 1300, scale: 1, work: 4, size: 7, col: [1, .3, .85] },
    heavy: { workers: hc, per: 1700, scale: 1, work: 12, size: 6, col: [1, .75, .3] }
  }[tier];
  const secs = ST.settings.test.seconds || 60;
  const ov = $("#game"); ov.classList.add("on");
  try { await document.documentElement.requestFullscreen(); await new Promise(r => setTimeout(r, 250)); } catch (e) { }
  const oldCv = $("#gc"), cv = document.createElement("canvas"); cv.id = "gc"; oldCv.replaceWith(cv);
  const dpr = Math.min(devicePixelRatio || 1, 2);
  const W = Math.round(innerWidth * dpr * cfg.scale), H = Math.round(innerHeight * dpr * cfg.scale);
  cv.width = W; cv.height = H;
  const gl = cv.getContext("webgl2", { antialias: false, powerPreference: "high-performance" });
  if (!gl) { ov.classList.remove("on"); alert("WebGL2 isn't available, so the game test can't run."); return; }
  let prog, aprog;
  try { prog = glProgram(gl, VS, SCENES[tier]); aprog = glProgram(gl, AGENT_VS, AGENT_FS); }
  catch (e) { ov.classList.remove("on"); alert("Graphics error: " + e.message); return; }
  const quad = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, quad); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const total = cfg.workers * cfg.per, posArr = new Float32Array(total * 2 + 2);
  const abuf = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, abuf); gl.bufferData(gl.ARRAY_BUFFER, posArr.byteLength, gl.DYNAMIC_DRAW);
  const U = (p, n) => gl.getUniformLocation(p, n);
  const blob = URL.createObjectURL(new Blob([WORKER_SRC], { type: "text/javascript" }));
  const workers = [], opsBy = new Array(cfg.workers).fill(0);
  for (let w = 0; w < cfg.workers; w++) {
    const wk = new Worker(blob);
    wk.onmessage = e => { if (e.data.p) posArr.set(e.data.p, w * cfg.per * 2); if (e.data.ops) opsBy[w] = e.data.ops; };
    workers.push(wk);
  }
  let mouse = [.5, .5], click = 0;
  const onMove = e => { mouse = [e.clientX / innerWidth, 1 - e.clientY / innerHeight]; };
  const onDown = () => { click = 1; };
  ov.addEventListener("mousemove", onMove); ov.addEventListener("mousedown", onDown);
  const onKey = e => { if (e.key === "Escape") finish(true); };
  addEventListener("keydown", onKey);
  $("#gTitle").textContent = TIER_INFO[tier].name + " · " + TIER_INFO[tier].lvl;
  GAME = { tier, stop: false };

  let frames = 0, fpsNow = 0, t0 = 0, raf = 0, lastSec = 0, started = false, ended = false, startT = 0, lost = false;
  cv.addEventListener("webglcontextlost", e => { e.preventDefault(); lost = true; }, { once: true });
  const draw = (now) => {
    if (ended) return;
    raf = requestAnimationFrame(draw);
    if (!t0) t0 = now;
    const t = (now - t0) / 1000;
    gl.viewport(0, 0, W, H);
    gl.useProgram(prog); gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    const la = gl.getAttribLocation(prog, "a"); gl.enableVertexAttribArray(la); gl.vertexAttribPointer(la, 2, gl.FLOAT, false, 0, 0);
    gl.uniform2f(U(prog, "R"), W, H); gl.uniform1f(U(prog, "t"), t); gl.uniform2f(U(prog, "M"), mouse[0] - .5, mouse[1] - .5);
    gl.disable(gl.BLEND); gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    gl.disableVertexAttribArray(la);
    posArr[total * 2] = mouse[0]; posArr[total * 2 + 1] = mouse[1];
    gl.useProgram(aprog); gl.bindBuffer(gl.ARRAY_BUFFER, abuf); gl.bufferSubData(gl.ARRAY_BUFFER, 0, posArr);
    const pa = gl.getAttribLocation(aprog, "p"); gl.enableVertexAttribArray(pa); gl.vertexAttribPointer(pa, 2, gl.FLOAT, false, 0, 0);
    gl.uniform2f(U(aprog, "R"), W, H);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
    gl.uniform1f(U(aprog, "s"), cfg.size * dpr * 2); gl.uniform3fv(U(aprog, "c"), cfg.col); gl.drawArrays(gl.POINTS, 0, total);
    gl.uniform1f(U(aprog, "s"), 60 * dpr); gl.uniform3fv(U(aprog, "c"), [1, 1, 1]); gl.drawArrays(gl.POINTS, total, 1);
    gl.disableVertexAttribArray(pa);
    if (started) frames++;
    if (started && now - lastSec >= 1000) { fpsNow = frames * 1000 / (now - lastSec); frames = 0; lastSec = now; second(); }
    workers.forEach(wk => wk.postMessage({ t: [mouse[0], mouse[1], click] })); click = 0;
  };
  raf = requestAnimationFrame(draw);
  // countdown
  for (const c of ["3", "2", "1", "GO"]) { $("#cd").textContent = c; await new Promise(r => setTimeout(r, 650)); if (GAME.stop) break; }
  $("#cd").textContent = "";
  await api("/api/test/start", { tier });
  workers.forEach((wk, i) => wk.postMessage({ init: 1, n: cfg.per, seed: 1234 + i * 7 }));
  started = true; startT = performance.now(); lastSec = startT;
  async function second() {
    const left = Math.max(0, secs - (performance.now() - startT) / 1000);
    const ops = opsBy.reduce((a, b) => a + b, 0);
    $("#hTime").textContent = Math.ceil(left) + "s"; $("#hFps").textContent = fpsNow.toFixed(0);
    $("#hOps").textContent = (ops / 1e6).toFixed(1) + "M";
    try {
      const r = await api("/api/test/sample", { fps: fpsNow, ops });
      $("#hCpu").textContent = T(r.m.cpu_temp); $("#hGpu").textContent = T(r.m.gpu_temp);
      $("#hFan").textContent = r.fans.filter(f => f.rpm).slice(0, 3).map(f => Math.round(f.rpm)).join(" / ") || "--";
      const lim = ST.settings.limits;
      if ((r.m.cpu_temp || 0) >= lim.cpu_crit + 5 || (r.m.gpu_temp || 0) >= lim.gpu_crit + 5) { toast("Stopped: too hot"); finish(true); }
    } catch (e) { }
    if (left <= 0 || lost) finish(false);
  }
  async function finish(early) {
    if (ended) return; ended = true; GAME.stop = true;
    cancelAnimationFrame(raf);
    workers.forEach(w => { w.postMessage({ stop: 1 }); setTimeout(() => w.terminate(), 50); });
    URL.revokeObjectURL(blob);
    removeEventListener("keydown", onKey); ov.removeEventListener("mousemove", onMove); ov.removeEventListener("mousedown", onDown);
    let res = null;
    if (started) {
      const r = await api("/api/test/stop", { gpu_work: cfg.work * W * H / 2.07e6, agents: total, threads: cfg.workers, resolution: W + "×" + H, early });
      res = r.result;
    }
    const ext = gl.getExtension("WEBGL_lose_context"); if (ext) ext.loseContext();
    ov.classList.remove("on"); GAME = null;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => { });
    if (res) showResult(res);
    refresh();
  }
  $("#hStop").onclick = () => finish(true);
}

function showResult(r) {
  const vcol = v => ({ Cool: "var(--a1)", Warm: "var(--good)", Hot: "var(--warn)", "Too hot": "var(--bad)" }[v] || "var(--muted)");
  const info = TIER_INFO[r.tier];
  const tip = (r.cpu_verdict === "Hot" || r.cpu_verdict === "Too hot" || r.gpu_verdict === "Hot" || r.gpu_verdict === "Too hot") ?
    "Your PC ran hot. Try the <b>Turbo</b> fan profile and run it again to compare." :
    r.profile !== "turbo" && r.profile !== "max" ? "Temperatures look healthy. Try Turbo fans and run again to see how much cooler it gets." : "Temperatures look healthy.";
  $("#resBody").innerHTML = `
    <div class="row" style="justify-content:space-between"><div><div class="muted small">${info.lvl} · ${r.seconds}s · ${esc(r.resolution || "")}</div><h1>${info.name}</h1></div>
      <div style="text-align:right"><div class="score">${r.score.toLocaleString()}</div><div class="muted small">total score</div></div></div>
    <div class="grid g3" style="margin:18px 0">
      <div class="card tight"><div class="muted small">CPU score</div><div class="big-num">${r.cpu_score.toLocaleString()}</div><div class="small muted">${r.threads} AI threads · ${(r.agents || 0).toLocaleString()} drones</div></div>
      <div class="card tight"><div class="muted small">GPU score</div><div class="big-num">${r.gpu_score.toLocaleString()}</div><div class="small muted">${r.avg_fps} FPS avg · ${r.low_fps} low</div></div>
      <div class="card tight"><div class="muted small">Fan profile</div><div class="big-num" style="font-size:24px;text-transform:capitalize">${esc(r.profile)}</div><div class="small muted">${Object.entries(r.fans_max || {}).slice(0, 3).map(([k, v]) => esc(k) + " " + v).join(" · ")}</div></div>
    </div>
    <div class="grid g2">
      <div class="card tight"><div class="row" style="justify-content:space-between"><b>CPU</b><span class="tag" style="color:${vcol(r.cpu_verdict)}">${r.cpu_verdict}</span></div>
        <div class="kv"><span>Hottest</span><b>${T(r.cpu_temp_max)}</b></div><div class="kv"><span>Average</span><b>${T(r.cpu_temp_avg)}</b></div>
        <div class="kv"><span>Most power</span><b>${N(r.cpu_power_max, " W")}</b></div><div class="kv"><span>Busy</span><b>${N(r.cpu_load_avg, "%")}</b></div></div>
      <div class="card tight"><div class="row" style="justify-content:space-between"><b>Graphics card</b><span class="tag" style="color:${vcol(r.gpu_verdict)}">${r.gpu_verdict}</span></div>
        <div class="kv"><span>Hottest</span><b>${T(r.gpu_temp_max)}</b></div><div class="kv"><span>Average</span><b>${T(r.gpu_temp_avg)}</b></div>
        <div class="kv"><span>Most power</span><b>${N(r.gpu_power_max, " W")}</b></div><div class="kv"><span>Busy</span><b>${N(r.gpu_load_avg, "%")}</b></div></div>
    </div>
    <div class="note">${tip}</div>
    <div class="row" style="justify-content:flex-end"><button class="btn" onclick="$('#result').classList.remove('on')">Close</button>
      <button class="btn primary" onclick="$('#result').classList.remove('on');runGame('${r.tier}')">Run again</button></div>`;
  $("#result").classList.add("on");
}

refresh();
</script>
</body>
</html>
"""
ICON_PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAQAAAAEACAYAAABccqhmAAAQHUlEQVR4Xu3dsa4kRxXG8TXaDERAAEhkCyIjIURCiMyvgfwYJsSPYfEazhBCIiRxhsAZEiZwgCDFqLRuu3fuzPR3qs6pOlX1/4WwvjNdXd/Xp3tm7756BQAAAAAAAAAAAAAAVvHeKgeCd7359Isvvdfks599j/2yGE7opCIC3oqCmA8FkFzGoFtRDHlRAMmsEPgrFEIeFMBgOwT+CoUwDgUwAKF/jDLoiwLohNDbUQbxKIBAhN4PZRCDAnCWKfT//OXPXY/uh3/6i+vPq0UZ+KEAnGQKfuEdfkXvgqAI2lEADbKF/jAi/I/0KgXKoA4FUCFr8DMWwK3oQqAIbCgAg+zBHzX6t4gqBIpAQwEIZgj+jOHvMR1QBM9RAE94B7/cm0dd8TLd93vwXieK4D4K4AGv8J+D6b2pz1YrgDOvdaMEXqIAbkQE/+C1kW+tHH6KIBYF8BWP4D8LIuH35bGeTASvKIDo4Bcem/WeXa78z3is7c5FsPUE0Bp+JYAeG5TwX2td511LYMsC6BH8yPt+pXh2RRHYbFcALeG3Bq91M3Llr9ey9jtNA6/rl3g+teG3Bh/jHeespgjKPtmlBLaYAEYEv2bjXaGI6tWej9WL4Fv1SzoHwo+itjxr988slr4FqDl5tRsF+dXeFqx8S7DkLUBN8FuuEme1o+YzlJK/2vO02i3BchNATfgJ2H6YBt5a6hnA6PDXXlW4+o9TU/41+yyrZSYA60mpOfFYU800sMpzgSUmgAzh5+o/P+tFwbrvMpq6AMoJsJ4E60nGXqz7o2YPZjLtpwCZgs/Vf03W8zrjJwRTTgCZwo911UwDs63GdAWQLfzWq4TCuvEQx3ourPtztKkKwLq41pMH3GPdR9Z9OtI0zwAsi2o9YbW4+u/Hcs5neCYwxQSQMfzYk+XiYtm3o6QvAMsiWk5OK8uVQNXz/aOe5TxZ9u8IqQvAsniWkwK0suw3yz7uLXUBqCwnA/Cywr5LWwBqa444CYz/OKj7T93PvaUsAHWx1MUHIqn7UN3XPaUrAHWR1EUHelD3o7q/e0lVAOriqIs9i9WOZ1fqeVT3eQ9pCkBdFHWRo0Tc/2Md6v5U93u0NAWwK3XDABFSFIDahqPDwtUfCnWfqvs+0vACUBdBXVQgA3W/qvs/ytACUA9eXczZrHpceEs9v2oOIgwtAIW6iEBG2ffvsAIY2Xo1uP9HpFF5GFIA6sFmb09Aoe5jNReeuheAepDqogEzUPezmg8v3QtAoS4WMJOM+7prAfRuN2BGPXPSrQDUg8rYkjwAhBd1f6t5adWtABTq4qxgp2PFuzKd+y4F0KvNgJX0yE2XAlBkakUgWpb9Hl4ASotlWQygJ2XfK/lpEV4AAPIKLQClvZQWBFal7H8lR7XCCkB508rBA6tTcqDkqUZYAQDI73XEW1TaSmk94Oy/v/rEbUG+/cf33X6Wh5KHqy+clVx5/4OjIQUAtPIM+z33fn62UujB/Z8HX/Hqf9XMNZiA3hUd+Fq9S0HZa55TABMAhsoa/MPx/noXQS+uE8CKV/9CaWWr3SeA7MF/JroMlP3mNQUwAaCLmQN/a6XnB24TwKpXfyaANisFX+E1HfSaAvgeAEKU4O8W/mK2Y+5WALvf8+5kthB48yi/XnlxeQagjP9Y3+7Bf/SswOu24JbHF4NcCuBKrzbDOIT/sfPaWMpA+XZgq+YC4Oq/N4Jv4/29gtYpoNszAKyH8NfLsnbhBcD4f5/yMU9mWTbwzJSHhdH5aSqAXcb/6JMwG8LvSymCZ1py2FQAVwjOegh/nEdrG5mj5oeAqFduAyJPrieC34f3Q8Ir1RNAy9iBuRD+/qxrXpvH6gK4MsuVTbXa8SC/cwlE7b+wAsAarFci+Gp9QHilqgBqxw28lPnjQMKfh3IuanIZ8hAwalwZrcdXM7NQNlwvlq/PWmU6zit//+2/Xv34d9+/+mMmIQWAuWUIRWToz65eJ8NaRDL/QhBlzFh1AjhEjO1Z1mzUhr8K4mij1uWWMgFYfl2Y+wSQZSMjv+yhvzcpjC4C79sA9wJAnQxfCuq1uWcK/q3b995rzaJUfQqwO6acejOH/55yPDMfk2kCUO7/UW/kFBB1JZs5HBbHcUato4XldwS4TgBcGXGY/cpYq8dxl+cAXlwLYCeU3WO7XPWf6VEEHiiAZCI+YrziObYS/ndlLwK5ALj/f4kp4OVmx329i0DNq1wAVwiDnxFTQIvem3tmXmvl9RzA9CkA7k8BMwX2s8/+9uIgPr/5X37wm5d/5hFG/jpZPjWgAJLy/EjwXuif+fz3P/n6/35UBgTfR1lHz2cwVvLfBbi6p9j9FiBqCqhdV2voFUcZEP4Y1iK4+nsByt8JcHsGsLvaoF6pKZaI8BdlMiD8cUasrTQBcPXX1IRVpRRMVPDvefPmm9sE+LJMAq1TABOAIyWkUXqGv+j9ejvpOQkwAQSImgQeFYwljMqV2/vnoY4yCTABJBQ1CdwrFjWsJfhK+AvLn1VfH3Y9JgFuAYJElcCZEj5LmG+p/63yPlDH64tDj1AAgSJK4JgCrkKnhleh/Kyr94M2UdMABTChq2cM6qhvFfVzoYkoAQogWMQU8Ocffffhu44O6bOfzxQQz/uW4PJTAL4D4Ofqyq0YGf6zZ2GPLiG8dXxK0PJJABNARxHTAPblcUtAAXQWVQK9r7q9Xw/3tZYABTBAbQk8G/8z4VnAPCiAQWpL4J5RV+NRrws/FMBApQQ8iwCwogASUErg0fg/+ir86PW5DZgDvxEoiXMJeHxcCCgogIQoA/RCAST3dRnc+WWeQCueAQAbowAQhmcZ+XELgFDnElA+7UBfFAC6oQzy4RYAQ3B7kAMFMImsX7h59IWfX/zj35crW0qAIhiLAsBwlMA4FMACRn3t1vN1KYExKICJjP7ev0oZ/++hBPprLoCPP/xr/3eNFzyvxoqo16ME+mougIISgCceDvZz+UtBi6tfDPrRJ9/5+h1/8NFP+737TY3+hZzPXr92/H+ELw89dzUxXf0T4S4TwBnTQLyRv5q7Z/gRz70AuCUYL+r+/OrnRlytr65waBNSAEcJMA3EufpEoIT1KrAq5WddvZ8WlECcsAI4UAJxlNAp4X1E/W/P7yNiCigogRjhBcAtQSylBAo1zNY/e+/1KYF5dPvbgGUS4BOCGCWE6riv/jmFWj6eyiQQVTA76jIBcDsQr3cYr16PkM5B+h5AYfkuwBUmgRjH85ZffxDX61fBvxV1707BXD8XufoOQBG3U54oG5WHg77O6/mHj//n+8O/Yg1/ERXUqGLZTbdnAPfwXKDdoyI9l0DLRFAT+lulBAhsTkMLoDg2MLcFdo/Cf8taBh6h74EHgu2GF8CBItCpwb/nXAY9S5cpICe3ZwAfvv8flyPk+cBzLeFf0a63Fl7HLReA8kTRE0Xwkmf4e179D1EPBPGSmle5AEahCN7yDP9qvK6GO0rzDODKrs8ICD4iyV8EKq6+DFScfzlIpBEjbA89Aj967SKu2DvdXijrF3ILoP7QHla8NegR/lUpodiFJafT3AI8chua0Ve3Gj2Dn2F9+Egwj+kL4NYszwp6hh54xPQMINtzAEWGK16RIfBZ1uIQMbav/ixAWbPQW4Dyw5WHgVlcBS8yFFev3VPkcSIPS/iL5W4BrDKFNMpO4efvB9iEfBHI62vBaJc5/KuP696U8d+qqgCUMaNsvMybbwes/16UXN6qKgALNiF6i7hSriqsAM4ngRLojzVfS1SpmT8GPLv6NODePd4OD91GmjH4EZt7tecLV2tUM/4XYRPAIzNu0FmwtrAKLYBHrcUDQn+E/11XV8yZRB5LUwHUjh0HisDH7OFfbVzvrSWHTQWgUNpr9g08Emu3NiU/LdJ8E/DYyDwk1BB8eGguAO+/G3De2JTBfYQfh5bxv2guAEXt97OZCt5F8PcSPf4XLs8AWlvoCg8LXxF+vOCRO5cCUHi02Y5XQMpvTx55UXS5BfC0y23BjmWH/pq+Cnzr6qvBReRnvjM/NNw98BFXvMi9FklZC4/xv5huAnhmxk8Qdg8+xnKdAIrRU8CtrFMBwX+XctWzmnECUNbB6+q/3ARwz72gjSgFAo+M3CeAjFOAwrMUCLudcuWzmm0CUNbA8+q/xQSgIrTYUcj3AJSWUtoO2IWSByVXViEFAGAOYQWgtJXSesDqlBwoeaoRVgCF8qaVgwdWpex/JUe1QgsAQG7hBaC0l9KCwGqUfa/kp0V4AaiUxQBWkWW/dymA6BbD3LKEIZseuelSACo2Arxk/hZgpn3erQDUNsu0OIA3dX+reWnVrQCKXgcFzKxnTroWgEptSWAmGfd19wJQ2y3jYgG11P2s5sNL9wKw3AqoiwacZXsAqO7j3uEvhhSApQSAHYwI/9ACUKntiTmtfn6zH9+wCcAyBWRfROAedd+OuvqnmADUg1cXE3vLcv+v7ld1/0cZOgEc1EVQFxVzWPV8qsel7vtIKQoA8JDl6j+TNAWgtqHarsht1fOoHpe636OlKYBCXRR1kYGe1H2p7vMeUhUAJYBZzRj+Il0BUALrU8NiMfL+Xz2eTFf+Q8oCoAQwi5nDn3YCsFJPAuBphX2XdgKwTAHFCidjBxHnacT4bzmOjKN/+luAg2XxLCcFqGXZZ5b9O0LqCYASWIslOKreV3/LMWQPf/FaXejRymK++fSLL5X3cZyk3psD67IEv5gh/MUUE0DNJFBYTxriRJyLXgVvfe+zhH+6AqhpVuvJA86s+2em8E9ZAJTAfKwhUvS4+lvf92zhL6Z5BnDL8kzgfDvQY+Ngbtbg11yUsngvyxtpoT4cPFAC/dSE6Urk+bO+3xmv+mdTPQR8xHoSrCcZe7DuC+u+y2iJCeBgnQSKyKvJ7qyBUkScr5r3uUL4iyUmgEPNSak5+VhHzfmv2WdZLTUBtEwCTAO+aoJ1xfPqX/v+Vgr/chPAeRKoOVG1mwJzqTnPZT/V7KnslpwAzmqeCzANtKkJ2BWPq3/t+1ox+IelngHcU3vyajfL7iLWjfDHmfaLQBZHCVinAf5S0fxqC6n2wjGb5W8BbllL4MzjSrSy2rA9U7vmLe9ll/AX2xVA0VICPB+4ryVwngXQ+j52Cv+2BXCgCHy0hu4Ry9W/9T3sFvzDlhPAWWsJ7D4RtAavNfwer79r+LefACiCNh7hu0e58nu89s7BZwJ4wGMi2GEq8Aig9erv9ZoE/xvb3wJQBHW8wnjr3tXf67UI/ksUwBNe08BBGW1n4BXIZ+H3fg3Cfx8FIPAugplvEbyDeS7HiJ9N8J+jAAwiimCmMogIaBSCr6EAKkQVQfZbhRkKgODbUAANoosgUyFkDz/Br0MBOOlVBiNKIWv4CX07CsBZ7yJ4xOsTh4zhJ/h+KIBAWcpgBYQ+BgXQCWVgR+jjUQADUAaPEfq+KIDBKIN5/intFVEAyexQCFzl86AAkluhEAh8XhTApDIWA0GfDwWwqIiCIOAAAAAAAAAAAAAAkN7/AQhEQXCX2nfEAAAAAElFTkSuQmCC"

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
