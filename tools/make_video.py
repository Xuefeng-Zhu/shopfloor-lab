"""Build the Shopfloor Lab demo using the checked-in source and replay."""
import argparse
import concurrent.futures
from contextlib import contextmanager
import html
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener, urlopen
import wave

TOOLS = Path("/workspace/tools")
WORK = Path("/workspace/work/shopfloor-video")
SCRIPT = Path(__file__).resolve()
REPO = SCRIPT.parents[1] if SCRIPT.parent.name == "tools" else WORK.parent / "shopfloor-lab"
API = "https://api.flagsmith.com/api/v1/environments/dMvyz3aH5Q5hnwV5sbtN7x/experiments/956/"
NOMINAL = [12, 12, 12, 18, 13, 15, 8]


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def narration():
    lines = re.findall(r'\| “(.+?)” \|', (REPO / "docs/VIDEO_SCRIPT.md").read_text())
    if len(lines) != 7:
        raise ValueError("Expected seven narration lines")
    return lines


def tts():
    from google import genai
    from google.genai import types

    client = genai.Client(vertexai=True, project="fb-ailogic26vrt-3334", location="global",
                          http_options=types.HttpOptions(timeout=45000))
    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Charon"))),
    )

    def synthesize(item):
        i, line = item
        path = WORK / "audio" / f"{i}.wav"
        response = client.models.generate_content(
            model=model, contents="Read the following English narration verbatim in a calm, neutral voice.\n" + line,
            config=config,
        )
        data = next(part.inline_data.data for part in response.candidates[0].content.parts
                    if part.inline_data and part.inline_data.mime_type.startswith("audio/"))
        if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
            path.write_bytes(data)
        else:
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                wav.writeframes(data)

    for model in ("gemini-3.8-flash-tts", "gemini-2.5-flash-tts"):
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=7) as pool:
                list(pool.map(synthesize, enumerate(narration(), 1)))
            return model
        except Exception as error:
            print(f"{model}: {type(error).__name__} {getattr(error, 'code', '')}", flush=True)
    return None


def audio():
    folder = WORK / "audio"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        mode = tts()
    except Exception as error:
        print(f"TTS initialization: {type(error).__name__}", flush=True)
        mode = None
    if not mode:
        espeak = shutil.which("espeak-ng")
        mode = "espeak-ng" if espeak else "silent"
        for i, (line, duration) in enumerate(zip(narration(), NOMINAL, strict=True), 1):
            path = folder / f"{i}.wav"
            if espeak:
                run(espeak, "-v", "en-us", "-s", "175", "-w", str(path), line)
            else:
                with wave.open(str(path), "wb") as wav:
                    wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                    wav.writeframes(bytes(round((duration - 0.4) * 24000) * 2))
    (folder / "mode.txt").write_text(mode)
    print(f"Narration: {mode}", flush=True)


def fetch_flagsmith():
    snapshot = REPO / "runs/rehearsal-live-956/flagsmith.json"
    token = os.getenv("FLAGSMITH_API_TOKEN")
    headers = {"Authorization": f"Token {token}"} if token else {}

    def get(endpoint):
        with urlopen(Request(API + endpoint, headers=headers), timeout=20) as response:
            return json.load(response)

    try:
        results = get("results/")
    except URLError:
        print("Using saved Flagsmith Results API snapshot", flush=True)
        results = json.loads(snapshot.read_text())
    else:
        if not snapshot.exists():
            snapshot.parent.mkdir(parents=True, exist_ok=True)
            snapshot.write_text(json.dumps(results, indent=2) + "\n")

    try:
        rollout = get("")
    except URLError:
        readme = (REPO / "README.md").read_text()
        if "Experiment 956 was completed with control" not in readme:
            raise
        print("Using README evidence for completed rollout", flush=True)
        rollout = {"status": "completed", "rollout_decision": "control",
                   "feature": {"name": "weekly_promo"}, "source": "README.md"}
    for name, data in (("results", results), ("rollout", rollout)):
        (WORK / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n")
    return results["results"], rollout


def table(headers, rows):
    def cells(tag, values):
        return "".join(f"<{tag}>{html.escape(str(value))}</{tag}>" for value in values)

    return ("<table><thead><tr>" + cells("th", headers) + "</tr></thead><tbody>"
            + "".join("<tr>" + cells("td", row) + "</tr>" for row in rows)
            + "</tbody></table>")


def card(source, title, body, badge=""):
    stylesheet = (REPO / "web/style.css").read_text()
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<style>{stylesheet}
body {{padding:38px 60px; background:repeating-linear-gradient(0deg,#151e1a 0 3px,#18211d 3px 4px);}}
main {{max-width:1160px;margin:auto;}}
header {{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid var(--line);padding-bottom:17px;}}
header span {{color:var(--mint);font-size:19px;font-weight:bold;}}
h1 {{font-size:51px;margin:26px 0 21px;letter-spacing:-.055em;}}
h2 {{font-size:24px;color:var(--mint);margin-bottom:10px;}}
p {{font-size:22px;margin:12px 0;}}
.panel, pre {{background:var(--panel);border:1px solid var(--line);padding:18px 22px;}}
.panel {{border-left:4px solid var(--mint);}}
pre {{font:22px/1.37 monospace;margin:0;white-space:pre-wrap;overflow-wrap:anywhere;}}
mark {{color:var(--mint);background:#35472d;font-weight:bold;}}
.grid {{display:grid;grid-template-columns:1fr 1fr;gap:18px;}}
table {{width:100%;border-collapse:collapse;font-size:22px;background:var(--panel);}}
th,td {{padding:10px 14px;text-align:left;border-bottom:1px solid var(--line);}}
th {{font-size:18px;color:var(--muted);}}
.badge {{border:1px solid var(--orange);padding:7px 11px;color:var(--orange);}}
.note {{color:var(--muted);font-size:18px;}}
.blue {{color:var(--blue);}} .orange {{color:var(--orange);}}
.compact td,.compact th {{padding:7px 12px;}}
.command {{font-size:18px;color:var(--blue);padding:12px 16px;margin-bottom:14px;}}
</style><main><header><span><i class="flag"></i> {html.escape(source)}</span>
{f'<span class="badge">{html.escape(badge)}</span>' if badge else ''}</header>
<h1>{html.escape(title)}</h1>{body}</main></html>"""


def make_cards(results, rollout):
    save = {}

    yaml = (REPO / "examples/weekly_promo.yaml").read_text().splitlines()

    def code(lines, highlights):
        return "<pre>" + "\n".join(
            f"<mark>{html.escape(line)}</mark>" if any(key in line for key in highlights)
            else html.escape(line) for line in lines
        ) + "</pre>"

    save["yaml"] = card("examples/weekly_promo.yaml", "The weekly promotion",
                        '<div class="grid">'
                        + code(yaml[1:12], ("_key:", "label:"))
                        + code(yaml[12:23], ("event:", "tolerance:", "mde:")) + "</div>"
                        '<p><mark>3% revenue lift target</mark> &nbsp;·&nbsp; '
                        '<mark>1% gross margin tolerance</mark></p>')

    offline = json.loads((REPO / "runs/rehearsal-weekly-promo/report.json").read_text())
    plan = offline["power_plan"]
    estimates = [(metric["event"], f'{metric["estimate"]["lift"]:+.2%}')
                 for metric in [offline["primary"], *offline["guardrails"], *offline["secondary"]]]
    save["offline"] = card("runs/rehearsal-weekly-promo/report.md", "Offline rehearsal",
                           '<pre class="command">$ python -m shopfloor rehearse --backend offline '
                           '--config examples/weekly_promo.yaml</pre><div class="grid"><div class="panel">'
                           f'<h2 class="fail">{html.escape(offline["verdict"])}</h2>'
                           f'<p>{html.escape(offline["reason"])}</p>'
                           f'<p>{plan["required_shoppers"]:,} exposed shoppers · {plan["required_days"]} days</p>'
                           '</div>' + table(["Metric", "Lift"], estimates) + '</div>')

    metrics = {metric["metric_id"]: metric for metric in results["payload"]["metrics"]}
    rows = []
    for metric_id, label in [(956, "Store visits"), (954, "Net revenue"), (955, "Gross margin")]:
        estimate = metrics[metric_id]["inference"]["bogo_half"]
        rows.append((label, f'{estimate["lift"]:+.2%}',
                     f'{estimate["ci_low"]:+.2%} to {estimate["ci_high"]:+.2%}'))
    exposures = results["payload"]["exposures_timeseries"]["points"]
    total = sum(sum(point["new_identities"].values()) for point in exposures)
    api_label = "Flagsmith Results API · experiment 956"
    save["results"] = card(api_label, "Experiment results",
                           table(["Metric", "Lift vs. control", "95% confidence interval"], rows)
                           + f'<p>{total:,} synthetic shoppers exposed</p>'
                           + f'<p class="note">{"Final" if results["is_final"] else "Provisional"} results</p>')
    save["rollout"] = card(api_label, "Don’t ship",
                           '<div class="panel"><h2>Rollout state</h2>'
                           + table(["Field", "Value"], [("Flag", rollout["feature"]["name"]),
                             ("status", rollout["status"]), ("rollout_decision", rollout["rollout_decision"])])
                           + '</div><p class="note">' + html.escape(rollout.get("source", "Flagsmith experiment endpoint"))
                           + '</p>')
    reconciliation = (REPO / "docs/RECONCILIATION.md").read_text()
    rows = []
    for section in reconciliation.split("## Experiment ")[1:]:
        experiment = section.splitlines()[0].strip()
        label = "1026 (A/A)" if experiment == "1026" else experiment
        for event, local, warehouse in re.findall(
                r"\| (\w+) lift and CI \| ([^|]+) \| ([^|]+) \|", section):
            rows.append((label, event, local.strip().split()[0] + " / " + warehouse.strip().split()[0],
                         warehouse.strip().split(" ", 1)[1]))
    holdout = next(line for line in (REPO / "docs/HOLDOUT.md").read_text().splitlines()
                   if line.startswith("| Spend per trip (p90)"))
    cells = [cell.strip() for cell in holdout.split("|")[1:-1]]
    save["reconciliation"] = card("docs/RECONCILIATION.md · docs/HOLDOUT.md", "Reconciliation and A/A",
                                  '<div class="compact">' + table(
                                      ["Experiment", "Metric", "Local / API lift", "API 95% CI (%)"], rows)
                                  + '</div><p class="panel"><mark>Holdout basket p90</mark> &nbsp; '
                                  f'{cells[2]} observed &nbsp;·&nbsp; {cells[4]} simulated &nbsp;·&nbsp; '
                                  f'<strong class="orange">{cells[6]}</strong></p>')

    agent = (REPO / "runs/agent/demo-run.txt").read_text()
    proposal, _ = json.JSONDecoder().raw_decode(agent[agent.index("\n{") + 1:])
    candidates = []
    for line in agent.splitlines():
        fields = [field.strip() for field in line.split("│")[1:-1]]
        if fields and fields[0].isdigit():
            candidates.append(fields[:5])
    power = proposal["params"]["power_plan"]
    goal = proposal["params"]["goal"]
    save["agent"] = card("runs/agent/demo-run.txt", "Agent challenger ranking",
                         '<pre class="command">$ python -m shopfloor agent --model vertex-gemini --candidates 4<br>'
                         f'  --goal "{html.escape(goal)}"</pre><div class="compact">'
                         + table(["ID", "Treatment", "Verdict", "Lift", "Margin CI low"], candidates)
                         + f'</div><p>Live plan · {power["required_shoppers"]:,} shoppers · {power["required_days"]} days</p>'
                         f'<pre>Plan SHA-256<br><mark>{proposal["sha256"]}</mark></pre>', "Awaiting human approval")

    readme = (REPO / "README.md").read_text()
    evidence = readme.split("## Evidence\n", 1)[1].split("\n## ", 1)[0]
    links = " · ".join(f'<a class="blue" href="{html.escape(path)}">{html.escape(name)}</a>'
                       for name, path in re.findall(r"\[([^]]+)\]\(([^)]+)\)", evidence))
    save["readme"] = card("README.md", "Shopfloor Lab",
                          '<div class="grid"><div class="panel"><h2>Track 1</h2>'
                          '<p>Flagsmith rehearsal</p></div><div class="panel"><h2>Track 2</h2>'
                          '<p>Shopfloor Agent</p></div></div><p class="panel">' + links + '</p>')
    return save


def wav_duration(path):
    with wave.open(str(path), "rb") as wav:
        return wav.getnframes() / wav.getframerate()


def prepare_audio():
    folder = WORK / "audio"
    paths = []
    for i, slot in enumerate(NOMINAL, 1):
        source = folder / f"{i}.wav"
        output = folder / f"shot-{i}.wav"
        length = wav_duration(source)
        if length <= slot - 0.4 + 0.001:
            run("ffmpeg", "-y", "-loglevel", "error", "-i", str(source),
                "-af", "apad", "-t", str(slot - 0.4), str(output))
            paths.append(output)
            continue
        detection = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", str(source), "-af", "silencedetect=n=-45dB:d=0.45",
             "-f", "null", "-"], check=True, stderr=subprocess.PIPE, text=True,
        ).stderr
        silences = re.findall(r"silence_start: ([\d.]+).*?silence_end: ([\d.]+)", detection, re.S)
        # Shorten only the center of long pauses, keeping the edges of each phrase.
        with wave.open(str(source), "rb") as wav:
            rate = wav.getframerate()
            stride = wav.getsampwidth() * wav.getnchannels()
            params = wav.getparams()
            pcm = wav.readframes(wav.getnframes())
        chunks = []
        cursor = 0
        removed = 0.0
        for start, end in silences:
            left, right = float(start) + 0.15, float(end) - 0.15
            chunks.append(pcm[cursor:round(left * rate) * stride])
            cursor = round(right * rate) * stride
            removed += right - left
        chunks.append(pcm[cursor:])
        edited = folder / f"edited-{i}.wav"
        with wave.open(str(edited), "wb") as wav:
            wav.setparams(params)
            wav.writeframes(b"".join(chunks))
        # Keep the original pacing when it already fits. Otherwise fit the editorial slot.
        tempo = max(1.0, (length - removed) / (slot - 0.4))
        run("ffmpeg", "-y", "-loglevel", "error", "-i", str(edited),
            "-af", f"atempo={tempo:.6f},apad", "-t", str(slot - 0.4), str(output))
        paths.append(output)
    return paths


@contextmanager
def serve():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    direct = build_opener(ProxyHandler({}))
    with (WORK / "http.log").open("w") as log:
        server = subprocess.Popen([sys.executable, "-m", "http.server", str(port),
                                   "--bind", "127.0.0.1", "--directory", str(REPO / "web")],
                                  stdout=log, stderr=log)
        try:
            for _ in range(60):
                try:
                    with direct.open(url, timeout=0.5):
                        break
                except URLError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("Replay HTTP server did not start")
            yield url
        finally:
            server.terminate()
            server.wait(timeout=10)


def record(cards, durations):
    from playwright.sync_api import sync_playwright

    folder = WORK / "recordings"
    folder.mkdir(exist_ok=True)
    for name, markup in cards.items():
        (folder / f"{name}.html").write_text(markup)
    clips = []
    with serve() as url, sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for i, duration in enumerate(durations, 1):
            context = browser.new_context(viewport={"width": 1280, "height": 720},
                                          record_video_dir=str(folder),
                                          record_video_size={"width": 1280, "height": 720})
            start = time.monotonic()
            page = context.new_page()
            video = page.video

            def show(name):
                page.goto((folder / f"{name}.html").as_uri(), wait_until="load")

            def replay(day=0, speed=4):
                page.goto(url)
                page.locator("#metrics .arm").first.wait_for()
                page.add_style_tag(content="""
                  .shell {max-width:1040px;padding-top:11px}
                  .mast {padding-bottom:9px}
                  h1 {font-size:52px}
                  #town {height:305px}
                  .report-picker {display:none}
                  #score {margin-top:84px}
                """)
                page.locator(f'[data-speed="{speed}"]').click()
                page.evaluate("(day) => { elapsed = day * dayMs; }", day)
                if day == 14:
                    page.locator("#score").wait_for(state="visible")

            if i == 1:
                replay(speed=1)
            elif i == 7:
                replay(day=14, speed=1)
            else:
                show({2: "yaml", 3: "offline", 4: "results", 5: "reconciliation", 6: "agent"}[i])
            lead = time.monotonic() - start

            def wait_to(seconds):
                remaining = (lead + start + seconds - time.monotonic()) * 1000
                if remaining > 0:
                    page.wait_for_timeout(remaining)

            if i == 1:
                wait_to(0.7)
                page.locator('[data-speed="4"]').click()
            elif i == 3:
                wait_to(duration * 0.54)
                replay(day=6)
            elif i == 4:
                wait_to(duration * 0.76)
                show("rollout")
            elif i == 7:
                wait_to(duration * 0.48)
                show("readme")
            wait_to(duration + 0.35)
            context.close()
            path = folder / f"shot-{i}.webm"
            video.save_as(str(path))
            Path(video.path()).unlink()
            clips.append((path, lead))
            print(f"Recorded shot {i} ({duration:.2f} s)", flush=True)
        browser.close()
    return clips


def timestamp(seconds):
    milliseconds = round(seconds * 1000)
    seconds, milliseconds = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def subtitles(durations):
    import textwrap

    cues = []
    offset = 0.0
    for line, duration in zip(narration(), durations, strict=True):
        phrases = textwrap.wrap(line, width=74, break_long_words=False, break_on_hyphens=False)
        total = sum(map(len, phrases))
        time_in_shot = 0.0
        for phrase in phrases:
            end = time_in_shot + (duration - 0.4) * len(phrase) / total
            caption = textwrap.fill(phrase, width=45, break_long_words=False, break_on_hyphens=False)
            cues.append(f"{len(cues) + 1}\n{timestamp(offset + time_in_shot)} --> "
                        f"{timestamp(offset + end)}\n{caption}\n")
            time_in_shot = end
        offset += duration
    (WORK / "shopfloor-demo.srt").write_text("\n".join(cues))


def assemble(clips, paths, durations):
    subtitles(durations)
    segments = []
    for i, ((clip, lead), voice, duration) in enumerate(zip(clips, paths, durations, strict=True), 1):
        segment = WORK / f"segment-{i}.mp4"
        run("ffmpeg", "-y", "-loglevel", "error", "-ss", f"{lead:.3f}", "-i", str(clip),
            "-i", str(voice), "-vf", "fps=30,tpad=stop_mode=clone:stop_duration=1",
            "-af", "apad", "-t", f"{duration:.6f}", "-c:v", "libx264", "-preset", "fast",
            "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000",
            "-threads", "4", str(segment))
        segments.append(f"file '{segment.name}'")
    manifest = WORK / "segments.txt"
    manifest.write_text("\n".join(segments) + "\n")
    output = WORK / "shopfloor-demo.mp4"
    style = "FontName=DejaVu Sans,FontSize=14,Outline=1,Shadow=0,BorderStyle=3,BackColour=&H20101810,MarginV=9"
    run("ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", manifest.name,
        "-vf", f"subtitles=shopfloor-demo.srt:force_style='{style}'", "-c:v", "libx264",
        "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac",
        "-b:a", "128k", "-movflags", "+faststart", "-threads", "4", output.name, cwd=WORK)
    duration = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                        "-of", "default=nw=1:nk=1", str(output)], text=True)
    print(f"{output}: {float(duration):.2f} s, {output.stat().st_size:,} bytes", flush=True)
    for second in (5, 30, 45, 75):
        frame = WORK / f"frame-{second:02d}s.png"
        run("ffmpeg", "-y", "-loglevel", "error", "-ss", str(second), "-i", str(output),
            "-frames:v", "1", str(frame))
        print(frame, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--audio", action="store_true", help="Synthesize WAVs using the repo virtualenv")
    modes.add_argument("--video", action="store_true", help="Record and assemble using Playwright Python")
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if args.audio:
        audio()
    elif args.video:
        paths = prepare_audio()
        durations = [round((wav_duration(path) + 0.4) * 30) / 30 for path in paths]
        if not 80 <= sum(durations) <= 100:
            raise ValueError("Demo must run between 80 and 100 seconds")
        clips = record(make_cards(*fetch_flagsmith()), durations)
        assemble(clips, paths, durations)
    else:
        cloud = TOOLS / "gcloud-config-3334"
        run(str(REPO / ".venv/bin/python"), str(SCRIPT), "--audio",
            env={**os.environ, "CLOUDSDK_CONFIG": str(cloud),
                 "GOOGLE_APPLICATION_CREDENTIALS": str(cloud / "application_default_credentials.json")})
        run(str(TOOLS / "hearth-run85-venv/bin/python"), str(SCRIPT), "--video",
            env={**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(TOOLS / "ms-playwright"),
                 "LD_LIBRARY_PATH": str(TOOLS / "chromelibs/usr/lib/aarch64-linux-gnu")})


if __name__ == "__main__":
    main()
