"""Demonstration implementation for requirement DEMO-1 (see requirements.json)."""
import re


def slugify(text):
    """Lowercase slug: keep a-z and 0-9, turn every run of anything else into one hyphen."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
