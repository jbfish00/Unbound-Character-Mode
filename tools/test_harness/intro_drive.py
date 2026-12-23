# Shared phase-1 intro drive for the live-test harnesses. Exec'd from a
# test's gdb python block (after `target remote`): drives a fresh save
# through Unbound's new-game intro with verified key presses and answers
# **No** at the Character Mode opt-in (the splice at the first-run gate,
# 0x1E6FF2D), then continues to the hijackable overworld.
#
# Replaces the old blind 170s x-masher: since the splice moved into the
# first-run intro path (2026-07-17), a blind A-mash answers Yes and can
# wedge nondeterministically in the number-entry validation loop. This
# drive is state-machine-driven off the script pointer instead (harness
# lesson v11-3c) and needs NO background masher for phase 1.
#
# Requires env MGBA_WID. Defines drive_intro_to_freeroam() -> bool.

import gdb as _gdb
import os as _os
import signal as _sig
import threading as _thr
import subprocess as _sub
import struct as _struct

_inf = _gdb.selected_inferior()
_WID = _os.environ.get("MGBA_WID", "")

def _rd(addr, n):
    return int.from_bytes(_inf.read_memory(addr, n).tobytes(), "little")

def _wr(addr, data):
    _inf.write_memory(addr, bytes(data))

def _run_wall(sec):
    _thr.Timer(sec, lambda: _os.kill(_os.getpid(), _sig.SIGINT)).start()
    try:
        _gdb.execute("continue", to_string=True)
    except _gdb.error:
        pass

def _run(sec):
    """Run for `sec` of GAME time (gMain.vblankCounter2, 60 a second), not wall time: on a busy machine the emulator is
    slower than 60 fps and every wait came up short (2026-12-23). Gives up after 6 slices if the counter stands still."""
    want, t0 = int(sec * 60 * 0.9), _rd(0x03003114, 4)
    for _ in range(6):
        _run_wall(sec)
        if (_rd(0x03003114, 4) - t0) & 0xFFFFFFFF >= want:
            return

def _freeroam():
    return _rd(0x03000F9C, 1) == 0 and _rd(0x030030F4, 4) == 0x080565B5

_KEYMASK = {"x": 1, "z": 2, "n": 4, "q": 8, "l": 0x10, "j": 0x20, "i": 0x40, "k": 0x80}

def _press(key):
    m = _KEYMASK[key]
    for attempt in range(3):
        _sub.run(f"xdotool keydown --window {_WID} {key}", shell=True)
        _run(0.25)
        if _rd(0x03003118, 2) & m:
            _run(0.25)
            _sub.run(f"xdotool keyup --window {_WID} {key}", shell=True)
            _run(0.5)
            return True
        _sub.run(f"xdotool keyup --window {_WID} {key}", shell=True)
        _sub.run(f"xdotool windowfocus --sync {_WID}", shell=True)
        _run(0.2)
    b = _struct.pack("<H", m)
    _wr(0x0300311A, b)
    _wr(0x0300311E, b)
    _wr(0x03003120, b)
    _run(0.8)
    return False

_BLOCK = _rd(0x09E6FF2E, 4)   # opt-in block address from the splice's call target

def _block_pos():
    vals = [_rd(0x03000EB8, 4)]
    depth = _rd(0x03000EB0, 1)
    for i in range(min(depth, 20)):
        vals.append(_rd(0x03000EBC + 4 * i, 4))
    for v in vals:
        if _BLOCK <= v < _BLOCK + 130:
            return v - _BLOCK
    return -1

# Solo Mode (2026-12-05): the opt-in's No branch is `call <Solo prompt>; nop x3`, then the replayed gate (2B 01 00).
# Found from the ROM bytes; while its return address is on the script stack the yes/no is "Play Solo Mode instead?",
# answered No so the drive stays a plain CM-off game.
_SOLO_RET = -1
for _o in range(100, 221):
    _b = _inf.read_memory(_BLOCK + _o, 11).tobytes()
    if _b[0] == 0x04 and _b[4] == 0x08 and _b[8:11] == b"\x2b\x01\x00":
        _SOLO_RET = _o + 5
        break

def _in_solo():
    depth = _rd(0x03000EB0, 1)
    return _SOLO_RET >= 0 and any(_rd(0x03000EBC + 4 * i, 4) == _BLOCK + _SOLO_RET for i in range(min(depth, 20)))

def drive_intro_to_freeroam(max_intro_steps=150):
    """Fresh save -> intro -> answer No at the CM prompt -> free-roam."""
    entered = False
    for step in range(max_intro_steps):
        if _block_pos() >= 0:
            entered = True
            break
        _press("x")
    if not entered:
        print("  intro drive: never reached the CM block")
        return False
    # inside the block: No at the opt-in yesno (pos 13: cursor Yes -> Down -> A)
    for step in range(40):
        pos = _block_pos()
        if _in_solo():
            _run(1.5)
            _press("k")
            _press("x")
            continue
        if pos < 0:
            break
        if pos == 13:
            _press("k")
            _press("x")
        elif pos == 36:
            # number screen opened anyway (a Yes slipped through): cancel
            # via empty buffer + OK (Start jumps to OK; empty = 0xFFFF = No)
            _run(1.5)
            _press("q")
            _press("x")
        else:
            _press("x")
    # continue the intro (story cutscene) to the overworld
    for step in range(220):
        if _freeroam():
            # Between two cutscene scripts this is true for a moment; free-roam is when it stays true with no key pressed.
            for _ in range(4):
                _run(0.5)
                if not _freeroam():
                    break
            else:
                return True
        if _in_solo():
            _run(1.5)
            _press("k")
        _press("x")
    print("  intro drive: never reached free-roam")
    return False
