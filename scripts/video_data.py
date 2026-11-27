"""Build the demo's public evidence from the checked-in experiment records."""
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VIDEO = ROOT / "video"


def read(path):
    return (ROOT / path).read_text()


def match(pattern, source):
    found = re.search(pattern, source, re.M)
    if not found:
        raise ValueError(f"Missing demo evidence: {pattern}")
    return found.groups()


def main():
    report = json.loads(read("runs/rehearsal-live-956/report.json"))
    snapshot = json.loads(read("runs/rehearsal-live-956/flagsmith.json"))
    control, variant = (report[key] for key in ("control_key", "variant_key"))
    metrics = [metric["inference"][variant] for metric in snapshot["results"]["payload"]["metrics"]]
    reconciliation = read("docs/RECONCILIATION.md")
    aa = match(r"## Experiment (\d+)\n\nArm order is a", reconciliation)[0]
    zero_coverage = re.findall(r"\| [+-][\d.]+% \[(-[\d.]+), (\+[\d.]+)\] \| [+-][\d.]+pp",
                               reconciliation.split(f"## Experiment {aa}")[1])
    assert len(zero_coverage) == len(metrics)
    point_matches = re.findall(r"\| ([+-][\d.]+)pp \[", reconciliation)
    assert len(point_matches) == 2 * len(metrics) and all(float(value) == 0 for value in point_matches)
    robustness = read("docs/ROBUSTNESS.md")
    held, runs = match(r"^(\d+) of (\d+) runs returned", robustness)

    live = read("docs/evidence/t2-live-1508.md")
    live_id, comment = match(r"issues/(\d+)#issuecomment-(\d+)", live)
    experiment, = match(r"Experiment (\d+) · .* · running", live)
    seconds, = match(r"Approve and start finished in ([\d.]+)s", live)
    shoppers, = match(r"([\d,]+) generated shoppers", live)
    margin_bound, limit = match(r"margin CI bound ([+-][\d.]+)% · limit ([+-][\d.]+)%", live)
    exposures_live = match(r"([\d,]+) / ([\d,]+) exposures", live)
    live_metrics = [match(rf"{key} ([+-][\d.]+)% \[([+-][\d.]+)%, ([+-][\d.]+)%\]", live)
                    for key in ("revenue", "gross margin", "store visit")]
    rank = re.findall(r"^\| (.*?) \| (Run it live \(sized\)|Redesign|Don't bother) \|$", live, re.M)
    approval, = match(r"Plan SHA-256: `([a-f0-9]{64})`", live)
    required_shoppers, required_days = match(r"Power plan: ([\d,]+) exposed shoppers over (\d+) days", live)
    stale, = match(r"consumed hash `([\da-f]+)` was refused", read("runs/agent/smoke-apply.md"))
    assert margin_bound == live_metrics[1][1]
    assert "Margin guardrail clears. Experiment remains running." in live

    retail = read("retail/DEPLOY_GCP.md")
    retail_id, = match(r"### Experiment (\d+) results", retail)
    exposures = match(r"counted ([\d,]+) exposed synthetic shoppers in `control` and ([\d,]+) in `bogo_half`", retail)
    retail_metrics = re.findall(r"^\| (?:Revenue|Gross margin).*? \| (.*?) \| (.*?) \|$", retail, re.M)
    assert len(retail_metrics) == 2
    kill = read("retail/evidence/kill-switch-live.md")
    probes = re.findall(r"^\| `retail-probe-(.*?)` \| `(.*?)` \| `(.*?)` \| `(.*?)` \|$", kill, re.M)
    assert probes and all(before == after and paused == "none" for _, before, paused, after in probes)

    skill_folder, = (ROOT / "skills").glob("*/demo/transcript-v2.md")
    skill = skill_folder.read_text()
    tokens, = match(r"Skill plus all command output\*\* \| \*\*([\d,]+)", skill)
    skill_id, = match(r"^# Smoke proof · experiment #(\d+)", skill)
    weight, = match(r'"key":"loyalty_banner","value":"loyalty_banner","weight":(\d+)', skill.rsplit("flagsmith flag get loyalty_banner_v2", 1)[1])
    assert "Both remote and local SDK evaluation then returned the winner" in skill
    assert "hash refusal before a write" in skill
    gate_count = len(set(re.findall(r"\bgate (\d+)", skill, re.I)))
    benchmark = skill_folder.with_name("transcript.md").read_text()
    savings, = match(r"Shaping reduced output by \*\*([\d.]+)%", benchmark)
    data = {
        "repo": "github.com/Xuefeng-Zhu/shopfloor-lab",
        "cloud": {
            "id": report["instrumentation"]["experiment_id"], "flag": report["flag_key"],
            "offers": [report["offers"][key]["label"] for key in (control, variant)],
            "arms": [report["srm"]["counts"][key] for key in (control, variant)],
            "metrics": metrics, "confidence": 1 - report["power_plan"]["alpha"],
            "tolerance": report["guardrails"][0]["tolerance"],
            "aa": int(aa), "held": int(held), "robustnessRuns": int(runs),
        },
        "agent": {
            "rank": rank, "approved": approval, "stale": stale,
            "issue": live_id, "comment": comment, "id": int(experiment), "seconds": float(seconds),
            "shoppers": shoppers, "arms": exposures_live, "metrics": live_metrics, "limit": limit,
            "required_shoppers": required_shoppers, "required_days": required_days,
        },
        "retail": {"id": int(retail_id), "arms": exposures, "metrics": retail_metrics, "probes": probes},
        "skill": {"id": int(skill_id), "weight": int(weight), "tokens": tokens,
                  "gates": gate_count, "savings": round(float(savings))},
    }
    (VIDEO / "src/data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    screens = VIDEO / "public/screens"
    screens.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "web/shots/mid.png", screens / "replay-town.png")
    shutil.copyfile(ROOT / "retail/shots-live/retail-console.png", screens / "retail-console.png")


if __name__ == "__main__":
    main()
