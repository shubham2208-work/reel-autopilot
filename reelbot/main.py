"""Pipeline: research -> 5-part story -> voice + music -> code-drawn video -> post to Instagram Reels.

Env vars (all optional except the Instagram ones when actually posting):
  TOPIC              force a topic (else next line of topics.txt, else Wikipedia's featured article)
  DRY_RUN=true       build everything but do not post
  IG_USER_ID, IG_ACCESS_TOKEN   Instagram professional account + long-lived token
  GITHUB_TOKEN / GEMINI_API_KEY / GROQ_API_KEY   free LLM providers (any one is enough)
"""
import datetime as dt
import json
import os
import sys

from . import audio, instagram, render
from .research import pick_topic, research
from .story import write_story

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out")
HISTORY = os.path.join(ROOT, "history.json")


def _truthy(v):
    return str(v).strip().lower() in ("1", "true", "yes", "on")


def main():
    os.makedirs(OUT, exist_ok=True)
    history = json.load(open(HISTORY)) if os.path.exists(HISTORY) else []
    used = [h["topic"] for h in history] + [h["title"] for h in history]

    topic = (os.environ.get("TOPIC") or "").strip() or pick_topic(os.path.join(ROOT, "topics.txt"), used)
    print(f"[topic] {topic}")
    facts = research(topic)
    print(f"[research] {facts['title']} ({len(facts['text'])} chars) {facts['url']}")

    story = write_story(facts)
    json.dump(story, open(os.path.join(OUT, "story.json"), "w"), indent=2)
    for i, p in enumerate(story["parts"], 1):
        print(f"  {i}. {p['heading']}: {p['narration']}")

    parts = [audio.speak(p["narration"], os.path.join(OUT, f"part{i}.mp3"))
             for i, p in enumerate(story["parts"], 1)]
    durs = render.scene_lengths(parts)
    music_path = os.path.join(OUT, "music.mp3")
    music = audio.fetch_music(music_path, sum(durs))
    audio.build_soundtrack(parts, durs, music_path, os.path.join(OUT, "soundtrack.wav"))

    silent = os.path.join(OUT, "video_silent.mp4")
    total = render.render_video(story, parts, silent)
    reel = os.path.join(OUT, "reel.mp4")
    render.mux(silent, os.path.join(OUT, "soundtrack.wav"), reel)
    print(f"[done] {reel} ({total:.1f}s)")

    caption = f"{story['caption']}\n\n" + " ".join(story["hashtags"][:10])
    caption += f"\n\nSource: Wikipedia – {facts['title']}"
    if music and music.get("license") != "cc0":
        caption += f"\nMusic: {music['title']} ({music['license']})"
    open(os.path.join(OUT, "caption.txt"), "w").write(caption)

    entry = {"date": dt.date.today().isoformat(), "topic": topic, "title": facts["title"],
             "llm": story.get("_llm"), "seconds": round(total, 1)}
    uid, tok = os.environ.get("IG_USER_ID"), os.environ.get("IG_ACCESS_TOKEN")
    if _truthy(os.environ.get("DRY_RUN", "false")):
        print("[post] DRY_RUN – not posting")
        entry["posted"] = False
    elif not (uid and tok):
        print("[post] IG_USER_ID / IG_ACCESS_TOKEN not set – not posting")
        entry["posted"] = False
    else:
        entry.update(instagram.post_reel(reel, caption, uid, tok), posted=True)

    if entry["posted"] or _truthy(os.environ.get("RECORD_DRY_RUNS", "false")):
        history.append(entry)
        json.dump(history, open(HISTORY, "w"), indent=2)
    print(json.dumps(entry, indent=2))


if __name__ == "__main__":
    sys.exit(main())
