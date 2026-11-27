"""Shared Flagsmith Admin API operations for the Shopfloor project."""

import argparse
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = os.environ.get("FLAGSMITH_ADMIN_API_URL", "https://api.flagsmith.com/api/v1").rstrip("/")
PROJECT = 56693
FEATURE_ID = 306454
VARIANT_ID = 37660
OUTDATED = 909
METRIC_IDS = (954, 955, 956)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def project_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", type=int, default=os.getenv("FLAGSMITH_PROJECT_ID"),
                        help="project ID (or FLAGSMITH_PROJECT_ID)", required=not os.getenv("FLAGSMITH_PROJECT_ID"))


def environment_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--env", default=os.getenv("FLAGSMITH_ENVIRONMENT_ID") or None,
                        help="environment API identifier (or FLAGSMITH_ENVIRONMENT_ID)")


def environment(parser, args):
    if not args.env:
        parser.error("Supply --env or FLAGSMITH_ENVIRONMENT_ID.")
    return f"environments/{quote(args.env, safe='')}"


def call(method, path, body=None):
    req = Request(f"{API}/{path.lstrip('/')}", method=method,
                  headers={"Content-Type": "application/json"})
    token = os.getenv("FLAGSMITH_API_TOKEN")
    if token:
        req.add_header("Authorization", f"Token {token}")
    try:
        with build_opener(NoRedirect()).open(req, data=json.dumps(body).encode() if body is not None else None,
                     timeout=30) as response:
            raw = response.read()
    except HTTPError as error:
        raise SystemExit(f"Flagsmith {method} failed (HTTP {error.code}).") from None
    except URLError:
        raise SystemExit(f"Flagsmith {method} could not reach the Admin API.") from None
    return json.loads(raw) if raw else None


def listing(path):
    endpoint = f"{API}/{path}"
    expected = urlsplit(endpoint)._replace(query="", fragment="")
    visited = set()
    while path:
        if path in visited:
            raise SystemExit("Flagsmith returned a repeated pagination link.")
        visited.add(path)
        page = call("GET", path)
        if isinstance(page, list):
            yield from page
            return
        yield from page["results"]
        link = page.get("next")
        if not link:
            return
        parsed = urlsplit(urljoin(endpoint, link))
        if parsed._replace(query="", fragment="") != expected:
            raise SystemExit("Flagsmith returned an unexpected pagination link.")
        path = path.partition("?")[0] + "?" + parsed.query


def feature_state(base, feature):
    states = [state for state in listing(f"{base}/featurestates/?feature={feature}")
              if state["feature"] == feature and state["identity"] is None
              and state["feature_segment"] is None]
    if len(states) != 1:
        raise SystemExit(f"Expected one environment flag state for feature {feature}.")
    return states[0]
