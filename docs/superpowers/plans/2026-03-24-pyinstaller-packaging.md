# PyInstaller Packaging Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Package the voice recognition app as a single `VoiceRecognition.exe` that friends can run on Windows without installing Python.

**Architecture:** PyInstaller builds a `--onefile --noconsole` executable. `customtkinter`, `ctranslate2`, and `faster_whisper` assets are bundled via `datas`. A runtime hook patches `ctranslate2`'s DLL search path for the onefile temp directory. The Whisper model is NOT bundled — `faster-whisper` downloads it to `~/.cache/huggingface/hub/` on first run.

**Tech Stack:** PyInstaller, existing stack (faster-whisper, ctranslate2, customtkinter, sounddevice, keyboard, pywin32, pystray, Pillow, onnxruntime, tokenizers, huggingface_hub)

> **Expected output size:** ~200–300 MB (ctranslate2 DLLs + onnxruntime are large)

---

## Context for the implementer

This is a Windows-only tray app. Key packaging challenges:

- `customtkinter` stores themes/fonts as files on disk → must be in `datas`
- `ctranslate2` (the inference engine under faster-whisper) loads DLLs via `os.add_dll_directory` at import time. In `--onefile` mode it can't find its own DLLs without a runtime hook that patches the path before import
- `faster_whisper/assets/silero_vad_v6.onnx` is loaded from `__file__`-relative path → must be in `datas`
- `onnxruntime` (used for VAD) uses dynamic provider loading → needs explicit hiddenimports AND its DLLs in `binaries`
- `pywin32` system DLLs live in two locations: `win32/*.pyd` and `pywin32_system32/*.dll` → both need explicit `binaries`
- UPX compression breaks native `.pyd` files → must be disabled

The Whisper model lives in `~/.cache/huggingface/hub/` and is managed by `faster-whisper` automatically. No changes to app code needed.

---

## File Structure

| File | Action | Purpose |
|------|--------|---------|
| `voice_recognition.spec` | Create | PyInstaller build config |
| `rthooks/rthook_ctranslate2.py` | Create | Runtime hook: patches DLL path before ctranslate2 imports |
| `build.bat` | Create | One-click build script |
| `.gitignore` | Modify | Ignore `dist/`, `build/`, `__pycache__/` (NOT the spec) |
| `dist/VoiceRecognition.exe` | Generated | Final distributable (gitignored) |

---

## Task 1: Install PyInstaller

**Files:**
- Modify: `requirements.txt`

- [ ] **Step 1: Add PyInstaller to requirements**

Add to `requirements.txt`:
```
pyinstaller>=6.0.0
```

- [ ] **Step 2: Install it**

```bash
.venv\Scripts\activate
pip install pyinstaller
```

Expected: `Successfully installed pyinstaller-6.x.x`

- [ ] **Step 3: Verify**

```bash
.venv\Scripts\pyinstaller --version
```

Expected: prints version like `6.x.x`

- [ ] **Step 4: Commit**

```bash
git add requirements.txt
git commit -m "chore: add pyinstaller to requirements"
```

---

## Task 2: Create the ctranslate2 runtime hook

**Files:**
- Create: `rthooks/rthook_ctranslate2.py`

`ctranslate2` calls `os.add_dll_directory` at import time to load its native DLLs. In `--onefile` mode, the package ends up in `sys._MEIPASS`, but `ctranslate2`'s `__init__.py` uses `importlib.resources` to find itself — which doesn't resolve correctly in a frozen build without this hook.

- [ ] **Step 1: Create the rthooks directory and hook file**

```python
# rthooks/rthook_ctranslate2.py
import os
import sys

# In a --onefile build, all bundled files are extracted to sys._MEIPASS.
# ctranslate2 loads its DLLs via os.add_dll_directory(__file__/../),
# but __file__ resolves incorrectly in frozen mode.
# This hook adds the correct path before any imports happen.
if hasattr(sys, '_MEIPASS'):
    ct2_dir = os.path.join(sys._MEIPASS, 'ctranslate2')
    if os.path.isdir(ct2_dir):
        os.add_dll_directory(ct2_dir)
```

- [ ] **Step 2: Commit**

```bash
git add rthooks/rthook_ctranslate2.py
git commit -m "build: add ctranslate2 runtime hook for PyInstaller onefile"
```

---

## Task 3: Create the `.spec` file

**Files:**
- Create: `voice_recognition.spec`

- [ ] **Step 1: Collect asset paths**

Run these in the venv to get exact paths for the spec:
```bash
.venv\Scripts\python -c "import customtkinter, os; print(os.path.dirname(customtkinter.__file__))"
.venv\Scripts\python -c "import ctranslate2, os; print(os.path.dirname(ctranslate2.__file__))"
.venv\Scripts\python -c "import faster_whisper, os; print(os.path.join(os.path.dirname(faster_whisper.__file__), 'assets'))"
.venv\Scripts\python -c "import win32api, os; print(os.path.dirname(win32api.__file__))"
```

Note the outputs — they confirm the paths the spec uses programmatically.

- [ ] **Step 2: Create `voice_recognition.spec`**

```python
# voice_recognition.spec
import os
import sys
import sysconfig
import customtkinter
import ctranslate2
import faster_whisper
import onnxruntime
import win32api

ctk_path = os.path.dirname(customtkinter.__file__)
ct2_path = os.path.dirname(ctranslate2.__file__)
fw_assets = os.path.join(os.path.dirname(faster_whisper.__file__), 'assets')
ort_path = os.path.dirname(onnxruntime.__file__)
win32_path = os.path.dirname(win32api.__file__)
# pywintypes312.dll / pythoncom312.dll live here, not in win32/
site_pkgs = sysconfig.get_path('purelib')
pywin32_sys32_path = os.path.join(site_pkgs, 'pywin32_system32')

block_cipher = None

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[
        # pywin32 extension modules
        (os.path.join(win32_path, '*.pyd'), 'win32'),
        # pywintypes312.dll and pythoncom312.dll — required by all win32 .pyd files
        (os.path.join(pywin32_sys32_path, '*.dll'), 'win32'),
        # onnxruntime native DLLs (onnxruntime.dll, onnxruntime_providers_shared.dll)
        (os.path.join(ort_path, 'capi', '*.dll'), 'onnxruntime/capi'),
    ],
    datas=[
        (ctk_path, 'customtkinter'),
        (ct2_path, 'ctranslate2'),
        (fw_assets, 'faster_whisper/assets'),
    ],
    hiddenimports=[
        # faster-whisper stack
        'faster_whisper',
        'faster_whisper.transcribe',
        'faster_whisper.utils',
        'faster_whisper.audio',
        'faster_whisper.vad',
        'ctranslate2',
        'ctranslate2._ext',
        'ctranslate2.models',
        'tokenizers',
        # onnxruntime (VAD)
        'onnxruntime',
        'onnxruntime.capi',
        'onnxruntime.capi.onnxruntime_inference_collection',
        # model download
        'huggingface_hub',
        'huggingface_hub.file_download',
        # audio
        'sounddevice',
        'numpy',
        # UI / tray
        'customtkinter',
        'pystray',
        'pystray._win32',
        'PIL',
        'PIL.Image',
        'PIL.ImageDraw',
        # input / clipboard
        'keyboard',
        'pyperclip',
        # win32
        'win32api',
        'win32con',
        'win32gui',
        'win32clipboard',
        'pywintypes',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=['rthooks/rthook_ctranslate2.py'],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='VoiceRecognition',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,          # UPX corrupts native .pyd extension modules
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,      # no black console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
```

- [ ] **Step 3: Commit**

```bash
git add voice_recognition.spec
git commit -m "build: add PyInstaller spec file"
```

---

## Task 4: Create `build.bat`

**Files:**
- Create: `build.bat`

- [ ] **Step 1: Create `build.bat`**

```bat
@echo off
echo Building VoiceRecognition.exe...
.venv\Scripts\pyinstaller voice_recognition.spec --clean
echo.
if exist dist\VoiceRecognition.exe (
    echo SUCCESS: dist\VoiceRecognition.exe
) else (
    echo FAILED: exe not found. Check output above.
)
pause
```

- [ ] **Step 2: Commit**

```bash
git add build.bat
git commit -m "build: add build.bat for one-click PyInstaller build"
```

---

## Task 5: Update `.gitignore`

**Files:**
- Modify/Create: `.gitignore`

> **Important:** Do NOT add `*.spec` to gitignore — the spec file must be committed.

- [ ] **Step 1: Add build artifacts to .gitignore**

```
dist/
build/
__pycache__/
*.pyc
```

- [ ] **Step 2: Commit**

```bash
git add .gitignore
git commit -m "chore: ignore PyInstaller build artifacts"
```

---

## Task 6: Build and smoke-test

- [ ] **Step 1: Run the build**

```bash
build.bat
```

Expected: build completes, `dist/VoiceRecognition.exe` appears (~200–300 MB). Build takes a few minutes.

- [ ] **Step 2: Run the exe**

Double-click `dist/VoiceRecognition.exe`.

Expected:
- No console window
- Tray icon appears in system tray
- On first run: model downloads (~150 MB for `small`) — takes ~1 min with good internet
- `Ctrl+Shift+Space` triggers recording overlay

- [ ] **Step 3: If the build fails — common fixes**

**`ModuleNotFoundError: No module named 'X'`**
→ Add `'X'` to `hiddenimports` in the spec, rebuild.

**App launches but crashes silently** (no tray icon, no error):
→ Temporarily set `console=True` in the spec and rebuild — this reveals the Python traceback.

**`ctranslate2` DLL errors / "cannot find the specified module"**:
→ Verify the runtime hook is listed in `runtime_hooks` in the spec.
→ Check that `ct2_path` in the spec points to the right directory (run the Step 1 commands again).

**`customtkinter` theme errors** (wrong colors / missing assets):
→ Check that `ctk_path` is correct and that the `datas` entry points to the right folder.

**`pywin32` DLL errors** (`pywintypes312.dll not found`):
→ Verify `pywin32_system32/` directory exists in the venv's site-packages.
→ As a fallback: `.venv\Scripts\python .venv\Scripts\pywin32_postinstall.py -install`, then rebuild.

**`onnxruntime` provider errors or DLL not found** (VAD doesn't work):
→ Verify the `onnxruntime/capi/*.dll` binaries entry is correctly picking up DLLs.
→ Run: `.venv\Scripts\python -c "import onnxruntime, os; print(os.listdir(os.path.join(os.path.dirname(onnxruntime.__file__), 'capi')))"` to confirm DLL names.

---

## Distributing to friends

1. Send them `VoiceRecognition.exe` (or zip it first)
2. They double-click it — Windows SmartScreen will warn "unrecognized app" → click **More info** → **Run anyway** (this is normal for unsigned executables)
3. First run downloads the Whisper model (~150 MB) — needs internet, takes ~1 min
4. Tray icon appears — app is running
5. To make a desktop shortcut: right-click the `.exe` → **Create shortcut** → drag shortcut to desktop
