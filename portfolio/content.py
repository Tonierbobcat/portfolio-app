import json
import re
from urllib.parse import urlsplit

from .config import ROOT

DEFAULT_CONTENT = json.loads((ROOT / "seed.json").read_text())["content"]
OLD_HEADLINE = "Photographs and Films from Places in Between"
OLD_INTRO = "A personal body of work in photography and short film — quiet observations from Japan, Austria, and elsewhere."

def instagram_profile(value):
    value = checked_text(value, 500)
    if not value:
        return ""
    if value.startswith("@"):
        username = value[1:]
    elif re.fullmatch(r"[A-Za-z0-9._]{1,30}", value):
        username = value
    else:
        candidate = value if "://" in value else "https://" + value
        parsed = urlsplit(candidate)
        if parsed.scheme != "https" or parsed.netloc.lower() not in {"instagram.com", "www.instagram.com"}:
            raise ValueError("Enter an Instagram profile URL or username.")
        username = parsed.path.strip("/")
    if not re.fullmatch(r"[A-Za-z0-9._]{1,30}", username):
        raise ValueError("Enter an Instagram profile URL or username.")
    return "https://www.instagram.com/" + username + "/"

def normalize_content(content):
    result = {**DEFAULT_CONTENT, **content}
    result.pop("max_upload_mb", None)
    if "films_enabled" not in content:
        if content.get("headline") == OLD_HEADLINE:
            result["headline"] = DEFAULT_CONTENT["headline"]
        if content.get("intro") == OLD_INTRO:
            result["intro"] = DEFAULT_CONTENT["intro"]
    return result

def checked_text(value, maximum):
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError("Invalid text field.")
    return value.strip()
