"""Small, bounded speech windows for live transcription."""
from collections import deque
import re
import numpy as np

SAMPLE_RATE = 16000


class SpeechWindows:
    def __init__(self, window_seconds=2.0, overlap_seconds=0.7, silence_seconds=0.5):
        self.window = int(window_seconds * SAMPLE_RATE)
        self.overlap = int(overlap_seconds * SAMPLE_RATE)
        self.silence_limit = int(silence_seconds * SAMPLE_RATE)
        self.pre = deque(maxlen=3)
        self.noise = 0.0004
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
        speech = rms >= max(0.0012, self.noise * 3.0)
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
