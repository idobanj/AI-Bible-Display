"""Capture audio continuously while a separate worker transcribes speech windows."""
import queue
import threading
import time
import numpy as np
import sounddevice as sd
from audio_pipeline import SAMPLE_RATE, SpeechWindows, StreamingResampler, prepare_speech, remove_overlap, is_repetitive


def run_live(config, model, engine, prompt, shutdown, emit, resample,
             groq_transcribe, encode_wav, api_key, groq_model):
    audio_q = queue.Queue(maxsize=40)
    jobs = queue.Queue(maxsize=3)
    dropped = [0]
    callback_errors = [0]

    def put_latest(q, item, counter):
        try:
            q.put_nowait(item)
        except queue.Full:
            try:
                q.get_nowait()
            except queue.Empty:
                pass
            counter[0] += 1
            try:
                q.put_nowait(item)
            except queue.Full:
                pass

    def callback(data, frames, timing, status, rate, channel):
        if status:
            callback_errors[0] += 1
        # Keep the chosen mixer channel separate from unrelated inputs.
        mono = data[:, channel] if data.ndim > 1 else data.reshape(-1)
        put_latest(audio_q, (mono.copy(), rate), dropped)

    requested = config.get("audio_device")
    device = int(requested) if requested is not None else None
    requested_channel = max(0, int(config.get("audio_channel", 0)))
    stream = None
    last_error = None
    # If the selected device fails, report it before trying the system default.
    for dev in ([device, None] if device is not None else [None]):
        try:
            info = sd.query_devices(dev, "input") if dev is not None else sd.query_devices(kind="input")
            max_channels = max(1, int(info["max_input_channels"]))
            channel = requested_channel if dev == device and requested_channel < max_channels else 0
            if dev == device and requested_channel >= max_channels:
                raise ValueError(f"Input has {max_channels} channels, requested channel {requested_channel + 1}")
            rates = list(dict.fromkeys([SAMPLE_RATE, int(info["default_samplerate"]), 48000, 44100]))
            channels = list(dict.fromkeys([channel + 1, max_channels]))
            for rate in rates:
                for ch in channels:
                    try:
                        stream = sd.InputStream(
                            device=dev, samplerate=rate, channels=ch, dtype="float32",
                            blocksize=int(rate * 0.1),
                            callback=lambda d, f, t, s, r=rate, c=channel: callback(d, f, t, s, r, c))
                        stream.start()
                        break
                    except Exception as exc:
                        last_error = exc
                        if stream is not None:
                            stream.close()
                            stream = None
                if stream is not None:
                    break
            if stream is not None:
                emit({"type": "status", "state": "listening",
                      "message": f"Listening on {info['name']}, channel {channel + 1}, at {rate} Hz."})
                break
        except Exception as exc:
            last_error = exc
        if dev is not None:
            emit({"type": "warning", "message": f"Selected microphone failed: {last_error}. Trying default."})
    if stream is None:
        emit({"type": "error", "message": f"Could not open microphone: {last_error}"})
        return

    def transcribe_worker():
        previous = ""
        last_utterance = last_sequence = None
        while not shutdown.is_set():
            try:
                audio, utterance, sequence, overlaps = jobs.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                audio = prepare_speech(audio)
                if engine == "groq":
                    raw = groq_transcribe(encode_wav(audio, SAMPLE_RATE), api_key, groq_model, prompt)
                else:
                    segments, _ = model.transcribe(
                        audio, language="en", beam_size=int(config.get("beam_size", 5)),
                        temperature=0.0,
                        initial_prompt=prompt or None, condition_on_previous_text=False,
                        vad_filter=bool(config.get("vad_filter", True)),
                        vad_parameters={"min_silence_duration_ms": 400, "speech_pad_ms": 200})
                    raw = " ".join(s.text.strip() for s in segments).strip()
                if is_repetitive(raw):
                    previous = ""
                    last_utterance = last_sequence = None
                    continue
                continuous = overlaps and utterance == last_utterance and sequence == last_sequence + 1
                text = remove_overlap(previous, raw) if continuous else raw.strip()
                previous, last_utterance, last_sequence = raw, utterance, sequence
                if text and text.lower().rstrip(".") not in ("thank you for watching", "chapter and verse"):
                    emit({"type": "transcript", "text": text, "isFinal": True,
                          "start": 0.0, "end": round(len(audio) / SAMPLE_RATE, 2)})
            except Exception as exc:
                previous = ""
                last_utterance = last_sequence = None
                emit({"type": "warning", "message": f"Transcription failed: {exc}"})

    worker = threading.Thread(target=transcribe_worker, daemon=True)
    worker.start()
    windows = SpeechWindows()
    converter = None
    job_drops = [0]
    last_report = last_level = 0.0
    peak_since_report = 0.0
    try:
        while not shutdown.is_set():
            try:
                captured, rate = audio_q.get(timeout=0.1)
            except queue.Empty:
                continue
            if converter is None or converter.source_rate != rate:
                converter = StreamingResampler(rate)
            peak_since_report = max(peak_since_report, float(np.max(np.abs(captured))) if len(captured) else 0.0)
            block = converter.convert(captured)
            if not len(block):
                continue
            now = time.monotonic()
            if now - last_level >= 0.2:
                rms = float(np.sqrt(np.mean(block * block)))
                emit({"type": "audio", "level": round(min(rms * 5, 1.0), 3),
                      "peak": round(peak_since_report, 3)})
                peak_since_report = 0.0
                last_level = now
            for job in windows.feed(block):
                put_latest(jobs, job, job_drops)
            if now - last_report >= 5 and (dropped[0] or job_drops[0] or callback_errors[0]):
                emit({"type": "warning", "message":
                      f"Audio backlog or input overflow: {dropped[0]} blocks, "
                      f"{job_drops[0]} windows, {callback_errors[0]} input warnings. "
                      "Try a faster model or reduce system load."})
                dropped[0] = job_drops[0] = callback_errors[0] = 0
                last_report = now
    finally:
        shutdown.set()
        stream.stop()
        stream.close()
        worker.join(timeout=1)
        emit({"type": "status", "state": "stopped", "message": "Transcription stopped."})
