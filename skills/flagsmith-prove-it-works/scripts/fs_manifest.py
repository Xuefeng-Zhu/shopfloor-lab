"""Prepare and execute manifest-bound Flagsmith writes."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

OPERATIONS = ("create", "start", "complete", "archive", "create-feature", "create-variant")
TTL = timedelta(minutes=30)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def target():
    origin = os.getenv("FLAGSMITH_API_URL", "https://api.flagsmith.com").rstrip("/")
    url = urlsplit(origin)
    if (url.scheme not in ("https", "http") or not url.hostname or url.username is not None
            or url.password is not None or origin != f"{url.scheme}://{url.netloc}"):
        raise ValueError("FLAGSMITH_API_URL must be an API origin.")
    project = os.getenv("FLAGSMITH_PROJECT", "")
    environment = os.getenv("FLAGSMITH_ENVIRONMENT", "")
    if not re.fullmatch(r"[1-9][0-9]*", project) or not re.fullmatch(r"[\w-]+", environment, re.ASCII):
        raise ValueError("Set FLAGSMITH_PROJECT to the numeric project ID and FLAGSMITH_ENVIRONMENT to the client key.")
    return {"api_origin": origin, "project": int(project), "environment": environment}


def validate(manifest):
    operation = manifest["operation"]
    experiment = manifest["experiment_id"]
    payload = manifest["payload"]
    if operation not in OPERATIONS:
        raise ValueError("Unknown write operation.")
    if operation in ("create", "create-feature", "create-variant"):
        if experiment is not None:
            raise ValueError("Creation does not take an experiment ID.")
    elif type(experiment) is not int or experiment <= 0:
        raise ValueError("Supply a positive experiment ID.")
    if operation == "start":
        if payload is not None:
            raise ValueError("Start is bodiless.")
    elif not isinstance(payload, dict):
        raise ValueError("Supply a JSON object as the payload.")
    if operation == "create-feature" and (
        payload.get("type") != "MULTIVARIATE" or payload.get("default_enabled") is not False
        or payload.get("multivariate_options")
    ):
        raise ValueError("Create a disabled multivariate flag and add options separately.")
    if operation == "create-variant" and (
        type(payload.get("feature")) is not int or payload["feature"] <= 0
        or not isinstance(payload.get("key"), str) or not payload["key"].strip()
        or payload.get("default_percentage_allocation") != 0
    ):
        raise ValueError("Supply a feature ID, nonempty option key, and zero default weight.")


def cli(manifest, path, method, projection, payload=None, *, capture=False):
    args = ["flagsmith", "api", path, "-X", method,
            "--api-url", manifest["api_origin"], "--project", str(manifest["project"]),
            "--environment", manifest["environment"], "--no-input", "--json", "--jq", projection]
    if payload is not None:
        args += ["--input", "-"]
    result = subprocess.run(args, input=canonical(payload) if payload is not None else b"",
                            stdout=subprocess.PIPE if capture else None, check=True)
    if capture:
        return json.loads(result.stdout)


def request(manifest):
    project = manifest["project"]
    env = f'/api/v1/environments/{manifest["environment"]}/'
    actual = cli(manifest, env, "GET", "{id,project,use_v2_feature_versioning}", capture=True)
    if actual["project"] != project:
        raise ValueError("Environment does not belong to the approved project.")

    base = env + "experiments/"
    operation = manifest["operation"]
    features = f"/api/v1/projects/{project}/features/"
    if operation == "create-feature":
        return features, "POST", "{id,name,type}"
    if operation == "create-variant":
        return f'{features}{manifest["payload"]["feature"]}/mv-options/', "POST", "{id,key}"
    if operation == "create":
        return base, "POST", "{id,status}"
    experiment = f'{base}{manifest["experiment_id"]}/'
    if operation == "archive":
        # Archive by removing exposure while preserving the option and its history.
        current = cli(manifest, experiment, "GET",
                      "{status,rollout_decision,rollout_variant,feature:.feature.id}", capture=True)
        if current["status"] != "completed" or current["rollout_decision"] not in ("control", "variant"):
            raise ValueError("Archive requires a completed rollout.")
        states = cli(manifest, env + f'featurestates/?feature={current["feature"]}', "GET",
                     "{next,states:[.results[]|select(.identity==null and .feature_segment==null)"
                     "|{id,feature,multivariate_feature_state_values}]}", capture=True)
        if states["next"] or len(states["states"]) != 1:
            raise ValueError("Expected one base environment state on a single result page.")
        state, = states["states"]
        if state["feature"] != current["feature"]:
            raise ValueError("Base state does not belong to the approved experiment feature.")
        winner = current["rollout_variant"] if current["rollout_decision"] == "variant" else None
        allocations = [
            {"multivariate_feature_option": row["multivariate_feature_option"],
             "percentage_allocation": 100 if row["multivariate_feature_option"] == winner else 0}
            for row in state["multivariate_feature_state_values"]
        ]
        if winner is not None and not any(row["percentage_allocation"] == 100 for row in allocations):
            raise ValueError("The winning variant is absent from the environment state.")
        expected = {"multivariate_feature_state_values": allocations}
        if actual.get("use_v2_feature_versioning") is True:
            versions_path = f'/api/v1/environments/{actual["id"]}/features/{state["feature"]}/versions/'
            versions = cli(manifest, versions_path + "?is_live=true", "GET",
                           "{results:[.results[]|{uuid,is_live}]}", capture=True)
            live = versions["results"]
            if not live or not live[0]["is_live"]:
                raise ValueError("Expected a live version for the approved experiment feature.")
            version_states = cli(manifest, versions_path + f'{live[0]["uuid"]}/featurestates/', "GET",
                                 "[.[]|{id,enabled,feature_state_value}]", capture=True)
            matches = [row for row in version_states if row["id"] == state["id"]]
            if len(matches) != 1:
                raise ValueError("Live version does not contain the current base environment state.")
            expected = {
                "description": f"Archive losing experiment arm #{manifest['experiment_id']}",
                "publish_immediately": True,
                "feature_states_to_update": [{
                    "enabled": matches[0]["enabled"],
                    "feature_state_value": matches[0]["feature_state_value"],
                    **expected,
                }],
            }
            route = versions_path, "POST", "{uuid,published,is_live,description}"
        else:
            route = f'/api/v1/features/featurestates/{state["id"]}/', "PATCH", "{id,enabled}"
        if canonical(manifest["payload"]) != canonical(expected):
            raise ValueError("Approved allocations do not match the current winning arm and options.")
        return route
    projection = "{id,status}" if operation == "start" else "{id,status,rollout_decision,rollout_variant}"
    return f"{experiment}{operation}/", "POST", projection


def check_age(manifest):
    age = datetime.now(timezone.utc) - datetime.fromisoformat(manifest["created_at"])
    if not timedelta(0) <= age < TTL:
        raise ValueError("Manifest expired or dated in the future.")


def main():
    parser = argparse.ArgumentParser()
    subcommands = parser.add_subparsers(dest="command", required=True)
    plan = subcommands.add_parser("plan")
    plan.add_argument("operation", choices=OPERATIONS)
    plan.add_argument("--experiment-id", type=int)
    plan.add_argument("--payload", type=Path)
    apply = subcommands.add_parser("apply")
    apply.add_argument("sha256")
    args = parser.parse_args()
    plans = Path(os.getenv("FLAGSMITH_PLANS_DIR", "plans")).resolve()
    context = target()

    if args.command == "plan":
        manifest = {
            **context, "operation": args.operation, "experiment_id": args.experiment_id,
            "payload": json.loads(args.payload.read_bytes()) if args.payload else None,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        validate(manifest)
        data = canonical(manifest)
        sha256 = hashlib.sha256(data).hexdigest()
        plans.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (plans / f"{sha256}.json").open("xb") as stream:
            stream.write(data)
        print(data.decode())
        print(f"SHA-256 {sha256}")
        return

    sha256 = args.sha256
    if not re.fullmatch(r"[a-f0-9]{64}", sha256):
        raise ValueError("Expected the approved SHA-256.")
    data = (plans / f"{sha256}.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("Approval does not match manifest bytes.")
    manifest = json.loads(data)
    if canonical(manifest) != data or set(manifest) != {
        *context, "operation", "experiment_id", "payload", "created_at",
    }:
        raise ValueError("Invalid canonical manifest.")
    validate(manifest)
    if any(manifest[key] != value for key, value in context.items()):
        raise ValueError("Flagsmith target changed since planning.")
    check_age(manifest)
    marker = plans / f"{sha256}.used"
    if marker.exists():
        raise ValueError("Approval already used.")
    path, method, projection = request(manifest)
    check_age(manifest)
    try:
        with marker.open("x") as stream:
            stream.write(datetime.now(timezone.utc).isoformat() + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise ValueError("Approval already used.") from None
    cli(manifest, path, method, projection, manifest["payload"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
