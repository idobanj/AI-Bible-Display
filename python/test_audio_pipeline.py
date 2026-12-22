import unittest
import numpy as np
from audio_pipeline import SAMPLE_RATE, SpeechWindows, StreamingResampler, prepare_speech, remove_overlap, is_repetitive


def block(level):
    return np.full(SAMPLE_RATE // 10, level, dtype=np.float32)


class SpeechWindowsTest(unittest.TestCase):
    def test_silence_does_not_produce_jobs(self):
        windows = SpeechWindows()
        self.assertEqual([job for _ in range(40) for job in windows.feed(block(0))], [])

    def test_short_utterance_flushes_on_silence(self):
        windows = SpeechWindows()
        jobs = [job for _ in range(4) for job in windows.feed(block(0.02))]
        jobs += [job for _ in range(9) for job in windows.feed(block(0))]
        self.assertEqual(len(jobs), 1)
        self.assertFalse(jobs[0][3])
        self.assertFalse(windows.active)

    def test_continuous_speech_overlaps(self):
        windows = SpeechWindows()
        jobs = [job for _ in range(100) for job in windows.feed(block(0.02))]
        self.assertGreaterEqual(len(jobs), 2)
        self.assertFalse(jobs[0][3])
        self.assertTrue(jobs[1][3])
        self.assertEqual(jobs[0][1], jobs[1][1])
        np.testing.assert_array_equal(jobs[0][0][-windows.overlap:], jobs[1][0][:windows.overlap])

    def test_overlap_removal_handles_single_word_boundaries(self):
        self.assertEqual(remove_overlap("John chapter three", "chapter three verse sixteen"), "verse sixteen")
        self.assertEqual(remove_overlap("John three", "three sixteen"), "sixteen")
        self.assertEqual(remove_overlap("John", "Romans eight"), "Romans eight")

    def test_quiet_audio_is_boosted_without_clipping(self):
        audio = (0.002 * np.sin(np.arange(16000) * 0.1)).astype(np.float32)
        prepared = prepare_speech(audio)
        self.assertGreater(np.max(np.abs(prepared)), np.max(np.abs(audio)))
        self.assertLessEqual(np.max(np.abs(prepared)), 0.95)

    def test_streaming_resampling(self):
        converter = StreamingResampler(48000)
        output = []
        for i in range(10):
            t = (np.arange(4800) + i * 4800) / 48000
            output.append(converter.convert(np.sin(2 * np.pi * 1000 * t).astype(np.float32)))
        audio = np.concatenate(output)
        self.assertTrue(15900 <= len(audio) <= 16000)
        peak_hz = np.argmax(np.abs(np.fft.rfft(audio))) * SAMPLE_RATE / len(audio)
        self.assertAlmostEqual(peak_hz, 1000, delta=3)

    def test_decoder_loops_are_rejected(self):
        self.assertTrue(is_repetitive("Revelation, Revelation, Revelation, Revelation"))
        self.assertTrue(is_repetitive("the new covenant the new covenant the new covenant"))
        self.assertFalse(is_repetitive("Amen, amen. We read from Exodus."))


if __name__ == "__main__":
    unittest.main()
