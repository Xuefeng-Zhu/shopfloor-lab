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

ACTOR = ledger.T2_ACTOR
BUDGET = {"shoppers": 5_000, "days": 14}
DEFAULT_GOAL = "Increase purchase revenue while protecting gross margin."


class Timeline:
    def __init__(self, dry_run, filename=None):
        if filename:
            self.path = ledger.RUN_DIR / filename
            return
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
        except NotYetApproved:
            outcome = "paused (not yet approved)"
            raise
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


def print_approval(plan, approver):
    print_plan(plan)
    prefix = next((plan.sha256[:size] for size in range(8, 65)
                   if ledger.unique_prefix(plan, plan.sha256[:size])), None)
    if prefix is None:
        raise ValueError("Plan hash is ambiguous. Create a new plan.")
    print(f"On {approver.issue_url} comment: approve {prefix}", flush=True)


class NotYetApproved(Exception):
    pass


def approve(plan, approver, timeline, *, verify=None):
    if verify is not None:
        approval = approver.check(plan)
        if approval is None:
            raise NotYetApproved("not yet approved")
        verify()
    else:
        print_approval(plan, approver)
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


def propose(args, timeline, model):
    with timeline.stage("Generate and rehearse"):
        choice = choose(model, args.goal, args.candidates, timeline)
        params = {"goal": args.goal, "config": choice.config, "start": True, "traffic_budget": BUDGET}
        if choice.report["verdict"] == "Run it live (sized)":
            params["power_plan"] = {key: choice.report["power_plan"][key]
                                    for key in ("required_shoppers", "required_days")}
        return tools.propose_plan("create_experiment", params, actor=ACTOR)


def apply_and_watch(args, timeline, admin, approver, plan, state, save, pause, assigner_factory, verify):
    config = plan.params["config"]
    if "created" in state:
        verify()
    else:
        with timeline.stage("Approve and start"):
            created = approve(plan, approver, timeline, verify=verify)
            flag, experiment = created["feature"], created["experiment_id"]
            timeline.note(f"Experiment {experiment} · {flag} · {created['status']}")
            if created["status"] != "running":
                raise ValueError("Flagsmith did not start the experiment.")
            state["created"] = {"feature": flag, "experiment_id": experiment}
            save()
    flag = state["created"]["feature"]
    experiment = state["created"]["experiment_id"]
    budget = plan.params["traffic_budget"]
    if not state.get("traffic_sent"):
        with timeline.stage("Smoke traffic"):
            arms = {config["control_key"], config["variant_key"]}
            wait_for_sdk(args.env_key, flag, experiment, lambda rows: {
                row["variant"] for row in rows
                if row.get("enabled") and row["enrolled"] and row["experiment_id"] == experiment
            } == arms, pause, count=32)
            instrumentation = send_traffic(config, flag, experiment, assigner_factory, budget)
            state["traffic_sent"] = True
            save()
            timeline.note(f"{budget['shoppers']:,} generated shoppers over {budget['days']} days · "
                          f"events accepted {ledger.canonical(instrumentation['events_sent'])}")
    with timeline.stage("Refresh results and watch margin"):
        bound, tolerance = watch(admin, experiment, config, pause)
        timeline.note(f"Directional margin CI bound {bound:+.2%} · limit {-tolerance:+.2%}")
    if bound >= -tolerance:
        timeline.note("Margin guardrail clears. Experiment remains running.")
        return None
    with timeline.stage("Propose scoped kill switch"):
        return tools.propose_plan("kill_switch_on", {
            "experiment_id": experiment, "flag": flag, "complete_with_control": True,
        }, actor=ACTOR)


def kill_and_complete(args, timeline, admin, approver, plan, config, state, save, pause, verify):
    experiment = plan.params["experiment_id"]
    if state.get("kill_applied"):
        verify()
    else:
        with timeline.stage("Approve and apply scoped kill switch"):
            approve(plan, approver, timeline, verify=verify)
            state["kill_applied"] = True
            save()
    if not state.get("control_complete"):
        complete_with_control(args, timeline, admin, plan, config, pause)
        state["control_complete"] = True
        save()
    with timeline.stage("Propose cleanup"):
        cleanup = tools.propose_plan("archive_variant", {
            "experiment_id": experiment, "loser": "variant",
        }, actor=ACTOR)
        timeline.note(f"Cleanup proposal {cleanup.id} · archive the losing variant")
        print_plan(cleanup)


def complete_with_control(args, timeline, admin, plan, config, pause):
    experiment, flag = plan.params["experiment_id"], plan.params["flag"]
    with timeline.stage("Verify control or no promo"):
        baseline = config["offers"][config["control_key"]]
        rows = wait_for_sdk(args.env_key, flag, experiment, lambda rows: all(
            not row.get("missing") and not row["enrolled"] and (
                not row["enabled"] or row["value"] == ledger.canonical(baseline)
            ) for row in rows
        ), pause)
        for row in rows:
            timeline.note(f"SDK readback · {ledger.canonical(row)}")
    with timeline.stage("Complete with control"):
        path = f"{admin.experiments}{experiment}/complete/"
        completed = admin.call("POST", path, {"rollout_decision": "control"})
        if completed["status"] != "completed" or completed["rollout_decision"] != "control":
            raise ValueError("Flagsmith did not complete the experiment with control.")
        timeline.note(f"Experiment {experiment} completed with control")


def run(args, timeline, state, save, *, model=None, pause=time.sleep,
        assigner_factory=FlagsmithRehearsal, restore=None):
    approver = GitHubIssueApprover(args.repo, args.issue)
    destination = target()
    if destination["project"] is None or not destination["environment"]:
        raise ValueError("Set FLAGSMITH_ENVIRONMENT_ID and FLAGSMITH_PROJECT_ID to Smoke.")
    admin = Admin(destination)
    if args.stage in ("apply", "kill"):
        plan = ledger.load_plan(args.plan)
        if plan.params["target"] != destination:
            raise ValueError("Flagsmith target changed since proposal.")
        if args.stage == "apply":
            if (plan.action != "create_experiment" or not plan.params.get("start")
                    or "traffic_budget" not in plan.params):
                raise ValueError("Apply requires a Track 2 create-and-start plan.")
            if state.get("create_plan", plan.id) != plan.id:
                raise ValueError("Create plan does not match the saved run.")
        elif plan.action != "kill_switch_on" or state.get("kill_plan") != plan.id:
            raise ValueError("Kill plan does not match the saved run.")
    if args.stage:
        state.update(issue=approver.issue_url.casefold(), dry_run=args.dry_run,
                     timeline=timeline.path.name)
        if args.stage == "apply":
            state["create_plan"] = plan.id
            save()

    def verify():
        with timeline.stage("Verify Smoke"):
            verify_smoke(admin, args.env_key)

    if args.stage in (None, "propose"):
        verify()
        plan = propose(args, timeline, model)
        if args.stage == "propose":
            state["create_plan"] = plan.id
            save()
            print_approval(plan, approver)
            return
    if args.stage == "kill":
        create = ledger.load_plan(state["create_plan"])
        if restore:
            restore(create.params["config"], state)
        if not state.get("completed"):
            kill_and_complete(args, timeline, admin, approver, plan, create.params["config"],
                              state, save, pause, verify)
            state["completed"] = True
            save()
        return
    if restore and state.get("created"):
        restore(plan.params["config"], state)
    if "kill_plan" in state:
        kill_plan = ledger.load_plan(state["kill_plan"]) if state["kill_plan"] else None
    else:
        kill_plan = apply_and_watch(args, timeline, admin, approver, plan, state, save,
                                    pause, assigner_factory, verify if args.stage else None)
        state["kill_plan"] = kill_plan.id if kill_plan else None
        save()
    if kill_plan is not None:
        if args.stage == "apply":
            if not state.get("kill_applied"):
                print_approval(kill_plan, approver)
        else:
            kill_and_complete(args, timeline, admin, approver, kill_plan, plan.params["config"],
                              state, save, pause, None)


def run_staged(args, options):
    state_path = ledger.RUN_DIR / "t2-state.json"
    with ledger.journal("t2-state.lock"):
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
        if args.stage == "propose":
            if state.get("created") and "kill_plan" not in state:
                raise ValueError("Finish the current apply stage before proposing another run.")
            if state.get("kill_plan") and not state.get("completed"):
                raise ValueError("Finish the current kill stage before proposing another run.")
            state = {}
        elif state and (state["issue"] != f"https://github.com/{args.repo}/issues/{args.issue}".casefold()
                        or state["dry_run"] != args.dry_run):
            raise ValueError("Use the same approval issue and dry-run mode as the saved run.")

        def save():
            temporary = state_path.with_suffix(".tmp")
            temporary.write_text(ledger.canonical(state) + "\n", encoding="utf-8")
            temporary.replace(state_path)

        timeline = Timeline(args.dry_run, state.get("timeline"))
        print(f"Timeline {timeline.path}", flush=True)
        with timeline.stage(args.stage):
            run(args, timeline, state, save, **options)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("propose", "apply", "kill"),
                        help="Run one resumable stage (default: run all stages and wait for approvals)")
    parser.add_argument("--plan", help="Saved plan ID or unique ID/hash prefix for apply or kill")
    parser.add_argument("--repo", required=True, help="GitHub OWNER/REPO")
    parser.add_argument("--issue", required=True, type=int, help="Approval issue number")
    parser.add_argument("--env-key", help="Smoke server-side SDK key (or FLAGSMITH_ENVIRONMENT_KEY)")
    parser.add_argument("--goal", default=DEFAULT_GOAL)
    parser.add_argument("--candidates", type=int, choices=range(1, 21), default=4)
    parser.add_argument("--dry-run", action="store_true", help="Use offline stub and fake HTTP")
    args = parser.parse_args(argv)
    if bool(args.plan) != (args.stage in ("apply", "kill")):
        parser.error("--plan is required for apply and kill, and only valid for those stages.")
    if args.dry_run:
        from scripts.t2_dry_run import DryRun

        fake = DryRun()
        args.env_key = args.env_key or fake.key
        scope = fake.activate(args)
        options = {"model": fake, "pause": lambda _: None, "assigner_factory": fake.assigner,
                   "restore": fake.restore}
    else:
        args.env_key = args.env_key or os.getenv("FLAGSMITH_ENVIRONMENT_KEY")
        if not args.env_key:
            parser.error("Supply --env-key or FLAGSMITH_ENVIRONMENT_KEY for Smoke.")
        scope = patch.dict(os.environ, {"FLAGSMITH_ENVIRONMENT_KEY": args.env_key})
        options = {"model": provider("vertex-gemini")} if args.stage in (None, "propose") else {}
    try:
        with scope:
            if args.stage:
                run_staged(args, options)
            else:
                timeline = Timeline(args.dry_run)
                print(f"Timeline {timeline.path}", flush=True)
                run(args, timeline, {}, lambda: None, **options)
    except NotYetApproved as error:
        print(error, flush=True)
        return 3
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
