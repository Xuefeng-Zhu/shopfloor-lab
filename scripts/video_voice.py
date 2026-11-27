"""Synthesize narration sentences with Vertex and assemble timed chapter WAVs."""
import argparse
import json
import re
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from google import genai
from google.genai import types

VIDEO = Path(__file__).resolve().parents[1] / "video"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chapter", type=int, choices=range(6), help="Regenerate just this zero-based chapter")
    args = parser.parse_args()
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
         "Don't ship. Return the flag to control. The A A intervals cover zero, and the local and Flagsmith counts and point estimates match.",
         f"All {cloud['robustnessRuns']} robustness runs withhold a ship recommendation. So the owner asks for another idea."],
        [f"Gemini proposes {len(agent['rank'])} offers. Shopfloor rehearses them all, then ranks them by the evidence. {sized} get sized live plans. The other offers go back for redesign.",
         f"{agent['winner']} comes first. Its plan calls for {agent['required_shoppers']:,} shoppers over {agent['required_days']} days. The agent prints a hash for the proposed plan.",
         "Smoke uses a separate plan. A reply with the old hash is refused. Frank approves the current hash, and only then can the agent write.",
         f"Draft experiment {agent['draft']} is created in {agent['seconds']} seconds. The official CLI verifies the draft. Delete returns {agent['deleted']}, and a follow-up read returns {agent['gone']}."],
        ["Now take the same workflow to a self-hosted retail stack. Docker Compose brings up Flagsmith, Postgres, ClickHouse and the retail console on a Google Cloud virtual machine.",
         "Group stores and shoppers by region, format, loyalty and basket. Schedule the next promotion on the calendar, with a confirmation step on the emergency pause.",
         f"On that same stack, experiment {retail['id']} records {retail['arms'][0]} control exposures and {retail['arms'][1]} challenger exposures.",
         f"Revenue drops {retail['metrics'][0][0].strip('−%')} percent and margin drops {retail['metrics'][1][0].strip('−%')} percent. The margin guardrail gives us the same verdict as Cloud. Keep control."],
        ["The next operator can run the workflow from a skill. The skill points the agent to the Flagsmith CLI and uses a jay-queue filter to keep the fields it needs.",
         "A human reviews the start plan and later approves the rollout separately. A changed payload fails the manifest hash check.",
         f"In Smoke experiment {skill['id']}, the checkout banner wins on synthetic traffic with a planted effect. The CLI and SDK verify the winning banner at {skill['weight']} percent.",
         f"Across the same reads, full JSON uses {skill['jsonTokens']:,} tokens. The jay-queue filter brings that down to {skill['jqTokens']}, about {skill['savings']} percent less. The skill itself is {skill['skillTokens']} tokens."],
        ["Rehearse the idea. Test it. Decide on the evidence. Get approval and ship the winner when the evidence supports it.",
         "Then head back to the shop floor for the next idea. Find Shopfloor Lab on GitHub and follow the loop yourself."],
    ]
    config = types.GenerateContentConfig(
        response_modalities=["AUDIO"],
        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Charon"))),
    )
    client = genai.Client(vertexai=True, project="fb-ailogic26vrt-3334", location="global",
                          http_options=types.HttpOptions(timeout=100_000))

    def synthesize(sentence):
        response = client.models.generate_content(
            model="gemini-3.8-flash-tts",
            contents="Read this sentence verbatim in a warm, confident documentary voice.\n\n" + sentence,
            config=config,
        )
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
    with ThreadPoolExecutor(max_workers=5) as pool:
        raw = list(pool.map(synthesize, sentences))
        clips = list(pool.map(lambda audio: normalize(audio, 1.15), raw))
        duration = sum(map(len, clips)) / 48000
        if args.chapter is None and not 155 <= duration <= 175:
            tempo = 1.15 * duration / 166
            clips = list(pool.map(lambda audio: normalize(audio, tempo), raw))

    tracks = VIDEO / "public/audio"
    tracks.mkdir(parents=True, exist_ok=True)
    clips = iter(clips)
    for index in indices:
        cues = []
        offset = 0
        with wave.open(str(tracks / f"{index}.wav"), "wb") as output:
            output.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            for beat, sentences in enumerate(groups[index]):
                for sentence in sentences:
                    clip = next(clips)
                    cues.append({"text": sentence.replace("jay-queue", "jq"), "beat": beat, "sample": offset})
                    output.writeframesraw(clip)
                    offset += len(clip) // 2
        timing[index] = cues
        print(index, round(offset / 24000, 2), flush=True)
    manifest.write_text(json.dumps(timing, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
