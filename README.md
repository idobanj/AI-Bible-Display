# ChurchScreen AI

An Electron desktop app for recognizing spoken Bible references, suggesting KJV passages, and sending reviewed verses to an OBS text source.

## Run

Install Node.js 22.13+ and Python 3.11, then run these commands from the project folder.

```powershell
npm install
python -m pip install -r python/requirements.txt
npm run dev
```

The local speech engine downloads its selected Whisper model on first use. After the model is cached, local transcription can run offline. The optional Groq engine sends speech windows to Groq and requires an API key and internet access.

Open Settings to select the input device and speech engine. For church use, a direct mixer feed generally gives clearer speech than a room microphone. The live meter follows the transcription input. Start listening from the transcript panel.

Configure the OBS WebSocket connection and the target text source in Settings. Auto-display is optional and applies only to validated explicit references. Quotation matches are suggestions that require an operator to select Display in OBS. The last valid preview remains visible while speech continues.

## How matching works

- Python captures audio continuously and transcribes overlapping speech windows in a background worker. Backlog warnings indicate that windows may have been dropped.
- The reference parser supports written references, spoken numbers, ranges, and contextual verses. Incomplete references are held until a verse number is available.
- SQLite validates the complete verse range. An FTS5 index searches KJV verse text for quotation suggestions, with a small preference for the recently announced chapter when the wording also matches.
- Local speech recognition uses faster-whisper with voice activity filtering. The default runs without a Bible prompt to reduce repeated book names. Obvious decoder loops are discarded. Actual speed and accuracy depend on the input, hardware, model, and background noise.

## Checks

```powershell
npm test
python -B -m unittest discover -s python -p "test_*.py"
npm run build
```

To verify the native SQLite module in the installed Electron runtime on Windows, run the following in a PowerShell session.

```powershell
$env:ELECTRON_RUN_AS_NODE = '1'
try { .\node_modules\electron\dist\electron.exe tests/electron-smoke.js }
finally { Remove-Item Env:ELECTRON_RUN_AS_NODE }
```

The automated checks use synthetic audio windows and KJV text. Test with representative sermon recordings before enabling hands-free display in a service.

## Benchmark recordings

Create a UTF-8 JSONL manifest with one consented recording per line. Audio paths are relative to the manifest. Use the canonical reference label, or an empty string for speech without an intended reference.

```json
{"audio":"clips/john.wav","reference":"John 3:16"}
{"audio":"clips/romans.wav","reference":"Romans 8:28"}
{"audio":"clips/ordinary-speech.wav","reference":""}
```

Run the benchmark with the same model and compute settings used in the app.

```powershell
python -B python/benchmark_recordings.py recordings.jsonl --model small --device cpu --compute-type int8
```

The report includes exact-reference accuracy, transcribed segments, and offline replay processing time for each clip. Replay time excludes model loading and does not measure live microphone-to-preview latency. Include background noise, different speakers, and negative examples in the test set. The first run may download the selected model.
