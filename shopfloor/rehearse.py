"""Run and report a preregistered synthetic experiment."""

import json
import math
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from scipy.stats import t

from .analysis import sample_ratio
from .power import required_per_arm
from .rehearsal_backend import FlagsmithRehearsal, OfflineRehearsal
from .rehearsal_config import RehearsalConfig
from .simulate import simulate


def estimate(control, variant, alpha):
    if min(len(control), len(variant)) < 2:
        return None
    a, b = float(control.mean()), float(variant.mean())
    diff = b - a
    variances = [float(group.var(ddof=1)) / len(group) for group in (control, variant)]
    variance = sum(variances)
    half_width = 0.0
    if variance:
        degrees = variance**2 / sum(v**2 / (len(group) - 1)
                                    for v, group in zip(variances, (control, variant)))
        half_width = float(t.ppf(1 - alpha / 2, degrees)) * math.sqrt(variance)
    low, high = diff - half_width, diff + half_width
    return {
        "control_mean": a, "variant_mean": b,
        "difference": diff, "difference_ci": [low, high],
        "lift": diff / abs(a) if a else None,
        "ci": [low / abs(a), high / abs(a)] if a else None,
    }


def directional_bounds(metric):
    low, high = metric["estimate"]["ci"]
    return (low, high) if metric["direction"] == "increase" else (-high, -low)


def decide(primary, guardrails, mde, powered, srm_pass=True, instrumentation_pass=True,
           *, can_size=True):
    if not instrumentation_pass:
        return "Redesign", "Flagsmith instrumentation checks failed."
    if not srm_pass:
        return "Redesign", "The sample-ratio check failed or could not be evaluated."
    effect = primary["estimate"]
    if effect is None or effect["ci"] is None:
        return "Redesign", "Primary relative effect could not be estimated."
    _, high = directional_bounds(primary)
    expected = effect["lift"] * (1 if primary["direction"] == "increase" else -1)
    if high < 0:
        return "Don't bother", "The primary interval is entirely in the unfavorable direction."
    if expected < mde / 2 and high < mde:
        return "Don't bother", "Expected primary lift is below half the MDE and its interval misses the MDE."
    for guardrail in guardrails:
        result = guardrail["estimate"]
        if result is None or result["ci"] is None:
            return "Redesign", f"Guardrail {guardrail['event']} could not be evaluated."
        low, _ = directional_bounds(guardrail)
        if low < -guardrail["tolerance"]:
            return "Redesign", f"Guardrail {guardrail['event']} could breach its tolerance."
    if expected < mde:
        return "Redesign", "Expected primary lift falls short of the preregistered MDE."
    if not powered:
        if not can_size:
            return "Redesign", "A live sample size could not be estimated."
        return "Run it live (sized)", "The rehearsal is underpowered. Use the live power plan."
    return "Run it live", "Expected primary lift reaches the MDE, guardrails clear, and enrollment meets the power plan."


def build_report(frame, config: RehearsalConfig, assigner, backend, shoppers, days, seed):
    frame = frame.assign(visit_occurrence=frame["visits"].gt(0).astype(int))
    metrics = (config.primary, *config.guardrails, *config.secondary)

    def summarize(data):
        groups = [data.loc[data["variant"].eq(arm)] for arm in config.arms]
        counts = dict(zip(config.arms, map(len, groups)))
        results = [
            {**asdict(metric), "estimate": estimate(*(group[metric.column] for group in groups), config.alpha)}
            for metric in metrics
        ]
        return counts, results

    counts, (primary, *effects) = summarize(frame)
    guardrails = effects[:len(config.guardrails)]
    secondary = effects[len(config.guardrails):]
    enrolled = sum(counts.values())
    srm_p = sample_ratio(tuple(counts.values())) if min(counts.values()) >= 1 and enrolled >= 10 else None
    srm_pass = srm_p is not None and srm_p >= config.alpha
    instrumentation = assigner.instrumentation(counts)
    control, variant = (frame.loc[frame["variant"].eq(arm), config.primary.column] for arm in config.arms)
    plan = {"mde": config.mde, "alpha": config.alpha, "power": config.power,
            "followup_days": days, "enrolled_per_wave": enrolled,
            "required_per_arm": None, "required_shoppers": None, "required_days": None,
            "powered": False}
    try:
        required = required_per_arm(control, config.mde, alpha=config.alpha, power=config.power, variant=variant)
    except (ValueError, OverflowError) as error:
        plan["error"] = str(error)
    else:
        # Every generated cohort gets the full simulated follow-up. Scale using
        # complete independent waves at the observed enrollment pace.
        waves = math.ceil(required / min(counts.values()))
        plan.update(required_per_arm=required, required_shoppers=2 * required,
                    required_days=waves * days, powered=waves == 1)
    segments = {}
    for name, subset in {
        "multibuy_lovers": frame.loc[frame["deal_type"].eq("multibuy")],
        "large_households": frame.loc[frame["household_size"].ge(4)],
    }.items():
        segment_counts, effects = summarize(subset)
        segments[name] = {"counts": segment_counts, "effects": effects}
    verdict, reason = decide(primary, guardrails, config.mde, plan["powered"], srm_pass,
                             instrumentation["status"] != "failed",
                             can_size=plan["required_shoppers"] is not None)
    return {
        "flag_key": config.flag_key, "control_key": config.control_key, "variant_key": config.variant_key,
        "offers": config.offers, "backend": backend, "shoppers": shoppers, "days": days,
        "seed": seed, "behaviour_model": config.behaviour.model if config.behaviour else "none",
        "instrumentation": instrumentation, "srm": {"counts": counts, "p": srm_p, "passed": srm_pass},
        "power_plan": plan, "primary": primary, "guardrails": guardrails, "secondary": secondary,
        "segments": segments,
        "verdict": verdict, "reason": reason,
    }


def render_report(report):
    plan = report["power_plan"]
    confidence = f"{1 - plan['alpha']:.1%}".replace(".0%", "%")

    def effect_line(metric, guardrail=False):
        effect = metric["estimate"]
        tolerance = f", tolerance {metric['tolerance']:.2%}" if guardrail else ""
        name = f"{metric['event']}/{metric['aggregation']} ({metric['direction']}{tolerance})"
        if effect is None:
            return f"- {name} — insufficient observations"
        means = f"{effect['control_mean']:.3f} → {effect['variant_mean']:.3f} per shopper"
        if effect["ci"] is None:
            low, high = effect["difference_ci"]
            return f"- {name} — {means}, difference {effect['difference']:+.3f} [{low:+.3f}, {high:+.3f}]"
        low, high = effect["ci"]
        return f"- {name} — {means}, lift {effect['lift']:+.2%} [{low:+.2%}, {high:+.2%}]"

    def arm_counts(counts):
        return ", ".join(f"{arm} {n:,}" for arm, n in counts.items())

    instrumentation = report["instrumentation"]
    lines = [
        f"# Experiment rehearsal · {report['flag_key']}", "",
        f"**{report['verdict']}** — {report['reason']}", "",
        f"{report['backend']} · {report['shoppers']:,} generated shoppers · {report['days']} days · "
        f"seed {report['seed']} · {report['behaviour_model']}", "",
        *(f"- {key} — {offer['label']}" for key, offer in report["offers"].items()), "",
        "## Instrumentation", "", f"**{instrumentation['status']}**",
    ]
    if instrumentation["status"] == "skipped":
        lines.append(instrumentation["reason"])
    else:
        lines.extend([
            "",
            f"- Flag resolved for all eligible identities — {instrumentation['flag_resolved']}",
            f"- Both arms served — {instrumentation['both_arms_served']}",
            f"- Events accepted by the API — {arm_counts(instrumentation['events_sent'])}",
            f"- Events queued — {arm_counts(instrumentation['events_queued'])}",
            f"- Metrics — {instrumentation['metrics_error'] or instrumentation['metrics_match']}",
        ])
        if instrumentation["unresolved"]:
            lines.append(f"- Unresolved identities — {arm_counts(instrumentation['unresolved'])}")
    srm = report["srm"]
    status = "unavailable" if srm["p"] is None else f"{'pass' if srm['passed'] else 'fail'}, p={srm['p']:.4g}"
    lines.extend(["", "## Sample-ratio mismatch", "",
                  f"50/50 split · {arm_counts(srm['counts'])} · {status}", "",
                  "## Power plan", "",
                  f"Relative MDE {plan['mde']:.2%} · alpha {plan['alpha']:.4g} · target power {plan['power']:.1%}"])
    if plan["required_per_arm"] is None:
        lines.append(f"Power estimate unavailable. {plan['error']}")
    else:
        lines.append(f"Require {plan['required_per_arm']:,} exposed shoppers per arm "
                     f"({plan['required_shoppers']:,} total) and {plan['required_days']:,} days "
                     f"at the simulated enrollment pace in independent {plan['followup_days']}-day cohorts.")
    lines.extend(["", f"## Expected effects · {confidence} confidence intervals", "",
                  effect_line(report["primary"]),
                  *(effect_line(metric, True) for metric in report["guardrails"]),
                  *(effect_line(metric) for metric in report["secondary"])])
    for name, segment in report["segments"].items():
        lines.extend(["", f"### {name}", "", arm_counts(segment["counts"]), "",
                      *(effect_line(metric, 0 < index <= len(report["guardrails"])) for index, metric in enumerate(segment["effects"]))])
    return "\n".join(lines) + "\n"


def run_report(config: RehearsalConfig, backend: str, shoppers: int, days: int, seed: int) -> dict:
    assigner = OfflineRehearsal(config) if backend == "offline" else FlagsmithRehearsal(config)
    frame = simulate(shoppers, days, assigner, seed=seed, behaviour=config.behaviour)
    return build_report(frame, config, assigner, backend, shoppers, days, seed)


def rehearse(config, backend, shoppers, days, seed, out: Path | None):
    report = run_report(config, backend, shoppers, days, seed)
    markdown = render_report(report)
    if out is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
        out = Path("runs") / timestamp / "report.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    out.write_text(markdown)
    return markdown, out
