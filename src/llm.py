"""Versioned, cached LLM wrapper used by Phases 2–3.

Default ``LLM_MODE=local`` makes the prototype fully deterministic and offline:
theme labels and fee classification come from curated keyword rules. Set
``LLM_MODE=hosted`` plus ``LLM_API_URL`` / ``LLM_API_KEY`` for a provider call.
Credentials are read from the environment and are never logged or persisted.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from .paths import runtime_path
from .utils import parse_json_safe

PROMPT_DIR = Path(__file__).parent / "prompts"
# Optional override hook; by default the cache lives in the writable runtime
# directory (project-local normally, /tmp on Vercel).
CACHE_DIR: Path | None = None


def cache_dir() -> Path:
    return CACHE_DIR if CACHE_DIR is not None else runtime_path("artifacts/llm_cache")

# Deterministic local label rules, applied to cluster top terms + sample text.
_LABEL_RULES = [
    (r"brokerage|broker|charge|fee|₹|amc|hidden|gst|stt|dp", "Brokerage & charge clarity", "negative"),
    (r"support|service|customer|complain|response|chat|call|help", "Support responsiveness", "negative"),
    (r"redeem|withdraw|liquid|transfer|upi|money|bank", "Redemption & withdrawal", "mixed"),
    (r"glitch|bug|crash|slow|lag|login|error|technical|freeze", "Technical reliability", "negative"),
    (r"easy|understand|interface|design|feature|chart|graph|custom|portfolio|usability", "App UX & product features", "mixed"),
    (r"trading|invest|stock|platform|f&o|mutual", "Trading & investing experience", "positive"),
    (r"good|nice|best|great|excellent|app|application|helpful", "App experience & usability", "positive"),
]

_FEE_MISUNDERSTANDING = {
    "brokerage": (
        "Users read 'no AMC / no hidden charges' as 'no brokerage', then see a "
        "per-order brokerage on both buy and sell (especially intraday)."
    ),
    "amc": "Users are unsure whether an annual maintenance charge applies at all.",
    "hidden": "Users expect zero hidden charges and are surprised by line-item deductions.",
    "exit_load": "Users do not expect an exit load when redeeming units.",
    "withdrawal": "Users are surprised by charges they associate with withdrawing money.",
    "taxes": "Users conflate statutory levies (GST/STT/DP) with brokerage.",
}


class LLMClient:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        llm_cfg = cfg.get("llm", {})
        self.model = llm_cfg.get("model", "deterministic-local-v1")
        self.temperature = float(llm_cfg.get("temperature", 0.0))
        self.mode = os.getenv("LLM_MODE", llm_cfg.get("mode", "local"))
        self.prompt_versions = llm_cfg.get("prompt_versions", {})
        cache_dir().mkdir(parents=True, exist_ok=True)

    def complete(self, prompt_key: str, variables: dict) -> str:
        """Return a completion for a versioned prompt, cached by exact input."""
        version = self.prompt_versions.get(prompt_key, "v1")
        template = (PROMPT_DIR / f"{prompt_key}.{version}.txt").read_text(encoding="utf-8")
        prompt = template.format(**variables)
        key = hashlib.sha256(
            f"{self.model}|{version}|{self.temperature}|{prompt}".encode("utf-8")
        ).hexdigest()
        cached = cache_dir() / f"{key}.txt"
        if cached.exists():
            return cached.read_text(encoding="utf-8")

        if self.mode == "local":
            out = self._local_fallback(prompt_key, variables)
        elif self.mode == "hosted":
            out = self._call_provider(prompt)
        else:
            raise ValueError(f"Unknown LLM_MODE={self.mode!r}")

        cached.write_text(out, encoding="utf-8")
        return out

    def _local_fallback(self, key: str, variables: dict) -> str:
        if key == "clustering_label":
            terms = str(variables.get("top_terms", ""))
            # Label from cluster keywords only: sample text can mention every
            # topic and would collapse all five clusters into one label.
            blob = terms.lower()
            for pattern, name, sentiment in _LABEL_RULES:
                if re.search(pattern, blob):
                    return json.dumps(
                        {
                            "theme_name": name,
                            "description": f"Reviews frequently mention {terms.split(',')[0].strip()}.",
                            "sentiment": sentiment,
                        }
                    )
            first = terms.split(",")[0].strip() or "general"
            return json.dumps(
                {
                    "theme_name": f"{first.title()} feedback",
                    "description": "Recurring review cluster.",
                    "sentiment": "mixed",
                }
            )
        if key == "fee_classify":
            detected = str(variables.get("key", "brokerage"))
            return json.dumps(
                {
                    "key": detected,
                    "misunderstanding": _FEE_MISUNDERSTANDING.get(
                        detected, "Users are unclear about how this charge is applied."
                    ),
                }
            )
        if key == "pulse":
            return str(variables.get("skeleton", ""))
        if key == "explainer":
            facts = variables.get("facts", [])
            return "\n".join(f"- {b}" for b in facts)
        raise ValueError(f"No local fallback for prompt {key!r}")

    def _call_provider(self, prompt: str) -> str:
        """OpenAI-compatible chat endpoint. No credentials are logged or stored."""
        import requests  # imported lazily so offline local mode needs no network stack

        url = os.environ["LLM_API_URL"]
        key = os.environ["LLM_API_KEY"]
        resp = requests.post(
            url,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={
                "model": self.model,
                "temperature": self.temperature,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError) as exc:
            raise RuntimeError("Unexpected LLM response shape") from exc

    @staticmethod
    def as_dict(text: str, fallback: dict) -> dict:
        return parse_json_safe(text, fallback)
