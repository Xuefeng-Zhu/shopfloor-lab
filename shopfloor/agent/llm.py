"""JSON-only candidate generation. Providers have no access to tools."""

import json
import os
from dataclasses import dataclass
from typing import Protocol

import requests

from ..config import CATEGORIES, PROMO_CONFIG, CONTROL

BEHAVIOUR_MODEL = "data/behaviour/cloudflare__clef-flash.json"
TEMPLATE = {
    "flag_key": "weekly_promo",
    "control_key": "control",
    "variant_key": "treatment",
    "offers": {
        "control": PROMO_CONFIG[CONTROL],
        "treatment": {"label": "Spend $45, save $5", "threshold": 45, "discount": 5},
    },
    "primary": {"event": "purchase", "direction": "increase"},
    "guardrails": [{"event": "gross_margin", "direction": "increase", "tolerance": 0.01}],
    "secondary": [{"event": "store_visit", "direction": "increase"}],
    "mde": 0.03,
    "alpha": 0.05,
    "power": 0.80,
    "behaviour_model": BEHAVIOUR_MODEL,
}


class Provider(Protocol):
    def generate(self, goal: str, count: int, mde: float = 0.03) -> str: ...


def prompt(goal: str, count: int, mde: float) -> str:
    categories = ", ".join(row[0] for row in CATEGORIES)
    return (
        f"Propose {count} distinct grocery promotions for this goal: {goal}\n"
        "Return only a JSON array of complete rehearsal configs. Copy the template for every "
        "candidate and change only offers.treatment. Use varied, realistic alternatives. "
        "Treatment may be {label, threshold, discount}, {label, percent_off} with optional "
        "eligible, or {label, multibuy_discount, eligible}. Percentages are fractions. "
        f"Allowed eligible categories: {categories}. Template: {json.dumps(dict(TEMPLATE, mde=mde))}"
    )


@dataclass(frozen=True)
class VertexGemini:
    model: str

    def generate(self, goal: str, count: int, mde: float = 0.03) -> str:
        from google import genai
        from google.genai.types import GenerateContentConfig, HttpOptions

        project = os.getenv("GOOGLE_CLOUD_PROJECT")
        if not project:
            raise ValueError("Set GOOGLE_CLOUD_PROJECT for Vertex Gemini.")
        with genai.Client(
            vertexai=True,
            project=project,
            location="global",
            http_options=HttpOptions(timeout=120_000),
        ) as client:
            response = client.models.generate_content(
                model=self.model, contents=prompt(goal, count, mde),
                config=GenerateContentConfig(response_mime_type="application/json"),
            )
        return response.text or ""


@dataclass(frozen=True)
class OpenAICompatible:
    model: str

    def generate(self, goal: str, count: int, mde: float = 0.03) -> str:
        base = os.environ["OPENAI_BASE_URL"].rstrip("/")
        response = requests.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
            json={"model": self.model, "messages": [{"role": "user", "content": prompt(goal, count, mde)}]},
            timeout=120, allow_redirects=False,
        )
        if not 200 <= response.status_code < 300:
            raise ValueError(f"Model request returned HTTP {response.status_code}.")
        return response.json()["choices"][0]["message"]["content"]


class Stub:
    def generate(self, goal: str, count: int, mde: float = 0.03) -> str:
        return json.dumps([
            {**TEMPLATE, "mde": mde, "offers": {**TEMPLATE["offers"], "treatment": {
                "label": f"Spend ${40 + i}, save $5", "threshold": 40 + i, "discount": 5,
            }}}
            for i in range(count)
        ])


def provider(selection: str | None = None) -> Provider:
    name, _, model = (selection or os.getenv("SHOPFLOOR_LLM", "vertex-gemini")).partition(":")
    if name == "vertex-gemini":
        return VertexGemini(model or os.getenv("VERTEX_GEMINI_MODEL", "gemini-4-carbon"))
    if name == "openai-compatible":
        return OpenAICompatible(model or os.getenv("OPENAI_MODEL", "gpt-4.1-mini"))
    if name == "stub" and not model:
        return Stub()
    raise ValueError(f"Unknown model selection {name!r}.")
