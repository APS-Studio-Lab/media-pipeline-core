# Media Pipeline Core

Local command-line tools for rendering review clips and checking delivered files.
Python 3.11+, FFmpeg and FFprobe are required. Tested on Linux with FFmpeg 7.1.
Use a local filesystem with hard-link support. Install FFmpeg with libx264,
AAC, libass, chromakey and loudnorm support. No Python dependencies or accounts.

## Quick start

Run the synthetic test suite first. It generates temporary clips and cleans up
after itself. The optional manual Actions workflow only runs these tests.

```sh
python3 -B -m unittest -v
python3 pipeline.py render input.mp4 output/r01 --start 5 --duration 60
```

A successful render prints a SHA-256 receipt. Save it separately in a trusted
location. Transfer the complete revision folder, then verify the received copy
against the recorded receipt (replace RECEIPT with its 64 hexadecimal characters).

```sh
python3 pipeline.py verify received/r01 RECEIPT
python3 pipeline.py render input.mp4 output/r02 --duration 15 --vertical --background plate.png --captions clip.srt --normalize
```

Use trusted local SDR inputs with audio and a new output folder for each revision.
Start and duration use seconds. Trim subtitle timings to the clip before rendering.
The default layout fits the whole frame into 1920x1080. Vertical fits into
1080x1920 without automatic subject tracking. The optional green key uses a
fixed threshold and a still background. Optional single-pass loudness processing
targets -16 LUFS. Check the actual mix and key visually and by ear.

## Review contract

Each revision contains exactly review.mp4 and report.json. The report records
source hashes, output hash, timing and dimensions. Rendering checks duration,
stream alignment and full decode. Verification checks the exact file set and
hashes. A hash alone does not authenticate the sender. Keep incomplete folders
isolated after interruption and retry with a fresh revision. No automatic removal.

Timing checks cannot establish speech synchronization, caption accuracy, color
quality or editorial approval. HDR, untrusted media and automated distribution
are outside scope. Do not commit footage, private reports or credentials.
