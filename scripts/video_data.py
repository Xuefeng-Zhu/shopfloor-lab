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

    agent = read("runs/agent/demo-run.txt")
    plan, _ = json.JSONDecoder().raw_decode(agent[agent.index("\n{") + 1:])
    rows = [tuple(cell.strip() for cell in row.split("│")[1:6])
            for row in agent.splitlines() if re.match(r"^│ \d", row)]
    assert len(rows) == int(match(r"Generating (\d+) candidates", agent)[0])
    smoke = read("runs/agent/smoke-apply.md")
    approval, stale = match(r"Frank replied `approve ([\da-f]+)` in chat\. A first reply carrying the\nconsumed hash `([\da-f]+)` was refused", smoke)
    draft, = match(r'"experiment_id": (\d+)', smoke)
    seconds, = match(r"# elapsed ([\d.]+) s", smoke)
    deleted, gone = match(r"Cleanup: DELETE\s+experiment \d+ → (\d+), DELETE feature \d+ → \d+; readbacks of both → (\d+)", smoke)
    assert re.search(rf'"id":{draft}.*"started_at":null.*"status":"created"', smoke)

    retail = read("retail/DEPLOY_GCP.md")
    retail_id, = match(r"### Experiment (\d+) results", retail)
    exposures = match(r"counted ([\d,]+) exposed synthetic shoppers in `control` and ([\d,]+) in `bogo_half`", retail)
    retail_metrics = re.findall(r"^\| (?:Revenue|Gross margin).*? \| (.*?) \| (.*?) \|$", retail, re.M)
    assert len(retail_metrics) == 2
    compose, = match(r"^(sudo docker compose -f docker-compose.yml .*? \\\n  --profile experimentation up -d)$", retail)

    skill_folder, = (ROOT / "skills").glob("*/demo/transcript.md")
    skill = skill_folder.read_text()
    tokens = [int(match(pattern + r" \| ([\d,]+) \|", skill)[0].replace(",", ""))
              for pattern in (r"Current `SKILL.md`", r"Five Smoke reads with `--jq`", r"Same five Smoke reads with full `--json`")]
    savings, = match(r"Shaping reduced output by \*\*([\d.]+)%", skill)
    skill_id, = match(r"\*\*Experiment\*\* (\d+)", skill)
    rollout = skill.split('{"id":' + skill_id + ',"rollout_decision":"variant"', 1)[1]
    weight, = match(r'"key":"free_shipping_banner","value":"free_shipping_banner","weight":(\d+)', rollout)
    assert int(weight) > 0
    assert "approve mismatched" in skill and '"rollout_decision":"variant"' in skill
    commands = [command.replace("/api/v1/environments/HxwrLNtE6oBEBqGbX4kqPG", '$ENV')
                for command in re.findall(r"^   (flagsmith (?:config|evaluate checkout_banner).*?--jq .*?)$", skill, re.M)]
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
            "rank": rows, "winner": plan["params"]["config"]["offers"]["treatment"]["label"],
            **plan["params"]["power_plan"], "rehearsalHash": plan["sha256"],
            "approved": approval, "stale": stale, "draft": int(draft), "seconds": float(seconds),
            "deleted": int(deleted), "gone": int(gone),
        },
        "retail": {"id": int(retail_id), "arms": exposures, "metrics": retail_metrics, "compose": compose},
        "skill": {"id": int(skill_id), "weight": int(weight), "skillTokens": tokens[0],
                  "jqTokens": tokens[1], "jsonTokens": tokens[2], "savings": round(float(savings)),
                  "commands": [commands[0], commands[-1]]},
    }
    (VIDEO / "src/data.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    screens = VIDEO / "public/screens"
    screens.mkdir(parents=True, exist_ok=True)
    for name in ("flagsmith-dashboard.png", "retail-console.png"):
        shutil.copyfile(ROOT / "retail/shots-live" / name, screens / name)


if __name__ == "__main__":
    main()
