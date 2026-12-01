"""Free research: pick a topic and pull facts from Wikipedia (no API key)."""
import datetime as dt
import re

import requests

UA = {"User-Agent": "reel-autopilot/1.0 (GitHub Actions bot; open-source)"}
WIKI = "https://en.wikipedia.org/w/api.php"


def _clean(t: str) -> str:
    return t.strip().lower()


def pick_topic(topics_file: str, used: list[str]) -> str:
    """Next unused topic from topics.txt; if the list is exhausted, today's Wikipedia featured article."""
    used_set = {_clean(u) for u in used}
    try:
        with open(topics_file, encoding="utf-8") as f:
            for line in f:
                t = line.strip()
                if t and not t.startswith("#") and _clean(t) not in used_set:
                    return t
    except FileNotFoundError:
        pass
    return featured_topic(used_set)


def featured_topic(used_set: set[str]) -> str:
    d = dt.datetime.now(dt.timezone.utc)
    url = f"https://api.wikimedia.org/feed/v1/wikipedia/en/featured/{d:%Y/%m/%d}"
    data = requests.get(url, headers=UA, timeout=30).json()
    cands = []
    if "tfa" in data:
        cands.append(data["tfa"]["titles"]["normalized"])
    for item in data.get("onthisday", [])[:10]:
        for p in item.get("pages", [])[:1]:
            cands.append(p["titles"]["normalized"])
    for c in cands:
        if _clean(c) not in used_set:
            return c
    raise RuntimeError("No fresh topic found; add more lines to topics.txt")


def research(topic: str, max_chars: int = 7000) -> dict:
    """Resolve the topic to the best Wikipedia page and return its plain-text content."""
    s = requests.get(WIKI, headers=UA, timeout=30, params={
        "action": "query", "list": "search", "srsearch": topic, "srlimit": 1, "format": "json"}).json()
    hits = s.get("query", {}).get("search", [])
    if not hits:
        raise RuntimeError(f"Wikipedia has nothing for: {topic}")
    title = hits[0]["title"]
    q = requests.get(WIKI, headers=UA, timeout=30, params={
        "action": "query", "prop": "extracts|info", "explaintext": 1, "inprop": "url",
        "titles": title, "format": "json", "redirects": 1}).json()
    page = next(iter(q["query"]["pages"].values()))
    text = page.get("extract", "")
    # drop reference-ish tail sections
    text = re.split(r"\n==+ ?(See also|References|Notes|External links|Further reading) ?==+", text)[0]
    text = re.sub(r"\n{2,}", "\n", text)
    return {"topic": topic, "title": page["title"], "url": page.get("fullurl", ""), "text": text[:max_chars]}
