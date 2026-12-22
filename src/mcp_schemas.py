"""MCP tool schemas for the only two registered commit capabilities.

The notes schema is the Phase 7 contract copied from architecture §7.2: six
required keys and ``additionalProperties: false``. The email schema is the
draft-only contract; the variable date in the subject prefix is expressed as a
pattern so the schema can validate real run dates.
"""
from __future__ import annotations

NOTES_APPEND_SCHEMA = {
    "type": "object",
    "properties": {
        "date": {"type": "string", "format": "date"},
        "top_themes": {
            "type": "array",
            "minItems": 3,
            "maxItems": 3,
            "items": {
                "type": "object",
                "properties": {
                    "theme": {"type": "string"},
                    "review_count": {"type": "integer"},
                    "share_pct": {"type": "number"},
                    "sentiment": {"enum": ["positive", "negative", "mixed"]},
                },
                "required": ["theme", "review_count", "share_pct", "sentiment"],
            },
        },
        "weekly_pulse": {"type": "string", "maxLength": 2000},
        "identified_fee_issue": {"type": "string"},
        "explanation_bullets": {"type": "array", "minItems": 1, "maxItems": 6},
        "source_links": {
            "type": "array",
            "minItems": 2,
            "maxItems": 2,
            "items": {"type": "string", "format": "uri"},
        },
    },
    "required": [
        "date",
        "top_themes",
        "weekly_pulse",
        "identified_fee_issue",
        "explanation_bullets",
        "source_links",
    ],
    "additionalProperties": False,
}

EMAIL_SUBJECT_PREFIX = "Weekly Product Pulse + Customer Clarification — "

EMAIL_CREATE_SCHEMA = {
    "type": "object",
    "properties": {
        "subject": {
            "type": "string",
            "pattern": r"^Weekly Product Pulse \+ Customer Clarification — \d{4}-\d{2}-\d{2}$",
        },
        "body": {"type": "string"},
        "auto_send": {"type": "boolean", "const": False, "default": False},
    },
    "required": ["subject", "body"],
    "additionalProperties": False,
}
