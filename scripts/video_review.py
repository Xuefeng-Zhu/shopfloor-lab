"""Write the chapter index and take evenly spaced stills from the rendered demo."""
import argparse
import json
import math
import subprocess
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIDEO = ROOT / "video"
TITLES = [
    "The weekly promo",
    "Rehearse the offer",
    "Find the next offer",
    "Hand off the workflow",
    "Run it in your own stores",
    "The next idea",
]
TRACKS = [
    (1, "T1 · Experiment rehearsal"),
    (2, "T2 · Shopfloor Agent"),
    (4, "T3 · Flagsmith Retail Edition"),
    (3, "T4 · Agent Skill"),
]
FPS = 30
STEP = 15


def stamp(seconds):
    minutes, remainder = divmod(seconds, 60)
    return f"{int(minutes):02d}:{remainder:06.3f}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review_dir", type=Path)
    parser.add_argument("--video", type=Path, default=VIDEO / "out/shopfloor-demo.mp4")
    args = parser.parse_args()
    metadata = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(args.video),
    ]))
    duration = float(metadata["format"]["duration"])
    size = args.video.stat().st_size
    video = next(stream for stream in metadata["streams"] if stream["codec_type"] == "video")
    if (video["codec_name"], video["width"], video["height"], video["avg_frame_rate"]) != ("h264", 1920, 1080, "30/1"):
        raise ValueError("Expected H.264 at 1920×1080 and 30 fps")
    if not any(stream["codec_type"] == "audio" for stream in metadata["streams"]):
        raise ValueError("Missing voiceover")

    frames = 0
    timestamps = []
    for index in range(len(TITLES)):
        timestamps.append(stamp(frames / FPS))
        with wave.open(str(ROOT / f"video/public/audio/{index}.wav")) as audio:
            frames += math.ceil(audio.getnframes() / audio.getframerate() * FPS)
    if abs(frames / FPS - duration) > .1:
        raise ValueError("Recorded narration and rendered duration disagree")

    args.review_dir.mkdir(parents=True, exist_ok=True)
    montage_inputs = []
    for second in range(0, math.ceil(duration), STEP):
        still = args.review_dir / f"frame-{second:03d}s.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(second), "-i", str(args.video),
                        "-frames:v", "1", "-threads", "1", str(still)], check=True)
        montage_inputs.extend(["-label", stamp(second)[:5], str(still)])
    sheet = args.review_dir / "sheet.png"
    subprocess.run(["montage", "-font", "DejaVu-Sans-Mono", "-pointsize", "17",
                    "-background", "#151e1a", "-fill", "#f1eadb", *montage_inputs,
                    "-tile", "3x", "-geometry", "480x270+9+13", str(sheet)], check=True)

    chapters = [f"{time}  {title}" for time, title in zip(timestamps, TITLES)]
    tracks = [f"{timestamps[index]}  {title}" for index, title in TRACKS]
    text = "\n".join(["Story chapters", "", *chapters, "", "Jump to track", "", *tracks])
    (args.review_dir / "chapters.txt").write_text(text + "\n")
    print(f"Duration {stamp(duration)} ({duration:.3f}s)\nSize {size / 1_000_000:.2f} MB ({size} bytes)")
    print(text)
    print(f"Contact sheet {sheet.resolve()}")


if __name__ == "__main__":
    main()
