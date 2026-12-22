"""Small, bounded speech windows for live transcription."""
from collections import deque
import re
import numpy as np
import av

SAMPLE_RATE = 16000


def prepare_speech(audio):
    """Remove DC and raise quiet speech conservatively without clipping."""
    audio = np.asarray(audio, dtype=np.float32)
    if not len(audio):
        return audio
    audio = audio - np.mean(audio)
    rms = float(np.sqrt(np.mean(audio * audio)))
    peak = float(np.max(np.abs(audio)))
    if rms < 0.0001 or peak == 0:
        return audio
    gain = min(8.0, max(1.0, 0.03 / rms), 0.95 / peak)
    return (audio * gain).astype(np.float32)


class StreamingResampler:
    """Use libswresample across block boundaries to avoid aliasing on downsampling."""
    def __init__(self, source_rate):
        self.source_rate = int(source_rate)
        self.resampler = None if self.source_rate == SAMPLE_RATE else av.AudioResampler(
            format="flt", layout="mono", rate=SAMPLE_RATE)

    def convert(self, block):
        block = np.ascontiguousarray(block, dtype=np.float32).reshape(-1)
        if self.resampler is None:
            return block
        frame = av.AudioFrame.from_ndarray(block.reshape(1, -1), format="flt", layout="mono")
        frame.sample_rate = self.source_rate
        frames = self.resampler.resample(frame)
        return np.concatenate([f.to_ndarray().reshape(-1) for f in frames]) if frames else np.empty(0, dtype=np.float32)


class SpeechWindows:
    def __init__(self, window_seconds=5.0, overlap_seconds=1.5, silence_seconds=0.8):
        self.window = int(window_seconds * SAMPLE_RATE)
        self.overlap = int(overlap_seconds * SAMPLE_RATE)
        self.silence_limit = int(silence_seconds * SAMPLE_RATE)
        self.pre = deque(maxlen=3)
        self.noise = 0.00015
        self.blocks = []
        self.size = self.new_size = self.voiced = self.silence = 0
        self.active = False
        self.utterance = self.sequence = 0
        self.overlapping = False

    def feed(self, block):
        """Return zero or more (audio, utterance, sequence, overlaps) jobs."""
        block = np.asarray(block, dtype=np.float32).reshape(-1)
        if not len(block):
            return []
        rms = float(np.sqrt(np.mean(block * block)))
        speech = rms >= max(0.0005, self.noise * 3.0)
        if not self.active:
            if not speech:
                self.noise = max(0.0001, 0.98 * self.noise + 0.02 * rms)
                self.pre.append(block.copy())
                return []
            self.active = True
            self.utterance += 1
            self.blocks = list(self.pre)
            self.pre.clear()
            self.size = sum(map(len, self.blocks))
        self.blocks.append(block.copy())
        self.size += len(block)
        self.new_size += len(block)
        self.voiced += len(block) if speech else 0
        self.silence = 0 if speech else self.silence + len(block)
        ended = self.silence >= self.silence_limit
        if not ended and self.size < self.window:
            return []
        jobs = []
        minimum = int((0.1 if self.overlapping else 0.2) * SAMPLE_RATE)
        if self.voiced >= minimum and self.new_size >= minimum:
            audio = np.concatenate(self.blocks)
            self.sequence += 1
            jobs.append((audio, self.utterance, self.sequence, self.overlapping))
        if ended:
            self.blocks = []
            self.size = self.new_size = self.voiced = self.silence = 0
            self.active = self.overlapping = False
        else:
            tail = np.concatenate(self.blocks)[-self.overlap:].copy()
            self.blocks = [tail]
            self.size = len(tail)
            self.new_size = self.voiced = self.silence = 0
            self.overlapping = True
        return jobs


def remove_overlap(previous, current):
    """Remove matching words at the boundary of overlapping audio windows."""
    old = re.findall(r"[a-z0-9]+", previous.lower())
    matches = list(re.finditer(r"[a-z0-9]+", current, re.I))
    new = [m.group().lower() for m in matches]
    for size in range(min(len(old), len(new), 16), 1, -1):
        if old[-size:] == new[:size]:
            return current[matches[size - 1].end():].lstrip(" ,.;:!?-")
    if old and new and old[-1] == new[0] and len(new[0]) >= 3:
        return current[matches[0].end():].lstrip(" ,.;:!?-")
    return current.strip()


def is_repetitive(text):
    """Reject obvious decoder loops while preserving ordinary repeated words."""
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    for size in (1, 2, 3):
        repeats = 4 if size == 1 else 3
        for i in range(len(tokens) - size * repeats + 1):
            phrase = tokens[i:i + size]
            if all(tokens[i + n * size:i + (n + 1) * size] == phrase for n in range(1, repeats)):
                return True
    return False
