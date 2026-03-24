# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Set up environment
python -m venv .venv
.venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run the application
python main.py
```

There are no linting, testing, or build commands configured.

## Architecture

This is a Windows desktop app that captures microphone audio via a global hotkey, transcribes it with Faster Whisper, and pastes the result into whatever window was focused before recording.

**Startup flow** (`main.py` → `VoiceRecognitionApp`):
1. All components instantiated and wired together
2. Whisper model loaded in a background thread
3. Global hotkey registered; tkinter event loop started

**Recording flow**:
1. Hotkey pressed → save focused window handle (`text_inserter.py`), show overlay
2. Hotkey released → stop audio capture, run transcription in background thread
3. Transcription done → restore focus, paste via clipboard + Ctrl+V

**Key modules:**
- `app/config.py` — JSON config at `~/.voice_recognition/config.json`; simple `get()`/`set()` interface
- `app/audio_recorder.py` — 16kHz mono capture; streams RMS values to a queue for waveform animation
- `app/transcriber.py` — Faster Whisper wrapper; auto-selects CUDA/CPU; strips Russian filler words via regex post-processing
- `app/hotkey_manager.py` — Global toggle hotkey with debounce; rebindable at runtime
- `app/text_inserter.py` — PyWin32 window focus save/restore + clipboard paste; Windows-only
- `app/ui/overlay.py` — Pill-shaped floating canvas window with 20-bar waveform animation driven by RMS queue
- `app/ui/settings_window.py` — Modal settings: hotkey picker, model selector, microphone selector
- `app/ui/tray.py` — System tray icon (programmatically drawn) with Settings/Quit menu
- `app/ui/styles.py` — Centralized design tokens (colors, typography, animation constants)

## Key Notes

- **Windows-only** due to PyWin32 dependency for window management; other OS code paths exist but are untested
- **Russian-first**: default language is Russian; filler word removal patterns in `transcriber.py` target Russian speech
- **Overlay transparency** uses the color `#010203` as a transparency key — avoid using this color in UI elements
- Model sizes: `small`, `medium`, `large-v3` — switchable at runtime without restart
