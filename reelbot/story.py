"""Turn research into a 5-part reel story using a FREE LLM.

Order tried: GitHub Models (free inside Actions via GITHUB_TOKEN) -> Gemini free tier -> Groq free tier
-> an offline fallback built from the Wikipedia text, so the pipeline never hard-fails.
"""
import json
import os
import re

import requests

PROMPT = """You write viral, factual Instagram Reel scripts.
Using ONLY the facts in the SOURCE below, write a gripping 5-part story about "{title}".

Rules:
- Exactly 5 parts. Part 1 is a scroll-stopping hook (a question or surprising fact). Parts 2-4 build tension
  and reveal facts in story order. Part 5 is the payoff / twist and ends with "Follow for more stories like this."
- Each "narration" is spoken aloud: 22-32 words, simple words, short sentences, no emojis, no hashtags.
- Each "heading" is 2-4 punchy words.
- "caption": 1-2 sentences for the post, may use 1-2 emojis.
- "hashtags": 6-8 relevant hashtags, each starting with #.
- Do not invent facts that are not in the SOURCE.

Return ONLY JSON in this shape:
{{"title": "...", "parts": [{{"heading": "...", "narration": "..."}}, ...5 items], "caption": "...", "hashtags": ["#..."]}}

SOURCE ({url}):
{text}
"""


def _extract_json(raw: str) -> dict:
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M)
    data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    parts = data.get("parts", [])
    if len(parts) != 5 or not all(p.get("narration") for p in parts):
        raise ValueError(f"expected 5 parts, got {len(parts)}")
    data.setdefault("hashtags", [])
    data.setdefault("caption", data.get("title", ""))
    return data


def _openai_style(url: str, key: str, model: str, prompt: str, extra_headers=None) -> str:
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json", **(extra_headers or {})}
    body = {"model": model, "temperature": 0.8,
            "messages": [{"role": "user", "content": prompt}]}
    r = requests.post(url, headers=headers, json=body, timeout=120)
    if r.status_code >= 400:
        raise ValueError(f"HTTP {r.status_code}: {r.text[:300]}")
    try:
        return r.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError) as e:
        raise ValueError(f"unexpected response: {r.text[:300]}") from e


def _github_models(prompt: str) -> str:
    key = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_MODELS_TOKEN")
    if not key:
        raise RuntimeError("no GITHUB_TOKEN")
    return _openai_style("https://models.github.ai/inference/chat/completions", key,
                         os.environ.get("GH_MODEL", "openai/gpt-4.1-mini"), prompt,
                         {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"})


def _gemini(prompt: str) -> str:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no GEMINI_API_KEY")
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": key},
        json={"contents": [{"parts": [{"text": prompt}]}],
              "generationConfig": {"responseMimeType": "application/json", "temperature": 0.8}},
        timeout=120)
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def _groq(prompt: str) -> str:
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("no GROQ_API_KEY")
    return _openai_style("https://api.groq.com/openai/v1/chat/completions", key,
                         os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"), prompt)


def _fallback(research: dict) -> dict:
    """No LLM available: build 5 parts from the article's own sentences."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", research["text"].replace("\n", " "))
             if 40 < len(s.strip()) < 260 and "=" not in s]
    if len(sents) < 5:
        raise RuntimeError("Not enough source text for fallback story")
    step = max(1, len(sents) // 5)
    picks = [sents[min(i * step, len(sents) - 1)] for i in range(5)]
    heads = ["The Beginning", "What Happened", "The Turning Point", "The Details", "Why It Matters"]
    parts = [{"heading": h, "narration": " ".join(p.split()[:34])} for h, p in zip(heads, picks)]
    parts[0]["narration"] = f"Here is the story of {research['title']}. " + parts[0]["narration"]
    parts[4]["narration"] += " Follow for more stories like this."
    tag = "#" + re.sub(r"\W", "", research["title"].title())
    return {"title": research["title"], "parts": parts,
            "caption": f"The story of {research['title']} in 5 parts.",
            "hashtags": [tag, "#history", "#storytime", "#facts", "#didyouknow", "#reels"]}


def write_story(research: dict) -> dict:
    prompt = PROMPT.format(title=research["title"], url=research["url"], text=research["text"])
    for name, fn in (("GitHub Models", _github_models), ("Gemini", _gemini), ("Groq", _groq)):
        for attempt in range(2):
            try:
                story = _extract_json(fn(prompt))
                story["_llm"] = name
                print(f"[story] written by {name}")
                return story
            except RuntimeError as e:  # provider not configured
                print(f"[story] skip {name}: {e}")
                break
            except Exception as e:  # noqa: BLE001 - bad output / http error: retry then move on
                print(f"[story] {name} attempt {attempt + 1} failed: {e}")
    print("[story] using offline fallback")
    story = _fallback(research)
    story["_llm"] = "fallback"
    return story
