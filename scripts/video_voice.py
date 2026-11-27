"""Synthesize narration sentences with Vertex and assemble timed chapter WAVs."""
import argparse
import io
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


REPORT = Path("/workspace/work/shopfloor-video/narration-check.md")
VOICE = "Charon"
TTS_MODEL = "gemini-3.8-flash-tts"
TRANSCRIPTION_MODEL = "gemini-3.5-flash"
MIN_SIMILARITY = 0.9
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
    return genai.Client(vertexai=True, project="fb-ailogic26vrt-3334", location="global",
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
    passed = delta <= 0.2 and score >= MIN_SIMILARITY and terms_match and not FORBIDDEN.search(transcript)
    result = (f"## Final MP4 {'PASS' if passed else 'FAIL'}\n\n"
              f"Video {durations['video']:.3f} s, audio {durations['audio']:.3f} s, "
              f"difference {delta:.3f} s. Similarity {score:.3%}. "
              f"Key terms {'match' if terms_match else 'differ'}. "
              f"Forbidden words {'found' if FORBIDDEN.search(transcript) else 'absent'}.\n\n"
              f"**Transcript**\n\n{transcript}\n")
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
    sized = sum(row[2] == "Run it live (sized)" for row in agent["rank"])
    chapters = [
        [f"A store owner has a new idea for the weekly promo. Put a sign in the window and make the {challenger}.",
         f"The offer on the other sign is {control}. Which one would you put in your stores?",
         "A promo that looks good can still lose money. Let's follow that idea from the shop floor to a decision, and see what happens next."],
        ["First, test something real. The YAML names the flag, the offers, the revenue goal and the margin guardrail.",
         "Synthetic shoppers calibrated on dunnhumby baskets stream into both stores. Flagsmith serves the weekly promo and records which offer each shopper saw.",
         f"In experiment {cloud['id']}, revenue falls {abs(cloud['metrics'][0]['lift']):.2%}, and its interval stays below zero. Margin falls {abs(cloud['metrics'][1]['lift']):.2%}. Visits tick up, but the margin guardrail fails.",
         "Don't ship. Return the flag to control. The A/A intervals cover zero, and the local and Flagsmith counts and point estimates match.",
         f"All {cloud['robustnessRuns']} robustness runs withhold a ship recommendation. So the owner asks for another idea."],
        [f"Gemini proposes {len(agent['rank'])} offers. Shopfloor rehearses them all, then ranks them by the evidence. {sized} offers get sized plans for live tests. The other offers go back for redesign.",
         f"{agent['winner']} comes first. Its plan calls for {agent['required_shoppers']:,} shoppers over {agent['required_days']} days. The agent prints a hash for the proposed plan.",
         "Smoke uses a separate plan. A reply with the old hash is refused. Frank approves the current hash, and only then can the agent write.",
         f"Draft experiment {agent['draft']} is created in {agent['seconds']} seconds. The official CLI verifies the draft. DELETE returns {agent['deleted']}, and a follow-up read returns {agent['gone']}."],
        ["Now take the same workflow to a self-hosted retail stack. Docker Compose brings up Flagsmith, Postgres, ClickHouse and the retail console on a Google Cloud virtual machine.",
         "Group stores and shoppers by region, format, loyalty and basket. Schedule the next promotion on the calendar, with a confirmation step on the emergency pause.",
         f"On that same stack, experiment {retail['id']} records {retail['arms'][0]} control exposures and {retail['arms'][1]} challenger exposures.",
         f"Revenue drops {retail['metrics'][0][0].strip('−%')} percent and margin drops {retail['metrics'][1][0].strip('−%')} percent. The margin guardrail gives us the same verdict as the cloud test. Keep control."],
        ["The next operator can run the workflow from a skill. The skill points the agent to the Flagsmith CLI and uses a jq filter to keep the fields it needs.",
         "A human reviews the start plan and later approves the rollout separately. A changed payload fails the manifest hash check.",
         f"In Smoke experiment {skill['id']}, the checkout banner wins on synthetic traffic with a planted effect. The CLI and SDK verify the winning banner at {skill['weight']} percent.",
         f"Across the same reads, full JSON uses {skill['jsonTokens']:,} tokens. The jq filter brings that down to {skill['jqTokens']}, about {skill['savings']} percent less. The skill itself is {skill['skillTokens']} tokens."],
        ["Rehearse the idea. Put it to the test. Decide on the evidence. Get approval and ship the winner when the evidence supports it.",
         "Then head back to the shop floor for the next idea. Find Shopfloor Lab on GitHub and follow the loop yourself."],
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
            if not 155 <= estimated <= 175:
                tempo = estimated / 166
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
