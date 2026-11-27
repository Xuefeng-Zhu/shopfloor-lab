import hashlib
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

HELPER = Path(__file__).resolve().parents[1] / "skills/flagsmith-prove-it-works/scripts/fs_experiment.sh"


@pytest.fixture
def cli(tmp_path, monkeypatch):
    fake = tmp_path / "flagsmith"
    fake.write_text("""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
method = args[args.index("-X") + 1]
if method == "GET":
    if args[1].endswith("/experiments/1233/"):
        print('{"status":"completed","rollout_decision":"variant","rollout_variant":22,"feature":99}')
    elif args[1].endswith("featurestates/?feature=99"):
        print('{"next":null,"states":[{"id":42,"feature":99,"multivariate_feature_state_values":[{"multivariate_feature_option":22}]}]}')
    elif args[1].endswith("/versions/?is_live=true"):
        print('{"results":[{"uuid":"published-version","is_live":true}]}')
    elif args[1].endswith("/versions/published-version/featurestates/"):
        print('[{"id":42,"enabled":true,"feature_state_value":{"type":"unicode","string_value":"none"}}]')
    else:
        print(json.dumps({"id": 17, "project": 56693, "use_v2_feature_versioning": os.getenv("V2") == "1"}))
else:
    with open(os.environ["WRITES"], "a") as stream:
        print(json.dumps({"args": args, "body": sys.stdin.read()}), file=stream)
    print('{"id":1233,"status":"created"}')
""")
    fake.chmod(0o755)
    writes = tmp_path / "writes.jsonl"
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    monkeypatch.setenv("FLAGSMITH_API_URL", "https://flags.example")
    monkeypatch.setenv("FLAGSMITH_PROJECT", "56693")
    monkeypatch.setenv("FLAGSMITH_ENVIRONMENT", "smoke")
    monkeypatch.setenv("FLAGSMITH_PLANS_DIR", str(tmp_path / "plans"))
    monkeypatch.setenv("WRITES", str(writes))

    def run(*args):
        return subprocess.run([HELPER, *args], capture_output=True, text=True, cwd=tmp_path)

    return run, writes


def prepare(cli, tmp_path):
    payload = tmp_path / "body.json"
    payload.write_text('{ "rollout_variant": 22, "rollout_decision": "variant" }')
    run, _ = cli
    result = run("plan", "complete", "--experiment-id", "1233", "--payload", payload)
    assert result.returncode == 0, result.stderr
    sha = result.stdout.splitlines()[-1].split()[-1]
    path = tmp_path / "plans" / f"{sha}.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == sha
    assert result.stdout.splitlines()[0].encode() == path.read_bytes()
    return sha, path, payload


@pytest.mark.parametrize("key,new", [("payload", {"rollout_decision": "control"}),
                                     ("environment", "other"), ("experiment_id", 911)])
def test_modified_manifest_refused(cli, tmp_path, key, new):
    sha, path, _ = prepare(cli, tmp_path)
    manifest = json.loads(path.read_bytes())
    manifest[key] = new
    path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")))
    run, writes = cli
    result = run("apply", sha)
    assert result.returncode != 0 and "manifest bytes" in result.stderr
    assert not writes.exists()


@pytest.mark.parametrize("variable,value", [("FLAGSMITH_ENVIRONMENT", "other"),
                                           ("FLAGSMITH_PROJECT", "1"),
                                           ("FLAGSMITH_API_URL", "https://other.example")])
def test_current_target_drift_refused(cli, tmp_path, monkeypatch, variable, value):
    sha, _, _ = prepare(cli, tmp_path)
    monkeypatch.setenv(variable, value)
    run, writes = cli
    result = run("apply", sha)
    assert result.returncode != 0 and "target changed" in result.stderr
    assert not writes.exists()


def test_expired_manifest_refused(cli, tmp_path):
    _, path, _ = prepare(cli, tmp_path)
    manifest = json.loads(path.read_bytes())
    manifest["created_at"] = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
    data = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    sha = hashlib.sha256(data).hexdigest()
    path.with_name(f"{sha}.json").write_bytes(data)
    run, writes = cli
    result = run("apply", sha)
    assert result.returncode != 0 and "expired" in result.stderr
    assert not writes.exists()


def test_exact_wire_payload_and_no_replay(cli, tmp_path):
    sha, _, payload = prepare(cli, tmp_path)
    run, writes = cli
    payload.write_text('{"rollout_decision":"control"}')
    result = run("apply", sha)
    assert result.returncode == 0, result.stderr
    second = run("apply", sha)
    assert second.returncode != 0 and "already used" in second.stderr
    call, = [json.loads(line) for line in writes.read_text().splitlines()]
    assert call["args"][:4] == ["api", "/api/v1/environments/smoke/experiments/1233/complete/", "-X", "POST"]
    assert call["args"][4:10] == ["--api-url", "https://flags.example", "--project", "56693", "--environment", "smoke"]
    assert call["body"] == '{"rollout_decision":"variant","rollout_variant":22}'


@pytest.mark.parametrize("operation,experiment,payload,method,path", [
    ("create", None, {"feature": 99}, "POST", "/api/v1/environments/smoke/experiments/"),
    ("start", "1233", None, "POST", "/api/v1/environments/smoke/experiments/1233/start/"),
    ("archive", "1233", {"multivariate_feature_state_values": [
        {"multivariate_feature_option": 22, "percentage_allocation": 100},
    ]}, "PATCH", "/api/v1/features/featurestates/42/"),
    ("create-variant", None, {"feature": 99, "key": "treatment", "type": "unicode",
                              "string_value": "offer", "default_percentage_allocation": 0},
     "POST", "/api/v1/projects/56693/features/99/mv-options/"),
])
def test_operation_uses_approved_route_and_body(cli, tmp_path, operation, experiment, payload,
                                                 method, path):
    run, writes = cli
    args = ["plan", operation]
    if experiment is not None:
        args.extend(["--experiment-id", experiment])
    if payload is not None:
        source = tmp_path / "body.json"
        source.write_text(json.dumps(payload))
        args.extend(["--payload", source])
    plan = run(*args)
    assert plan.returncode == 0, plan.stderr
    result = run("apply", plan.stdout.splitlines()[-1].split()[-1])
    assert result.returncode == 0, result.stderr
    call = json.loads(writes.read_text())
    assert call["args"][:4] == ["api", path, "-X", method]
    assert call["body"] == (json.dumps(payload, sort_keys=True, separators=(",", ":"))
                            if payload is not None else "")


@pytest.mark.parametrize("weight", [0, 100])
def test_archive_v2_checks_allocations_and_sends_approved_version(cli, tmp_path, monkeypatch, weight):
    monkeypatch.setenv("V2", "1")
    payload = {
        "description": "Archive losing experiment arm #1233",
        "publish_immediately": True,
        "feature_states_to_update": [{
            "enabled": True,
            "feature_state_value": {"type": "unicode", "string_value": "none"},
            "multivariate_feature_state_values": [
                {"multivariate_feature_option": 22, "percentage_allocation": weight}
            ],
        }],
    }
    source = tmp_path / "archive.json"
    source.write_text(json.dumps(payload))
    run, writes = cli
    result = run("plan", "archive", "--experiment-id", "1233", "--payload", source)
    assert result.returncode == 0, result.stderr
    result = run("apply", result.stdout.splitlines()[-1].split()[-1])
    if weight == 0:
        assert result.returncode != 0 and "Approved allocations" in result.stderr
        assert not writes.exists()
    else:
        assert result.returncode == 0, result.stderr
        call = json.loads(writes.read_text())
        assert call["args"][:4] == ["api", "/api/v1/environments/17/features/99/versions/", "-X", "POST"]
        assert call["body"] == json.dumps(payload, sort_keys=True, separators=(",", ":"))
