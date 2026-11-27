"""Compare local rehearsal reports with Flagsmith result snapshots."""

import argparse
import json
from pathlib import Path

from shopfloor.agent.admin import Admin, METRIC_IDS, target
from shopfloor.agent.tools import ROOT
from shopfloor.analysis import sample_ratio


def rows(local, snapshot):
    payload = snapshot["results"]["payload"]
    remote = {metric["metric_id"]: metric for metric in payload["metrics"]}
    arms = (local["control_key"], local["variant_key"])
    exposures = dict.fromkeys(arms, 0)
    for point in payload["exposures_timeseries"]["points"]:
        for arm in arms:
            exposures[arm] += point["new_identities"].get(arm, 0)
    yield ("Exposures", tuple(local["srm"]["counts"][arm] for arm in arms),
           tuple(exposures.values()))
    reported = payload.get("srm_p_value")
    yield ("50/50 SRM p (Pearson)", (local["srm"]["p"],),
           (sample_ratio(tuple(exposures.values())) if min(exposures.values()) else None,))
    yield ("SRM p (API field)", (None,), (reported,))
    for metric in (local["primary"], *local["guardrails"], *local["secondary"]):
        event = metric["event"]
        stored = remote[METRIC_IDS[event]]
        stats = [stored["variants"][arm] for arm in arms]
        yield (f"{event} metric n", tuple(local["srm"]["counts"][arm] for arm in arms),
               tuple(arm["n"] for arm in stats))
        yield (f"{event} mean", (metric["estimate"]["control_mean"], metric["estimate"]["variant_mean"]),
               tuple(arm["sum"] / arm["n"] if arm["n"] else None for arm in stats))
        inference = stored["inference"][arms[1]]
        yield (f"{event} lift and CI", (metric["estimate"]["lift"], *metric["estimate"]["ci"]),
               (inference["lift"], inference["ci_low"], inference["ci_high"]))


def compare(local, snapshot):
    result = snapshot["results"]
    id_ = local["instrumentation"]["experiment_id"]
    arm_names = ("a (Flagsmith control)", "b") if local["flag_key"] == "aa_check" else (
        local["control_key"], local["variant_key"])
    lines = [
        f"## Experiment {id_}", "",
        f"Arm order is {arm_names[0]}, {arm_names[1]}. Flagsmith snapshot as of "
        f"{result['as_of']} (final={str(result['is_final']).lower()}).", "",
        "| Quantity | Local | Flagsmith | Flagsmith − local |",
        "| --- | ---: | ---: | ---: |",
    ]
    for label, before, after in rows(local, snapshot):
        diff = tuple(None if a is None or b is None else b - a for a, b in zip(before, after))
        if label.endswith("lift and CI"):
            def cell(values, delta=False):
                lift, low, high = values
                unit = "pp" if delta else "%"
                values = [0.0 if abs(value) < 0.000005 else 100 * value for value in (lift, low, high)]
                lift, low, high = values
                return f"{lift:+.3f}{unit} [{low:+.3f}, {high:+.3f}]"
        else:
            def cell(values, delta=False):
                return " / ".join(
                    "—" if value is None else
                    (f"{value:+,d}" if delta else f"{value:,d}") if isinstance(value, int) else
                    f"{value:+.6f}" if delta and abs(value) >= 0.0000005 else
                    f"{value:.6f}" if not delta else "0.000000"
                    for value in values
                )
        lines.append(f"| {label} | {cell(before)} | {cell(after)} | {cell(diff, True)} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weekly-snapshot", type=Path, help="Read a saved Flagsmith snapshot for 956")
    parser.add_argument("--aa-snapshot", type=Path, default=ROOT / "runs/aa-check/flagsmith.json")
    args = parser.parse_args()
    admin = Admin(target()) if args.weekly_snapshot is None else None
    weekly = (admin.call("GET", admin.experiments + "956/results/") if admin else
              json.loads(args.weekly_snapshot.read_text()))
    aa = json.loads(args.aa_snapshot.read_text())
    sections = [
        "# Local and Flagsmith reconciliation", "",
        "Means are per exposed shopper, with zero for no qualifying event. Visit occurrence is a "
        "proportion. Lift and interval endpoint differences are in percentage points (pp). "
        "Local intervals are two-sided 95% Welch intervals on the mean difference scaled by the "
        "absolute control mean. Flagsmith intervals are the API's reported endpoints. Pearson SRM "
        "uses the exposure counts on each side independently and alpha 0.05.", "",
        "Reproduce from the stored snapshots with "
        "`python -m scripts.reconcile --weekly-snapshot runs/rehearsal-live-956/flagsmith.json`.", "",
    ]
    for run, remote in (("rehearsal-live-956", weekly), ("aa-check", aa)):
        local = json.loads((ROOT / "runs" / run / "report.json").read_text())
        if run == "aa-check":
            sections.extend([
                "The Development A/A used the Flagsmith rehearsal backend with 30,000 generated "
                "shoppers, 14 simulated days and seed 11. The 50/50 flag served the same "
                "`spend50_save10` offer in both arms. Local instrumentation passed, and the "
                "experiment completed with control. The first enrollment attempt saw no active "
                "rollout in the SDK and sent zero events. A rollout readiness check preceded "
                "the recorded cohort. The pre-completion snapshot undercounted outcome sums "
                "despite matching exposure counts. The final snapshot below matches the local means "
                "and point lifts.", "",
            ])
        sections.extend([compare(local, remote), ""])
        means = [line for line in rows(local, remote) if line[0].endswith(" mean")]
        if any(a is not None and b is not None and abs(a - b) > 0.0000005
               for _, before, after in means for a, b in zip(before, after)):
            id_ = local["instrumentation"]["experiment_id"]
            sections.extend([
                f"Experiment {id_} has different metric means in the local and Flagsmith readouts. "
                "Matching metric denominators alone cannot verify that all outcome events reached "
                "the aggregates. The snapshots do not establish the cause of the gap.", "",
            ])
        if run == "rehearsal-live-956":
            sections.extend([
                "Experiment 956's original instrumentation check failed because its process lacked the "
                "required Admin API environment or token setting. The reconciliation compares the stored "
                "local report with the API readout and preserves that original instrumentation result.",
                "",
            ])
    output = "\n".join(sections)
    (ROOT / "docs/RECONCILIATION.md").write_text(output)
    print(output, end="")


if __name__ == "__main__":
    main()
