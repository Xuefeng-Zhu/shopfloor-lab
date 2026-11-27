from collections import defaultdict
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

from retail import bootstrap


class FakeSession:
    """In-memory responses for the Flagsmith Admin API calls made by bootstrap."""

    def __init__(self):
        self.headers = {}
        self.rows = defaultdict(list)
        self.writes = []
        self.next_id = 1

    def request(self, method, url, **kwargs):
        parsed = urlsplit(url)
        assert parsed.netloc == "flagsmith.example"
        path = parsed.path.removeprefix("/api/v1/")
        payload = kwargs.get("json")
        if path == "auth/login/":
            assert (method, payload) == ("POST", {"email": "admin@example.org", "password": "test"})
            return self.response({"key": "mock-token"})
        assert self.headers["Authorization"] == "Token mock-token"
        if method == "GET":
            params = kwargs["params"]
            if path == "features/feature-segments/":
                key = (params["environment"], params["feature"])
                return self.response(self.rows[key])
            rows = self.rows[path]
            for field in ("organisation", "project"):
                if field in params:
                    rows = [row for row in rows if row[field] == params[field]]
            offset = int(params.get("offset", 0))
            next_page = None
            if len(rows) > offset + 2:
                next_page = f"http://internal/{path}?offset={offset + 2}"
            return self.response({"results": rows[offset:offset + 2], "next": next_page})

        assert method == "POST"
        assert not kwargs["allow_redirects"]
        self.writes.append((path, payload))
        row = {"id": self.next_id, **payload}
        self.next_id += 1
        if path == "environments/":
            row["api_key"] = "env" + str(row["id"])
        if path.endswith("/create-segment-override/"):
            _, key, _, feature, _ = path.strip("/").split("/")
            environment = next(row["id"] for row in self.rows["environments/"] if row["api_key"] == key)
            self.rows[(environment, int(feature))].append({"segment": payload["feature_segment"]["segment"]})
        else:
            self.rows[path].append(row)
        return self.response(row, 201)

    @staticmethod
    def response(payload, status=200):
        return SimpleNamespace(status_code=status, json=lambda: payload)


def test_retail_dry_run_is_offline(capsys, monkeypatch):
    import requests

    def unexpected_session():
        raise AssertionError("dry-run opened a network session")

    monkeypatch.setattr(requests, "Session", unexpected_session)
    assert bootstrap.main(["--dry-run"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["organisation"] == plan["project"] == "Retail Store"
    assert plan["environments"] == ["store-staging", "store-prod"]
    assert plan["identities_per_environment"] == 2000
    assert len(plan["console_probes"]) == 18
    assert len(plan["segments"]) == 13
    assert ["promo_sensitive", "deal_share", "GREATER_THAN_INCLUSIVE", "0.5"] in plan["segments"]
    flags = {flag["name"]: flag for flag in plan["flags"]}
    assert flags["weekly_promo"]["type"] == "MULTIVARIATE"
    assert flags["promo_kill_switch"]["default_enabled"] is False
    assert json.loads(flags["promo_calendar"]["initial_value"])["promos"][0]["start"]
    _, shopper = plan["sample_identity"]
    assert shopper["promo_sensitive"] == (shopper["deal_share"] >= 0.5)
    assert shopper["basket_band"] == bootstrap.TRAITS["basket_band"][min(shopper["household_size"], 3) - 1]


def test_retail_bootstrap_rerun_resumes_missing_traits_and_preserves_existing_values():
    session = FakeSession()
    api = bootstrap.AdminAPI("https://flagsmith.example/api/v1/", session)
    api.login("admin@example.org", "test")
    calibration = json.loads(bootstrap.CALIBRATION.read_text())
    plan = bootstrap.build_plan(calibration, count=3)
    bootstrap.apply_plan(api, plan)

    assert len(session.rows["organisations/"]) == len(session.rows["projects/"]) == 1
    assert len(session.rows["environments/"]) == 2
    assert sum(path.endswith("/create-segment-override/") for path, _ in session.writes) == 6
    prod = session.rows["environments/"][1]["api_key"]
    path = f"environments/{prod}/identities/"
    assert len(session.rows[path]) == 21
    shopper = session.rows[path][0]
    traits_path = f"{path}{shopper['id']}/traits/"
    rows = session.rows[traits_path]
    rows[0]["string_value"] = "edited"
    removed = rows.pop()
    session.writes.clear()

    bootstrap.apply_plan(api, plan)
    assert [path for path, _ in session.writes] == [traits_path]
    assert rows[-1]["trait_key"] == removed["trait_key"]
    assert rows[0]["string_value"] == "edited"
    session.writes.clear()
    bootstrap.apply_plan(api, plan)
    assert not session.writes
