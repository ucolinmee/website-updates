"""
Stage 1 — WhatsApp message → structured job list.

Usage (called from main.py or directly):
    jobs = parse_whatsapp_message(raw_text)

The LLM extracts a list of Jobs from unstructured WhatsApp text.
A Job is one portfolio update item: a new project, team member announcement,
or blog/media feature.
"""

import json
from typing import TypedDict

import anthropic

from pipeline.config import ANTHROPIC_API_KEY, ANTHROPIC_MODEL


class Job(TypedDict):
    type: str          # "new_project" | "team_member" | "blog_post"
    house_type: str    # e.g. "5 Room Resale", "4 Room BTO" — empty for non-project types
    address: str       # e.g. "412 Serangoon Central" — empty for non-project types
    drive_link: str    # Google Drive folder URL, or "" if none given
    notes: str         # any extra context from the message


SYSTEM_PROMPT = """\
You are a data extraction assistant for an interior design firm's portfolio update workflow.

The user will paste a raw WhatsApp message from a client. The message describes updates to
add to the firm's Wix portfolio. Extract every distinct update as a structured JSON object.

Return ONLY a JSON array (no markdown, no explanation). Each element must have these keys:
  - "type": one of "new_project", "team_member", "blog_post"
  - "house_type": for new_project items, the flat/house type string exactly as stated
    (e.g. "5 Room Resale", "4 Room BTO", "Resale EM", "3 Room BTO"). Empty string otherwise.
  - "address": for new_project items, the address exactly as stated. Empty string otherwise.
  - "drive_link": the Google Drive folder URL if one is given, otherwise empty string.
  - "notes": any additional context that doesn't fit the above fields.

Rules:
  - One JSON object per distinct update (one project = one object).
  - If the message gives multiple projects, return multiple objects.
  - If there is no Drive link, set "drive_link" to "".
  - Preserve the exact house type wording from the message — do not normalise or guess.
  - Do not invent information not present in the message.
"""

FEW_SHOT_EXAMPLES = [
    {
        "role": "user",
        "content": """\
Hi! Here are the updates for Q2:
1. New project - 5 Room Resale at 412 Serangoon Central
   Drive: https://drive.google.com/drive/folders/abc123
2. New team member joining — Sarah, interior designer
3. We were featured on CNA Lifestyle this week""",
    },
    {
        "role": "assistant",
        "content": json.dumps([
            {
                "type": "new_project",
                "house_type": "5 Room Resale",
                "address": "412 Serangoon Central",
                "drive_link": "https://drive.google.com/drive/folders/abc123",
                "notes": "",
            },
            {
                "type": "team_member",
                "house_type": "",
                "address": "",
                "drive_link": "",
                "notes": "New team member: Sarah, interior designer",
            },
            {
                "type": "blog_post",
                "house_type": "",
                "address": "",
                "drive_link": "",
                "notes": "Featured on CNA Lifestyle",
            },
        ], indent=2),
    },
]


def parse_whatsapp_message(raw_text: str) -> list[Job]:
    """Send raw WhatsApp text to Claude, get back a structured list of Jobs."""
    client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    messages = FEW_SHOT_EXAMPLES + [{"role": "user", "content": raw_text}]

    response = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=messages,
    )

    raw_json = response.content[0].text.strip()

    # Strip markdown code fences if the model wraps the output despite instructions.
    if raw_json.startswith("```"):
        raw_json = raw_json.split("```")[1]
        if raw_json.startswith("json"):
            raw_json = raw_json[4:]
        raw_json = raw_json.strip()

    jobs: list[Job] = json.loads(raw_json)
    return jobs
