"""Real-time transcription service using faster-whisper.

Captures microphone audio via sounddevice, runs speech-to-text with
faster-whisper (Silero VAD filtering), and emits structured JSON events
to stdout for the Electron host process.

Protocol (JSON-per-line to stdout):
  { "type": "status",     "state": "<loading|ready|listening|stopped>", "message": "..." }
  { "type": "transcript", "text": "...", "start": 0.0, "end": 1.5, "isFinal": true }
  { "type": "audio",      "level": 0.42 }
  { "type": "error",      "message": "..." }
  { "type": "warning",    "message": "..." }
"""

import argparse
import io
import json
import os
import signal
import sys
import threading
import time
import queue
import urllib.request
import urllib.error
import uuid
import wave

import numpy as np

try:
    import sounddevice as sd
    from faster_whisper import WhisperModel
    HAS_DEPS = True
except ImportError:
    HAS_DEPS = False


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_emit_lock = threading.Lock()


def emit(obj):
    """Write a JSON object as a single line to stdout."""
    with _emit_lock:
        print(json.dumps(obj), flush=True)


def rms_level(audio_array):
    """Return RMS level of a float32 audio array, normalised to 0-1 range."""
    if len(audio_array) == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(audio_array ** 2)))
    # Clamp to 0-1 (typical mic input is well below 1.0)
    return min(rms * 5.0, 1.0)


def resample_audio(audio_chunk, orig_sr, target_sr=16000):
    """Resamples a 1D float32 audio array from orig_sr to target_sr using linear interpolation."""
    if orig_sr == target_sr or len(audio_chunk) == 0:
        return audio_chunk
    target_len = int(round(len(audio_chunk) * (target_sr / orig_sr)))
    orig_times = np.linspace(0, 1.0, len(audio_chunk), endpoint=False)
    target_times = np.linspace(0, 1.0, target_len, endpoint=False)
    return np.interp(target_times, orig_times, audio_chunk).astype(np.float32)


def float32_to_wav_bytes(audio_array, sample_rate=16000):
    """Converts a float32 numpy array into standard 16-bit PCM WAV bytes."""
    int16_data = np.clip(audio_array * 32767.0, -32768, 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(sample_rate)
        wf.writeframes(int16_data.tobytes())
    return buf.getvalue()


def transcribe_with_groq(wav_bytes, api_key, model="whisper-large-v3", prompt=None):
    """Sends in-memory WAV audio bytes to Groq Cloud Whisper API."""
    boundary = uuid.uuid4().hex
    body = bytearray()

    def add_field(name, val):
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{val}\r\n".encode("utf-8"))

    def add_file(name, filename, file_data, content_type="audio/wav"):
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{filename}\"\r\nContent-Type: {content_type}\r\n\r\n".encode("utf-8"))
        body.extend(file_data)
        body.extend(b"\r\n")

    add_file("file", "speech.wav", wav_bytes)
    add_field("model", model)
    add_field("language", "en")
    add_field("temperature", "0.0")
    if prompt:
        add_field("prompt", prompt)
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))

    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/audio/transcriptions",
        data=bytes(body),
        headers={
            "Authorization": f"Bearer {api_key.strip()}",
            "User-Agent": "ChurchScreen-AI/1.0",
            "Content-Type": f"multipart/form-data; boundary={boundary}"
        },
        method="POST"
    )

    with urllib.request.urlopen(req, timeout=12) as resp:
        res_json = json.loads(resp.read().decode("utf-8"))
        return res_json.get("text", "").strip()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    if not HAS_DEPS:
        emit({
            "status": "not-configured",
            "message": "Python dependencies not installed. "
                       "Run: pip install -r python/requirements.txt"
        })
        sys.exit(1)

    # ---- Parse config -------------------------------------------------------
    parser = argparse.ArgumentParser(description="Faster-whisper live transcriber")
    parser.add_argument("--config", type=str, default="{}")
    parser.add_argument("--list-devices", action="store_true", help="List audio input devices as JSON")
    args = parser.parse_args()

    if args.list_devices:
        try:
            devices = sd.query_devices()
            input_devices = []
            for idx, d in enumerate(devices):
                if d.get('max_input_channels', 0) > 0:
                    hostapi_name = ""
                    try:
                        hostapi_name = sd.query_hostapis(d['hostapi'])['name']
                    except Exception:
                        pass
                    # Skip Windows WDM-KS and incompatible kernel streaming devices
                    if "wdm-ks" in hostapi_name.lower():
                        continue
                    label = d['name']
                    if hostapi_name:
                        label = f"{d['name']} ({hostapi_name})"
                    input_devices.append({
                        "index": idx,
                        "name": d['name'],
                        "label": label,
                        "channels": d['max_input_channels'],
                        "hostapi": hostapi_name
                    })
            print(json.dumps(input_devices), flush=True)
        except Exception:
            print("[]", flush=True)
        sys.exit(0)

    config = json.loads(args.config)
    engine       = config.get("engine", "local")  # "groq" or "local"
    groq_api_key = config.get("groq_api_key", "").strip() or os.environ.get("GROQ_API_KEY", "").strip()
    groq_model   = config.get("groq_model", "whisper-large-v3").strip() or "whisper-large-v3"
    model_size   = config.get("model", "small.en")
    device       = config.get("device", "cpu")
    compute_type = config.get("compute_type", "int8")
    audio_device = config.get("audio_device", None)
    beam_size    = int(config.get("beam_size", 5))
    vad_filter   = bool(config.get("vad_filter", False))

    initial_prompt = config.get("initial_prompt", "")

    # ---- Graceful shutdown --------------------------------------------------
    shutdown = threading.Event()

    def _on_signal(signum, frame):
        shutdown.set()

    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT,  _on_signal)
    # Windows uses SIGBREAK for Ctrl+Break and some process managers
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _on_signal)

    # Fallback: if parent Electron process dies, stdin will close.
    # Watch for that so we don't orphan the process.
    def _watch_stdin():
        try:
            for _ in sys.stdin:
                pass
        except Exception:
            pass
        shutdown.set()

    stdin_watcher = threading.Thread(target=_watch_stdin, daemon=True)
    stdin_watcher.start()

    # ---- Initialize Engine --------------------------------------------------
    model = None
    if engine == "groq":
        if not groq_api_key:
            emit({"type": "error", "message": "Groq API key is missing. Please enter your API key in Settings."})
            sys.exit(1)
        emit({"type": "status", "state": "ready",
              "message": f"Groq Cloud Whisper ready (model={groq_model}, ultra-fast LPU mode)."})
    else:
        # Local faster-whisper model
        emit({"type": "status", "state": "loading",
              "message": f"Loading local model '{model_size}' (device={device}, compute={compute_type})…"})
        try:
            model = WhisperModel(model_size, device=device, compute_type=compute_type)
        except Exception as exc:
            emit({"type": "error",
                  "message": f"Failed to load model '{model_size}': {exc}"})
            sys.exit(1)
        emit({"type": "status", "state": "ready", "message": "Local model loaded."})

    from live_capture import run_live
    run_live(config, model, engine, initial_prompt, shutdown, emit, resample_audio, transcribe_with_groq, float32_to_wav_bytes, groq_api_key, groq_model)

if __name__ == "__main__":
    main()
