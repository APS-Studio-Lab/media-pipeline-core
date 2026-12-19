"""Local review encodes and exact-set verification. Python 3.11+."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, stdin=subprocess.DEVNULL,
                          capture_output=True, check=True, timeout=3600).stdout


def probe(path):
    info = json.loads(run("ffprobe", "-v", "error", "-protocol_whitelist", "file",
                          "-show_streams", "-of", "json", str(path)))
    streams = info["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    require(video and audio, "Video and audio required")
    return video, audio


def qc(path, size, duration):
    video, audio = probe(path)
    require((video["width"], video["height"]) == size, "Wrong dimensions")
    require(video["codec_name"] == "h264" and audio["codec_name"] == "aac", "Codec")
    times = [float(s["duration"]) for s in (video, audio)]
    starts = [float(s["start_time"]) for s in (video, audio)]
    require(all(abs(t - duration) <= .12 for t in times), "Unexpected duration")
    require(abs(times[0] - times[1]) <= .08 and abs(starts[0] - starts[1]) <= .08,
            "Audio/video timing mismatch")
    run("ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist",
        "file", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-")
    return dict(dimensions=size, seconds=times, start_seconds=starts)


def files(folder):
    result = {}
    for path in folder.iterdir():
        require(path.is_file() and not path.is_symlink(), "Unexpected entry")
        result[path.name] = path
    return result


def verify(folder, receipt):
    require(re.fullmatch("[0-9a-f]{64}", receipt), "Expected SHA-256 receipt")
    entries = files(folder)
    require(set(entries) == {"review.mp4", "report.json"}, "Mixed revision or missing file")
    report = entries["report.json"]
    require(digest(report) == receipt, "Changed report")
    data = json.loads(report.read_text())
    require(data["video_sha256"] == digest(entries["review.mp4"]), "Changed media")
    require(data["decision"] == "review_required", "Unexpected decision")
    return receipt


def render(source, dest, duration, start=0, vertical=False, captions=None,
           background=None, normalize=False):
    require(math.isfinite(start) and start >= 0 and math.isfinite(duration)
            and .5 <= duration <= 3600, "Invalid time window")
    source, dest = source.resolve(strict=True), dest.absolute()
    require(source.is_file(), "Expected a local media file")
    require(not dest.exists() and not dest.is_symlink(), "Revision already exists")
    size = (1080, 1920) if vertical else (1920, 1080)
    w, h = size
    video, audio = probe(source)
    require(video.get("color_transfer") not in {"smpte2084", "arib-std-b67"},
            "HDR needs a separate color-managed conversion")
    inputs = {"source": source}
    if captions:
        inputs["captions"] = captions.resolve(strict=True)
    if background:
        inputs["background"] = background.resolve(strict=True)
    hashes = {key: digest(path) for key, path in inputs.items()}
    then = time.monotonic()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tmp = Path(tmp).resolve()
        stage = tmp / "stage"
        stage.mkdir()
        output = stage / "review.mp4"
        args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n",
                "-filter_complex_threads", "2", "-ss", str(start),
                "-protocol_whitelist", "file", "-i", str(source)]
        fit = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
        chain = f"[0:{video['index']}]"
        if background:
            args += ["-loop", "1", "-framerate", "30", "-protocol_whitelist", "file",
                     "-i", str(inputs["background"])]
            chain = (f"[1:v]{fit}[bg];" + chain +
                     f"scale={w}:{h}:force_original_aspect_ratio=decrease,setsar=1,"
                     "chromakey=0x00ff00:0.18:0.08[fg];"
                     "[bg][fg]overlay=(W-w)/2:(H-h)/2:shortest=1")
        else:
            chain += fit
        if captions:
            shutil.copyfile(inputs["captions"], tmp / "captions.srt")
            chain += ",subtitles=captions.srt"
        args += ["-filter_complex", chain + ",format=yuv420p[out]", "-map", "[out]",
                 "-map", f"0:{audio['index']}", "-t", str(duration),
                 "-map_metadata", "-1", "-map_chapters", "-1",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-threads", "3"]
        if normalize:
            args += ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"]
        run(*args, "-c:a", "aac", "-ar", "48000", "-movflags", "+faststart",
            str(output), cwd=tmp)
        result = qc(output, size, duration)
        require(hashes == {k: digest(v) for k, v in inputs.items()}, "Input changed")
        report = stage / "report.json"
        report.write_text(json.dumps(dict(inputs=hashes, video_sha256=digest(output),
            decision="review_required", start=start, duration=duration, vertical=vertical,
            normalize=normalize, qc=result, processing_seconds=round(time.monotonic()-then, 3)),
            indent=2, sort_keys=True))
        receipt = verify(stage, digest(report))
        dest.mkdir(mode=0o700)
        try:
            for name in ("review.mp4", "report.json"):
                os.link(stage / name, dest / name)
            return verify(dest, receipt)
        except Exception:
            # An incomplete folder must be inspected; never erase another writer's files.
            raise


def main():
    cli = argparse.ArgumentParser()
    sub = cli.add_subparsers(dest="action", required=True)
    enc = sub.add_parser("render")
    enc.add_argument("source", type=Path)
    enc.add_argument("dest", type=Path)
    enc.add_argument("--duration", type=float, required=True)
    enc.add_argument("--start", type=float, default=0)
    enc.add_argument("--vertical", action="store_true")
    enc.add_argument("--normalize", action="store_true")
    enc.add_argument("--captions", type=Path)
    enc.add_argument("--background", type=Path)
    check = sub.add_parser("verify")
    check.add_argument("folder", type=Path)
    check.add_argument("receipt")
    args = vars(cli.parse_args())
    action = args.pop("action")
    try:
        print((render if action == "render" else verify)(**args))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        cli.exit(1, "Hold for inspection: " + type(exc).__name__ + "\n")


if __name__ == "__main__":
    main()
