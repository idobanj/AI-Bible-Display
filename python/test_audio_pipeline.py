import unittest
import numpy as np
from audio_pipeline import SAMPLE_RATE, SpeechWindows, remove_overlap


def block(level):
    return np.full(SAMPLE_RATE // 10, level, dtype=np.float32)


class SpeechWindowsTest(unittest.TestCase):
    def test_silence_does_not_produce_jobs(self):
        windows = SpeechWindows()
        self.assertEqual([job for _ in range(40) for job in windows.feed(block(0))], [])

    def test_short_utterance_flushes_on_silence(self):
        windows = SpeechWindows()
        jobs = [job for _ in range(4) for job in windows.feed(block(0.02))]
        jobs += [job for _ in range(6) for job in windows.feed(block(0))]
        self.assertEqual(len(jobs), 1)
        self.assertFalse(jobs[0][3])
        self.assertFalse(windows.active)

    def test_continuous_speech_overlaps(self):
        windows = SpeechWindows()
        jobs = [job for _ in range(50) for job in windows.feed(block(0.02))]
        self.assertGreaterEqual(len(jobs), 2)
        self.assertFalse(jobs[0][3])
        self.assertTrue(jobs[1][3])
        self.assertEqual(jobs[0][1], jobs[1][1])
        np.testing.assert_array_equal(jobs[0][0][-windows.overlap:], jobs[1][0][:windows.overlap])

    def test_overlap_removal_handles_single_word_boundaries(self):
        self.assertEqual(remove_overlap("John chapter three", "chapter three verse sixteen"), "verse sixteen")
        self.assertEqual(remove_overlap("John three", "three sixteen"), "sixteen")
        self.assertEqual(remove_overlap("John", "Romans eight"), "Romans eight")


if __name__ == "__main__":
    unittest.main()
