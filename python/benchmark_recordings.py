"""Replay consented recordings through local speech windows and score references.

Manifest is JSONL with audio paths relative to the manifest and canonical references,
for example {"audio":"john.wav","reference":"John 3:16"}.
Use an empty reference for recordings with no intended reference.
"""
import argparse
import json
from pathlib import Path
import subprocess
import time

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from audio_pipeline import SAMPLE_RATE, SpeechWindows, prepare_speech, remove_overlap, is_repetitive


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--model", default="small.en")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--compute-type", default="int8")
    parser.add_argument("--prompt", default=None)
    args = parser.parse_args()
    entries = [json.loads(line) for line in args.manifest.read_text(encoding="utf8").splitlines() if line.strip()]
    prompt = args.prompt or None
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type)
    cases = []
    for entry in entries:
        path = args.manifest.parent / entry["audio"]
        audio = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
        audio = np.concatenate((audio, np.zeros(SAMPLE_RATE, dtype=np.float32)))
        windows = SpeechWindows()
        segments = []
        previous, last_utterance, last_sequence = "", None, None
        started = time.perf_counter()
        for offset in range(0, len(audio), SAMPLE_RATE // 10):
            for chunk, utterance, sequence, overlap in windows.feed(audio[offset:offset + SAMPLE_RATE // 10]):
                parts, _ = model.transcribe(
                    prepare_speech(chunk), language="en", beam_size=5, temperature=0.0, initial_prompt=prompt,
                    condition_on_previous_text=False, vad_filter=True,
                    vad_parameters={"min_silence_duration_ms": 400, "speech_pad_ms": 200})
                raw = " ".join(part.text.strip() for part in parts).strip()
                if is_repetitive(raw):
                    previous, last_utterance, last_sequence = "", None, None
                    continue
                continuous = overlap and utterance == last_utterance and sequence == last_sequence + 1
                text = remove_overlap(previous, raw) if continuous else raw
                previous, last_utterance, last_sequence = raw, utterance, sequence
                if text:
                    segments.append(text)
        cases.append({**entry, "segments": segments,
                      "replay_processing_seconds": round(time.perf_counter() - started, 3)})
    evaluator = Path(__file__).resolve().parent.parent / "tests" / "evaluate-references.js"
    result = subprocess.run(["node", str(evaluator)], input=json.dumps(cases), text=True,
                            capture_output=True, check=True)
    scored = json.loads(result.stdout)
    print(json.dumps({"exact_reference_accuracy": sum(c["correct"] for c in scored) / len(scored) if scored else None,
                      "cases": scored}, indent=2))


if __name__ == "__main__":
    main()
