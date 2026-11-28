"""Synthesize narration sentences with Vertex and assemble timed chapter WAVs."""
import argparse
import io
import os
import time
import json
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from google import genai
from google.genai import types

VIDEO = Path(__file__).resolve().parents[1] / "video"


REPORT = VIDEO / "out/narration-check.md"
VOICE = "Charon"
TTS_MODEL = "gemini-3.8-flash-tts"
TRANSCRIPTION_MODEL = "gemini-3.5-flash"
MIN_SIMILARITY = 0.9
MIN_MOVIE_SIMILARITY = 0.97
PRONUNCIATIONS = {"Flagsmith": "Flag-smith", "Gemini": "Jemini", "jq": "jay-queue",
                  "A/A": "A-A", "DELETE": "delete"}
DIGITS = "zero one two three four five six seven eight nine".split()
FORBIDDEN = re.compile(r"\b(?:verbatim|voice)\b", re.IGNORECASE)
CHECKED_TERMS = {"flagsmith", "gemini", "jq", "aa", "delete"}


def speech_text(sentence):
    for term, spoken in PRONUNCIATIONS.items():
        sentence = re.sub(rf"\b{re.escape(term)}\b", spoken, sentence)
    sentence = re.sub(r"(?<=experiment )\d+", lambda m: " ".join(DIGITS[int(d)] for d in m[0]), sentence)
    return re.sub(r"(?<=returns )([24])0([4])\b",
                  lambda m: f"{DIGITS[int(m[1])]} oh {DIGITS[int(m[2])]}", sentence)


def words(text):
    text = text.casefold().replace("’", "'")
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    text = re.sub(r"(?<=\d)\s*%", " percent", text)
    text = re.sub(r"\$(\d+(?:\.\d+)?)", r"\1 dollars", text)
    text = re.sub(r"\b\d+\.\d+\b", lambda m: m[0].rstrip("0").rstrip("."), text)
    for pattern, term in [(r"flag[- ]smith", "flagsmith"), (r"jemini", "gemini"),
                          (r"jay[- ]queue", "jq"), (r"a[ /-]a", "aa"),
                          (r"2nd", "second"), (r"guard[- ]rail", "guardrail"),
                          (r"shop[- ]floor", "shopfloor"), (r"click[- ]house", "clickhouse"),
                          (r"self-hosted", "self hosted"), (r"follow-up", "follow up")]:
        text = re.sub(rf"\b{pattern}\b", term, text)
    digit_values = dict(zip(DIGITS, "0123456789")) | {"oh": "0"}
    digit_run = r"\b(?:" + "|".join(digit_values) + r")(?:[ -]+(?:" + "|".join(digit_values) + r"))*\b"
    text = re.sub(digit_run, lambda m: "".join(digit_values[w] for w in re.split(r"[ -]+", m[0])), text)
    return re.findall(r"[a-z]+(?:'[a-z]+)?|\d+(?:\.\d+)?", text)


def matches_terms(expected, actual):
    expected, actual = words(expected), words(actual)
    return all(expected.count(term) == actual.count(term) for term in CHECKED_TERMS)


def similarity(expected, actual):
    expected, actual = words(expected), words(actual)
    row = list(range(len(actual) + 1))
    for i, left in enumerate(expected, 1):
        next_row = [i]
        for j, right in enumerate(actual, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (left != right)))
        row = next_row
    return 1 - row[-1] / max(len(expected), len(actual), 1)


def vertex():
    return genai.Client(vertexai=True, project=os.environ["GOOGLE_CLOUD_PROJECT"], location="global",
                        http_options=types.HttpOptions(timeout=120_000))


def transcribe(client, audio, mime_type):
    response = client.models.generate_content(
        model=TRANSCRIPTION_MODEL,
        contents=[
            types.Part.from_bytes(data=audio, mime_type=mime_type),
            "Transcribe all spoken words in order. Include any repeated or stray words. "
            "Return only the transcript. Format numbers as digits, including experiment IDs and HTTP status codes. "
            "Use these spellings when clearly spoken: Flagsmith, Gemini, Shopfloor, ClickHouse, jq, and A/A.",
        ],
        config=types.GenerateContentConfig(temperature=0),
    )
    return (response.text or "").strip()


def wav_bytes(pcm):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as output:
        output.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
        output.writeframes(pcm)
    return buffer.getvalue()


def verify_movie(path):
    streams = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration", "-of", "json", str(path),
    ]))["streams"]
    durations = {stream["codec_type"]: float(stream["duration"]) for stream in streams}
    delta = abs(durations["video"] - durations["audio"])
    # Extract only the soundtrack so captions cannot influence the transcription.
    pcm = subprocess.check_output([
        "ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1",
    ])
    expected = " ".join(cue["text"] for chapter in json.loads((VIDEO / "src/narration.json").read_text())
                        for cue in chapter)
    transcript = transcribe(vertex(), wav_bytes(pcm), "audio/wav")
    score = similarity(expected, transcript)
    terms_match = matches_terms(expected, transcript)
    passed = delta <= 0.2 and score >= MIN_MOVIE_SIMILARITY and terms_match and not FORBIDDEN.search(transcript)
    result = (f"## Final MP4 {'PASS' if passed else 'FAIL'}\n\n"
              f"Video {durations['video']:.3f} s, audio {durations['audio']:.3f} s, "
              f"difference {delta:.3f} s. Similarity {score:.3%}. "
              f"Key terms {'match' if terms_match else 'differ'}. "
              f"Forbidden words {'found' if FORBIDDEN.search(transcript) else 'absent'}.\n\n"
              f"**Transcript**\n\n{transcript}\n")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with REPORT.open("a") as report:
        report.write("\n" + result)
    print(result.split("\n\n")[1], flush=True)
    if not passed:
        raise SystemExit("Final MP4 failed narration verification")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chapter", type=int, choices=range(6), help="Regenerate just this zero-based chapter")
    parser.add_argument("--verify-mp4", type=Path, help="Verify the rendered MP4 against the caption script")
    args = parser.parse_args()
    if args.verify_mp4:
        verify_movie(args.verify_mp4)
        return
    data = json.loads((VIDEO / "src/data.json").read_text())
    cloud, agent, retail, skill = (data[key] for key in ("cloud", "agent", "retail", "skill"))
    control, challenger = cloud["offers"]
    revenue, margin, _ = agent["metrics"]
    chapters = [
        [f"A store owner has an idea for this week's promotion. Put a sign in the window that says {challenger}.",
         f"The usual offer is {control}. Which sign would you put up? The new deal is easy to explain, and it sounds like a reason to put another item in the basket.",
         "A promo that looks good can still lose money. Before the owner orders new signs, let's see what happens at the register."],
        ["We start in a replay town. The synthetic shoppers are calibrated on dunnhumby baskets, so the rehearsal starts with observed shopping patterns. The stores replay the same setup with the two offers.",
         "Then we use a real Flagsmith Cloud experiment. Flagsmith assigns each synthetic shopper an offer, and the warehouse receives exposures, purchases, margin and visits.",
         f"In experiment {cloud['id']}, revenue falls {abs(cloud['metrics'][0]['lift']):.2%}. Margin falls {abs(cloud['metrics'][1]['lift']):.2%}, far beyond the guardrail. The decision is clear. Don't ship. Put the flag back to control.",
         f"We ran an A/A check with the same promotion in both arms, and all its intervals cover zero. Local counts, means and point lifts matched Flagsmith exactly. All {cloud['robustnessRuns']} robustness runs withheld a ship recommendation."],
        ["So what should we try instead? Gemini proposes offers, and the agent rehearses each one on synthetic shoppers. It ranks the offers by the evidence and selects a multibuy deal for a live test.",
         "The agent writes a power plan and binds the exact proposal to a hash. The power plan tells the owner how much exposure the experiment needs before making a decision.",
         "An earlier attempt with a consumed hash was refused. This time approval comes through a GitHub issue comment. Hark posted it from Frank's account at his explicit direction. The agent can read the comment and has no GitHub write access.",
         f"With approval verified, Smoke experiment {agent['id']} is created and started in {agent['seconds']} seconds. The agent sends traffic from {agent['shoppers']} generated shoppers and waits for Flagsmith to refresh the results.",
         f"Margin is up {float(margin[0]):.1f} percent. Its lower bound is up {float(margin[1]):.2f} percent, above the guardrail. The agent leaves the kill switch alone.",
         f"Revenue is up {float(revenue[0]):.1f} percent, and the interval crosses zero. It's inconclusive. With revenue still inconclusive, the owner closes it with control and keeps the power plan for the next run."],
        ["Any agent can run this loop with the Agent Skill and the official Flagsmith CLI. It gives the operator a repeatable way to inspect the experiment and approve changes.",
         "There are three gates. Approve enrollment, approve rollout after reading the results, and approve retiring the losing arm. A tampered rollout payload was refused before it changed anything.",
         f"Smoke experiment {skill['id']} used a synthetic canary with a planted effect. The winner shipped at {skill['weight']} percent, and both local and remote SDK checks verified it.",
         f"The skill and recorded command output used {skill['tokens']} tokens. In the paired read benchmark, jq cut output tokens by about {skill['savings']} percent."],
        ["Now run it in your own stores. Flagsmith Retail Edition is self hosted on Google Cloud. Use store segments for targeting, and use the promotion calendar to see what's scheduled.",
         f"We engaged the real kill switch on the staging environment. SDK reads for {len(retail['probes'])} store probes showed that all effective promotions were paused. We disengaged the switch and verified that the original assignments were restored.",
         f"Self hosted experiment {retail['id']} reached the same verdict as Cloud. The challenger breached the margin guardrail, so the store keeps the control offer."],
        ["Start with an idea and rehearse it. Test it and decide on the evidence. Get approval before shipping the winner, or pause the promo when the guardrail calls for it.",
         "Then go back to the shop floor for the next idea. Find Shopfloor Lab on GitHub to replay the experiments and inspect the evidence."],
    ]
    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE))),
    )
    client = vertex()

    def synthesize(sentence, attempt=1):
        text = speech_text(sentence)
        if attempt % 2 == 0:
            text = text.replace("Flag-smith", "Flag smith")
        response = client.models.generate_content(model=TTS_MODEL, contents=text, config=config)
        return next(part.inline_data.data for part in response.candidates[0].content.parts
                    if part.inline_data and part.inline_data.mime_type.startswith("audio/"))


    def normalize(audio, tempo):
        if not audio.startswith(b"RIFF"):
            audio_format = ["-f", "s16le", "-ar", "24000", "-ac", "1"]
        else:
            audio_format = []
        trim = "silenceremove=start_periods=1:start_threshold=-48dB:start_silence=0.02"
        return subprocess.run([
            "ffmpeg", "-v", "error", *audio_format, "-i", "pipe:0",
            "-af", f"{trim},areverse,{trim},areverse,atempo={tempo},apad=pad_dur=0.12",
            "-f", "s16le", "-ar", "24000", "-ac", "1", "pipe:1",
        ], input=audio, stdout=subprocess.PIPE, check=True).stdout

    groups = [[re.split(r"(?<=[.!?])\s+", beat) for beat in chapter] for chapter in chapters]
    indices = range(len(groups)) if args.chapter is None else [args.chapter]
    manifest = VIDEO / "src/narration.json"
    timing = [[] for _ in groups] if args.chapter is None else json.loads(manifest.read_text())
    sentences = [sentence for index in indices for beat in groups[index] for sentence in beat]
    def verify_clip(item):
        number, sentence, audio = item
        attempts = []
        for attempt in range(1, 6):
            try:
                if audio is None:
                    audio = synthesize(sentence, attempt)
                clip = normalize(audio, tempo)
                transcript = transcribe(client, wav_bytes(clip), "audio/wav")
                score = similarity(sentence, transcript)
                forbidden = bool(FORBIDDEN.search(transcript))
                terms_match = matches_terms(sentence, transcript)
                attempts.append(f"Attempt {attempt} — {score:.3%}, forbidden words "
                                f"{'found' if forbidden else 'absent'}, key terms "
                                f"{'match' if terms_match else 'differ'} — {transcript}")
                if score >= MIN_SIMILARITY and terms_match and not forbidden:
                    print(f"{number:02d} PASS {score:.3%} (attempt {attempt})", flush=True)
                    return clip, attempts
                print(f"{number:02d} retry {score:.3%}: {transcript}", flush=True)
            except (genai.errors.APIError, StopIteration) as error:
                attempts.append(f"Attempt {attempt} — {type(error).__name__}: {error}")
                time.sleep(attempt)
            audio = None
        return None, attempts

    def draft(sentence):
        try:
            return synthesize(sentence)
        except (genai.errors.APIError, StopIteration):
            return None

    tempo = 1.0
    with ThreadPoolExecutor(max_workers=5) as pool:
        raw = list(pool.map(draft, sentences))
        available = [audio for audio in raw if audio is not None]
        if args.chapter is None and available:
            estimated = sum(map(len, pool.map(lambda audio: normalize(audio, 1.0), available)))
            estimated = estimated / 48000 * len(raw) / len(available)
            if not 210 <= estimated <= 270:
                tempo = estimated / 240
        print(f"Using tempo {tempo:.3f}", flush=True)
        results = list(pool.map(verify_clip, ((i, sentence, audio)
                                            for i, (sentence, audio) in enumerate(zip(sentences, raw), 1))))
    passed = sum(clip is not None for clip, _ in results)
    summary = (f"{passed}/{len(sentences)} sentence WAVs passed the {MIN_SIMILARITY:.0%} similarity, "
               "key-term, and forbidden-word checks.")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    clip_dir = REPORT.parent / "remotion-sentences"
    clip_dir.mkdir(exist_ok=True)
    with REPORT.open("w") as report:
        report.write(f"# Narration check\n\n{summary}\n\n"
                     f"Synthesis {TTS_MODEL}, {VOICE}. Transcription {TRANSCRIPTION_MODEL}.\n")
        for number, (sentence, (clip, attempts)) in enumerate(zip(sentences, results), 1):
            if clip is not None:
                chapter = args.chapter
                name = f"{number:02d}" if chapter is None else f"chapter-{chapter}-{number:02d}"
                (clip_dir / f"{name}.wav").write_bytes(wav_bytes(clip))
            report.write(f"\n## {number:02d} {'PASS' if clip is not None else 'FAIL'}\n\n"
                         f"**Script** — {sentence}\n\n")
            report.writelines(f"- {attempt}\n" for attempt in attempts)
    print(summary, flush=True)
    if passed != len(sentences):
        raise SystemExit(f"Narration failed verification. See {REPORT}")

    tracks = VIDEO / "public/audio"
    tracks.mkdir(parents=True, exist_ok=True)
    clips = (clip for clip, _ in results)
    for index in indices:
        cues = []
        offset = 0
        with wave.open(str(tracks / f"{index}.wav"), "wb") as output:
            output.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            for beat, sentences in enumerate(groups[index]):
                for sentence in sentences:
                    clip = next(clips)
                    cues.append({"text": sentence, "beat": beat, "sample": offset})
                    output.writeframesraw(clip)
                    offset += len(clip) // 2
        timing[index] = cues
        print(index, round(offset / 24000, 2), flush=True)
    manifest.write_text(json.dumps(timing, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
