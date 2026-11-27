"""Run the Track 2 approval, traffic, and guardrail flow in Flagsmith Smoke."""

import argparse
import json
import os
import time
from contextlib import contextmanager
from dataclasses import asdict, replace
from unittest.mock import patch

from flagsmith import Flagsmith
from flagsmith.exceptions import FlagsmithFeatureDoesNotExistError

from shopfloor.agent import ledger, tools
from shopfloor.agent.admin import Admin, target
from shopfloor.agent.approvers import GitHubIssueApprover
from shopfloor.agent.cli import Candidate, margin_status, rank, validate_candidate
from shopfloor.agent.llm import provider
from shopfloor.rehearsal_backend import FlagsmithRehearsal
from shopfloor.rehearsal_config import parse_config
from shopfloor.simulate import simulate

ACTOR = "t2_live_run"
BUDGET = {"shoppers": 5_000, "days": 14}
DEFAULT_GOAL = "Increase purchase revenue while protecting gross margin."


class Timeline:
    def __init__(self, dry_run):
        timestamp = ledger.now().strftime("%Y%m%dT%H%M%S.%fZ")
        self.path = ledger.RUN_DIR / f"t2-live-{timestamp}.md"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(f"# Track 2 · {'offline dry run' if dry_run else 'Smoke'}\n\n",
                             encoding="utf-8")

    def note(self, message):
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(f"- {ledger.now().isoformat()} · {message}\n")

    @contextmanager
    def stage(self, name):
        self.note(f"{name} started")
        started = time.monotonic()
        outcome = "finished"
        try:
            yield
        except BaseException as error:
            outcome = f"failed ({type(error).__name__}: {error})"
            raise
        finally:
            self.note(f"{name} {outcome} in {time.monotonic() - started:.2f}s")


def verify_smoke(admin, env_key):
    environment = admin.call("GET", admin.base + "/")
    if (not environment.get("name", "").casefold().startswith("smoke")
            or environment.get("api_key") != admin.environment
            or str(environment.get("project")) != str(admin.project)):
        raise ValueError("Set FLAGSMITH_ENVIRONMENT_ID and FLAGSMITH_PROJECT_ID to Smoke.")
    if not any(row.get("active") and row.get("key") == env_key
               for row in admin.listing(admin.base + "/api-keys/")):
        raise ValueError("Supply an active Smoke server-side SDK key.")


def choose(model, goal, count, timeline):
    configs = json.loads(model.generate(goal, count))
    if not isinstance(configs, list) or len(configs) != count:
        raise ValueError(f"Expected {count} candidate configurations.")
    candidates = []
    seen = set()
    for index, config in enumerate(configs, 1):
        try:
            validate_candidate(config)
            terms = ledger.canonical({key: value for key, value in config["offers"]["treatment"].items()
                                      if key != "label"})
            if terms in seen:
                raise ValueError("Duplicate treatment terms.")
            seen.add(terms)
            report = tools.rehearse(config, actor=ACTOR)
        except ValueError as error:
            timeline.note(f"Candidate {index} rejected · {error}")
            continue
        timeline.note(f"Candidate {index} · {report['verdict']} · {report['reason']}")
        candidates.append(Candidate(index, config, report))
    ranked = rank(candidates)
    for verdict in ("Run it live", "Run it live (sized)"):
        for candidate in ranked:
            if candidate.report["verdict"] == verdict and candidate.guardrail_headroom >= 0:
                timeline.note(f"Selected candidate {candidate.index} · {verdict}")
                return candidate
    raise ValueError("No candidate qualified under the rehearsal or sized rule.")


def print_plan(plan):
    display = asdict(plan)
    display["params"]["target"]["environment"] = "Smoke (environment identifier redacted)"
    print(json.dumps(display, indent=2), flush=True)


def approve(plan, approver, timeline):
    print_plan(plan)
    prefix = next((plan.sha256[:size] for size in range(8, 65)
                   if ledger.unique_prefix(plan, plan.sha256[:size])), None)
    if prefix is None:
        raise ValueError("Plan hash is ambiguous. Create a new plan.")
    print(f"On {approver.issue_url} comment: approve {prefix}", flush=True)
    approval = approver.wait(plan)
    comment = approval.comment
    timeline.note(f"{plan.action} approved by {comment['author']} "
                  f"[comment #{comment['id']}]({comment['html_url']})")
    return tools.apply(plan.id, approval.sha256, confirm=True, actor=ACTOR,
                       approval_prefix=approval.prefix)


def sdk_rows(env_key, flag_name, identities):
    client = Flagsmith(environment_key=env_key, api_url=os.getenv("FLAGSMITH_API_URL"))
    try:
        rows = []
        for identity in identities:
            flags = client.get_identity_flags(identity, transient=True)
            try:
                flag = flags.get_flag(flag_name)
            except FlagsmithFeatureDoesNotExistError:
                rows.append({"identity": identity, "missing": True})
                continue
            rows.append({"identity": identity, "enabled": flag.enabled, "variant": flag.variant,
                         "value": flag.value,
                         "experiment_id": flag.experiment.id if flag.experiment else None,
                         "enrolled": bool(flag.experiment and flag.experiment.in_experiment)})
        return rows
    finally:
        client.close()


def wait_for_sdk(env_key, flag_name, experiment_id, check, pause, *, count=5):
    identities = [f"t2-{experiment_id}-probe-{index}" for index in range(count)]
    for _ in range(24):
        rows = sdk_rows(env_key, flag_name, identities)
        if check(rows):
            return rows
        pause(5)
    raise ValueError(f"SDK readback did not converge for {flag_name}: {ledger.canonical(rows)}")


def send_traffic(config, flag_name, experiment_id, assigner_factory, budget):
    parsed = replace(parse_config(config, tools.ROOT), flag_key=flag_name)
    assigner = assigner_factory(parsed)
    frame = simulate(**budget, assigner=assigner, seed=11, behaviour=parsed.behaviour)
    counts = frame["variant"].value_counts().reindex(parsed.arms, fill_value=0).to_dict()
    instrumentation = assigner.instrumentation(counts)
    if instrumentation["status"] != "passed" or instrumentation["experiment_id"] != experiment_id:
        raise ValueError(f"Smoke traffic failed instrumentation: {ledger.canonical(instrumentation)}")
    return instrumentation


def watch(admin, experiment_id, config, pause):
    path = f"{admin.experiments}{experiment_id}/results/"
    metric_id = admin.metric_id("gross_margin", "sum")
    # Let accepted event batches reach the warehouse before using the refresh slot.
    pause(60)
    previous = (admin.call("GET", path).get("results") or {}).get("as_of")
    admin.call("POST", path + "refresh/")
    deadline = time.monotonic() + 300
    hypothesis = ledger.canonical({"rehearsal": config})
    while (remaining := deadline - time.monotonic()) > 0:
        snapshot = admin.call("GET", path, timeout=min(30, remaining))
        result = snapshot.get("results") or {}
        if result.get("as_of") and result["as_of"] != previous:
            status = margin_status({**snapshot, "hypothesis": hypothesis}, metric_id)
            if status is not None:
                return status
        pause(min(10, max(0, deadline - time.monotonic())))
    raise TimeoutError("No refreshed margin results within five minutes.")


def run(args, timeline, *, model, pause=time.sleep, assigner_factory=FlagsmithRehearsal):
    approver = GitHubIssueApprover(args.repo, args.issue)
    destination = target()
    if destination["project"] is None or not destination["environment"]:
        raise ValueError("Set FLAGSMITH_ENVIRONMENT_ID and FLAGSMITH_PROJECT_ID to Smoke.")
    admin = Admin(destination)
    with timeline.stage("Verify Smoke"):
        verify_smoke(admin, args.env_key)
    with timeline.stage("Generate and rehearse"):
        choice = choose(model, args.goal, args.candidates, timeline)
        params = {"goal": args.goal, "config": choice.config, "start": True, "traffic_budget": BUDGET}
        if choice.report["verdict"] == "Run it live (sized)":
            params["power_plan"] = {key: choice.report["power_plan"][key]
                                    for key in ("required_shoppers", "required_days")}
        plan = tools.propose_plan("create_experiment", params, actor=ACTOR)
    with timeline.stage("Approve and start"):
        created = approve(plan, approver, timeline)
        flag = created["feature"]
        experiment = created["experiment_id"]
        timeline.note(f"Experiment {experiment} · {flag} · {created['status']}")
        if created["status"] != "running":
            raise ValueError("Flagsmith did not start the experiment.")
    with timeline.stage("Smoke traffic"):
        arms = {choice.config["control_key"], choice.config["variant_key"]}
        wait_for_sdk(args.env_key, flag, experiment, lambda rows: {
            row["variant"] for row in rows
            if row.get("enabled") and row["enrolled"] and row["experiment_id"] == experiment
        } == arms, pause, count=32)
        instrumentation = send_traffic(choice.config, flag, experiment, assigner_factory,
                                       plan.params["traffic_budget"])
        timeline.note(f"5,000 generated shoppers over 14 days · events accepted "
                      f"{ledger.canonical(instrumentation['events_sent'])}")
    with timeline.stage("Refresh results and watch margin"):
        bound, tolerance = watch(admin, experiment, choice.config, pause)
        timeline.note(f"Directional margin CI bound {bound:+.2%} · limit {-tolerance:+.2%}")
    if bound >= -tolerance:
        timeline.note("Margin guardrail clears. Experiment remains running.")
        return
    with timeline.stage("Approve and apply scoped kill switch"):
        kill_plan = tools.propose_plan("kill_switch_on", {
            "experiment_id": experiment, "flag": flag, "complete_with_control": True,
        }, actor=ACTOR)
        approve(kill_plan, approver, timeline)
    with timeline.stage("Verify control or no promo"):
        baseline = choice.config["offers"][choice.config["control_key"]]
        rows = wait_for_sdk(args.env_key, flag, experiment, lambda rows: all(
            not row.get("missing") and not row["enrolled"] and (
                not row["enabled"] or row["value"] == ledger.canonical(baseline)
            ) for row in rows
        ), pause)
        for row in rows:
            timeline.note(f"SDK readback · {ledger.canonical(row)}")
    with timeline.stage("Complete and propose cleanup"):
        path = f"{admin.experiments}{experiment}/complete/"
        completed = admin.call("POST", path, {"rollout_decision": "control"})
        if completed["status"] != "completed" or completed["rollout_decision"] != "control":
            raise ValueError("Flagsmith did not complete the experiment with control.")
        timeline.note(f"Experiment {experiment} completed with control")
        cleanup = tools.propose_plan("archive_variant", {
            "experiment_id": experiment, "loser": "variant",
        }, actor=ACTOR)
        timeline.note(f"Cleanup proposal {cleanup.id} · archive the losing variant")
        print_plan(cleanup)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="GitHub OWNER/REPO")
    parser.add_argument("--issue", required=True, type=int, help="Approval issue number")
    parser.add_argument("--env-key", help="Smoke server-side SDK key (or FLAGSMITH_ENVIRONMENT_KEY)")
    parser.add_argument("--goal", default=DEFAULT_GOAL)
    parser.add_argument("--candidates", type=int, choices=range(1, 21), default=4)
    parser.add_argument("--dry-run", action="store_true", help="Use offline stub and fake HTTP")
    args = parser.parse_args(argv)
    if args.dry_run:
        from scripts.t2_dry_run import DryRun

        fake = DryRun()
        args.env_key = args.env_key or fake.key
        scope = fake.activate(args)
        options = {"model": fake, "pause": lambda _: None, "assigner_factory": fake.assigner}
    else:
        args.env_key = args.env_key or os.getenv("FLAGSMITH_ENVIRONMENT_KEY")
        if not args.env_key:
            parser.error("Supply --env-key or FLAGSMITH_ENVIRONMENT_KEY for Smoke.")
        scope = patch.dict(os.environ, {"FLAGSMITH_ENVIRONMENT_KEY": args.env_key})
        options = {"model": provider("vertex-gemini")}
    timeline = Timeline(args.dry_run)
    print(f"Timeline {timeline.path}", flush=True)
    try:
        with scope:
            run(args, timeline, **options)
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
