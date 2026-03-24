# Voice Recognition

Windows desktop app for fast voice-to-text input. Hold a hotkey to record, release to transcribe and paste the result into any active window.

Powered by [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) (local inference, no internet required).

## Features

- Global hotkey — record from anywhere, paste into anything
- Local transcription via Faster Whisper (small / medium / large-v3)
- CUDA acceleration if an NVIDIA GPU is available, otherwise CPU
- Floating overlay with live waveform while recording
- System tray icon for quick access to settings
- Rebindable hotkey and microphone selection at runtime
- Optimised for Russian speech (filler-word removal)

## Requirements

- Windows 10/11
- Python 3.10+
- NVIDIA GPU + CUDA toolkit (optional, speeds up transcription significantly)

## Setup

**1. Clone the repository**

```bash
git clone https://github.com/your-username/voice-recognition.git
cd voice-recognition
```

**2. Create and activate a virtual environment**

```bash
python -m venv .venv
.venv\Scripts\activate
```

**3. Install dependencies**

```bash
pip install -r requirements.txt
```

> For GPU acceleration install the CUDA-enabled build of PyTorch separately before this step,
> or make sure your CUDA toolkit matches the version expected by `faster-whisper`.

**4. Run**

```bash
python main.py
```

The app starts in the system tray. A small icon appears — right-click it to open Settings or quit.

## Usage

| Action | Default |
|--------|---------|
| Start / stop recording | `F9` (hold to record, release to transcribe) |
| Open settings | Tray icon → Settings |

1. Focus the window where you want the text to appear.
2. Hold the hotkey and speak.
3. Release the hotkey — transcription runs in the background and the result is pasted automatically.

## Configuration

Settings are stored in `%USERPROFILE%\.voice_recognition\config.json` and can be changed through the Settings window:

- **Hotkey** — rebind to any key
- **Model** — `small` (fast), `medium` (balanced), `large-v3` (most accurate)
- **Microphone** — select from available input devices

## Project Structure

```
voice-recognition/
├── main.py                 # Entry point, wires all components together
├── requirements.txt
└── app/
    ├── config.py           # Persistent JSON config
    ├── audio_recorder.py   # 16 kHz mono capture + RMS streaming
    ├── transcriber.py      # Faster Whisper wrapper
    ├── hotkey_manager.py   # Global hotkey with debounce
    ├── text_inserter.py    # Focus save/restore + clipboard paste
    └── ui/
        ├── overlay.py      # Floating pill overlay with waveform
        ├── settings_window.py
        ├── tray.py         # System tray icon
        └── styles.py       # Design tokens
```

## Notes

- Windows-only — relies on PyWin32 for window management.
- The transparency key colour `#010203` is reserved by the overlay window; avoid using it in custom UI changes.
