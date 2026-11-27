"""Generate one Vertex voiceover WAV per chapter from the demo evidence."""
import argparse
import json
import subprocess
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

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
        ["The next operator can run the workflow from a skill. The skill points the agent to the Flagsmith CLI and uses J Q to keep the fields it needs.",
         "A human reviews the start plan and later approves the rollout separately. A changed payload fails the manifest hash check.",
         f"In Smoke experiment {skill['id']}, the checkout banner wins on synthetic traffic with a planted effect. The CLI and SDK verify the winning banner at {skill['weight']} percent.",
         f"Across the same reads, full JSON uses {skill['jsonTokens']:,} tokens. J Q brings that down to {skill['jqTokens']}, about {skill['savings']} percent less. The skill itself is {skill['skillTokens']} tokens."],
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

    def synthesize(item):
        index, cues = item
        script = "\n".join(cues)
        response = client.models.generate_content(
            model="gemini-3.8-flash-tts",
            contents="Read the script verbatim, warm and confident, at a brisk documentary pace. "
                     "Take only a brief breath between paragraphs.\n\n" + script,
            config=config,
        )
        audio = next(part.inline_data.data for part in response.candidates[0].content.parts
                     if part.inline_data and part.inline_data.mime_type.startswith("audio/"))
        target = VIDEO / f"public/audio/{index}.wav"
        with TemporaryDirectory(prefix="shopfloor-voice-") as folder:
            raw = Path(folder) / "narration.wav"
            if audio.startswith(b"RIFF"):
                raw.write_bytes(audio)
            else:
                with wave.open(str(raw), "wb") as output:
                    output.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
                    output.writeframes(audio)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw),
                            "-af", "atempo=1.29", str(target)], check=True)
        with wave.open(str(target)) as output:
            print(index, round(output.getnframes() / output.getframerate(), 2), flush=True)

    (VIDEO / "public/audio").mkdir(parents=True, exist_ok=True)
    (VIDEO / "src/narration.json").write_text(json.dumps(chapters, ensure_ascii=False, indent=2) + "\n")
    if args.chapter is not None:
        synthesize((args.chapter, chapters[args.chapter]))
    else:
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(synthesize, enumerate(chapters)))


if __name__ == "__main__":
    main()
