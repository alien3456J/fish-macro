"""
Fishing macro:
  1) Sees the "A fish is biting!" image  -> spams the spacebar until it disappears.
  2) Sees the YAY button image           -> moves the mouse onto it and clicks.

Install (Windows, in the PyCharm/VS Code terminal):
    pip install opencv-python numpy mss keyboard pyautogui pydirectinput

Files needed in the SAME folder as this script:
    fish_template.png   (the "A fish is biting!" text)
    yay_template.png    (a tight crop of the YAY button - you make this one)

Hotkeys:
    F6  = turn the macro ON / OFF (starts ON)
    F7  = quit
"""

import ctypes
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import mss
import keyboard
import pyautogui

# Make coordinates match real pixels on scaled (125%/150%) Windows displays
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

pyautogui.FAILSAFE = False   # set True if you want "mouse to top-left corner = emergency stop"
pyautogui.PAUSE = 0

# ---------------- SETTINGS (tweak these) ----------------
FOLDER = Path(__file__).parent
FISH_PATH = FOLDER / "fish_template.png"
YAY_PATH = FOLDER / "yay_template.png"

THRESHOLD = 0.80          # 0-1. Lower = more forgiving, higher = stricter
SCALES = [0.8, 0.9, 1.0, 1.1, 1.25]   # handles slightly different UI sizes
SPAM_DELAY = 0.02         # seconds between spacebar presses (0.02 ~ 50/sec)
CHECK_EVERY = 8           # re-check the screen every N spacebar presses
MISS_LIMIT = 3            # stop spamming after the image is missing this many checks in a row
IDLE_DELAY = 0.10         # how often to scan while waiting
MONITOR_INDEX = 1         # 1 = main monitor, 2 = second monitor, etc.
CLICK_COOLDOWN = 1.5      # seconds to wait after clicking YAY (so it doesn't double click)
HOVER_DELAY = 0.15        # pause on the button before clicking
HOLD_TIME = 0.08          # how long the mouse button is held down
CLICK_METHOD = "auto"       # auto = rotates methods each attempt; or "sendinput" / "pydirectinput" / "pyautogui"
CLICK_TRIES = 3           # click + jiggle this many times per attempt
RETURN_MOUSE = False     # True = move the mouse back to where it was after clicking
TOGGLE_KEY = "g"
QUIT_KEY = "h"
# --------------------------------------------------------

enabled = True


def toggle():
    global enabled
    enabled = not enabled
    print("Macro", "ON" if enabled else "OFF")


def load_template(path, required=True):
    if not path.exists():
        if required:
            sys.exit(f"Template not found: {path}")
        print(f"[!] {path.name} not found - YAY clicking is disabled until you add it.")
        return None
    img = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if img is None:
        sys.exit(f"Could not read {path}")
    return img


def grab(sct, monitor):
    frame = np.array(sct.grab(monitor))            # BGRA
    return cv2.cvtColor(frame, cv2.COLOR_BGRA2GRAY)


def find(screen_gray, template):
    """Return (center_x, center_y) in screen-image pixels if found, else None."""
    best = None
    for s in SCALES:
        t = template if s == 1.0 else cv2.resize(
            template, None, fx=s, fy=s, interpolation=cv2.INTER_AREA
        )
        h, w = t.shape
        if h > screen_gray.shape[0] or w > screen_gray.shape[1]:
            continue
        res = cv2.matchTemplate(screen_gray, t, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if score >= THRESHOLD and (best is None or score > best[0]):
            best = (score, loc[0] + w // 2, loc[1] + h // 2)
    return None if best is None else (best[1], best[2])


# ---- low-level mouse input via SendInput (generates real hardware-style events) ----
from ctypes import wintypes

_user32 = ctypes.windll.user32
_MOVE, _LDOWN, _LUP = 0x0001, 0x0002, 0x0004
_ABS, _VDESK = 0x8000, 0x4000


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


def _norm(x, y):
    vx, vy = _user32.GetSystemMetrics(76), _user32.GetSystemMetrics(77)
    vw, vh = _user32.GetSystemMetrics(78), _user32.GetSystemMetrics(79)
    return int((x - vx) * 65535 / (vw - 1)), int((y - vy) * 65535 / (vh - 1))


def _send(flags, x, y):
    nx, ny = _norm(x, y)
    inp = _INPUT(type=0, mi=_MOUSEINPUT(nx, ny, 0, flags | _ABS | _VDESK, 0, 0))
    _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))


def si_move(x, y):
    _send(_MOVE, x, y)


def si_click(x, y, hold):
    _send(_MOVE | _LDOWN, x, y)
    time.sleep(hold)
    _send(_MOVE | _LUP, x, y)


try:
    import pydirectinput
    pydirectinput.PAUSE = 0
except Exception:
    pydirectinput = None

_attempt = 0


def click_at(monitor, pos):
    """Moves onto the button, clicks, jiggles. Rotates click methods each attempt
    so one of them should work: sendinput -> pydirectinput -> pyautogui."""
    global _attempt
    methods = ["sendinput", "pydirectinput", "pyautogui"] if CLICK_METHOD == "auto" else [CLICK_METHOD]
    method = methods[_attempt % len(methods)]
    _attempt += 1
    print(f"  click method: {method}")

    x = monitor["left"] + pos[0]
    y = monitor["top"] + pos[1]
    old = pyautogui.position()

    # glide to the button in small steps (real mouse-move events)
    cx, cy = old.x, old.y
    for i in range(1, 9):
        si_move(int(cx + (x - cx) * i / 8), int(cy + (y - cy) * i / 8))
        time.sleep(0.01)
    time.sleep(HOVER_DELAY)

    for _ in range(CLICK_TRIES):
        if method == "sendinput":
            si_click(x, y, HOLD_TIME)
        elif method == "pydirectinput" and pydirectinput:
            pydirectinput.mouseDown(x, y)
            time.sleep(HOLD_TIME)
            pydirectinput.mouseUp(x, y)
        else:
            pyautogui.mouseDown(x, y)
            time.sleep(HOLD_TIME)
            pyautogui.mouseUp(x, y)
        # jiggle around the button
        for dx, dy in ((4, 3), (-8, -6), (6, 4), (-2, -1)):
            x2, y2 = x + dx, y + dy
            si_move(x2, y2)
            time.sleep(0.02)
        si_move(x, y)
        time.sleep(0.12)
    if RETURN_MOUSE:
        si_move(old.x, old.y)


def main():
    fish = load_template(FISH_PATH)
    yay = load_template(YAY_PATH, required=False)
    keyboard.add_hotkey(TOGGLE_KEY, toggle)
    print(f"Running. {TOGGLE_KEY.upper()} = on/off, {QUIT_KEY.upper()} = quit.")

    with mss.mss() as sct:
        monitor = sct.monitors[MONITOR_INDEX]
        while not keyboard.is_pressed(QUIT_KEY):
            if not enabled:
                time.sleep(0.1)
                continue

            screen = grab(sct, monitor)

            # --- Fish biting: spam space ---
            if find(screen, fish):
                print("Fish detected - spamming space!")
                misses = 0
                while misses < MISS_LIMIT and not keyboard.is_pressed(QUIT_KEY):
                    for _ in range(CHECK_EVERY):
                        keyboard.press_and_release("space")
                        time.sleep(SPAM_DELAY)
                    if find(grab(sct, monitor), fish):
                        misses = 0
                    else:
                        misses += 1
                print("Fish image gone - waiting.")
                continue

            # --- YAY button: click it ---
            if yay is not None:
                pos = find(screen, yay)
                if pos:
                    print("YAY button found - clicking!")
                    click_at(monitor, pos)
                    time.sleep(CLICK_COOLDOWN)
                    continue

            time.sleep(IDLE_DELAY)

    print("Quit.")


if __name__ == "__main__":
    main()