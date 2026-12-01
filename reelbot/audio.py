"""Free voice (Microsoft Edge TTS, no key) + free music (Openverse CC0, no key) + ffmpeg mixing."""
import asyncio
import json
import os
import random
import subprocess
import time

import edge_tts
import requests

VOICE = os.environ.get("TTS_VOICE", "en-US-AndrewMultilingualNeural")
RATE = os.environ.get("TTS_RATE", "+8%")
UA = {"User-Agent": "reel-autopilot/1.0 (GitHub Actions bot; open-source)"}


def duration(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "json", path], capture_output=True, text=True, check=True).stdout
    return float(json.loads(out)["format"]["duration"])


async def _speak(text: str, mp3: str, voice: str) -> list[dict]:
    words = []
    comm = edge_tts.Communicate(text, voice, rate=RATE, boundary="WordBoundary")
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({"word": chunk["text"],
                              "start": chunk["offset"] / 1e7,
                              "end": (chunk["offset"] + chunk["duration"]) / 1e7})
    return words


def speak(text: str, mp3: str) -> dict:
    """Synthesize one part. Returns {"audio", "duration", "words": [{word,start,end}]}."""
    voices = [VOICE, "en-US-ChristopherNeural", "en-US-GuyNeural"]
    for attempt in range(6):  # the free Edge endpoint sometimes drops a connection; retry
        try:
            words = asyncio.run(_speak(text, mp3, voices[attempt // 2 % len(voices)]))
            break
        except Exception as e:  # noqa: BLE001
            print(f"[voice] attempt {attempt + 1} failed: {e.__class__.__name__}")
            time.sleep(3 * (attempt + 1))
    else:
        raise RuntimeError("Edge TTS failed 6 times")
    dur = duration(mp3)
    if not words:  # no boundaries returned: spread words evenly
        toks = text.split()
        step = dur / max(1, len(toks))
        words = [{"word": w, "start": i * step, "end": (i + 1) * step} for i, w in enumerate(toks)]
    return {"audio": mp3, "duration": dur, "words": words}


def fetch_music(out_path: str, min_seconds: float) -> dict | None:
    """Download a CC0 instrumental from Openverse. CC0 = no attribution required."""
    query = os.environ.get("MUSIC_QUERY", "ambient music")
    try:
        r = requests.get("https://api.openverse.org/v1/audio/", headers=UA, timeout=30, params={
            "q": query, "license": "cc0", "page_size": 20, "mature": "false"})
        r.raise_for_status()
        results = [a for a in r.json().get("results", [])
                   if (a.get("duration") or 0) >= min_seconds * 1000
                   and (a.get("filetype") or "").lower() in ("mp3", "ogg", "wav", "flac")]
        random.shuffle(results)
        for a in results[:5]:
            try:
                data = requests.get(a["url"], headers=UA, timeout=60).content
                if len(data) < 50_000:
                    continue
                with open(out_path, "wb") as f:
                    f.write(data)
                duration(out_path)  # validates the file decodes
                print(f"[music] {a['title']} ({a['license']}) {a.get('foreign_landing_url')}")
                return {"title": a["title"], "url": a.get("foreign_landing_url"), "license": a["license"]}
            except Exception as e:  # noqa: BLE001
                print(f"[music] skip one track: {e}")
    except Exception as e:  # noqa: BLE001
        print(f"[music] Openverse unavailable: {e}")
    # fallback: a soft synthesized pad, pure code
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                    "aevalsrc='0.12*sin(2*PI*110*t)*(0.6+0.4*sin(2*PI*0.1*t))+0.08*sin(2*PI*164.8*t)"
                    "+0.06*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*0.07*t))':s=44100:c=stereo",
                    "-t", str(min_seconds + 2), "-af", "lowpass=f=900,aecho=0.8:0.7:400:0.4", out_path],
                   check=True)
    print("[music] using synthesized pad")
    return None


def build_soundtrack(parts: list[dict], scene_durs: list[float], music: str | None, out_wav: str):
    """Place each part's narration at its scene start, duck music under it, normalize loudness."""
    inputs, filters, labels, t = [], [], [], 0.0
    for i, (p, d) in enumerate(zip(parts, scene_durs)):
        inputs += ["-i", p["audio"]]
        ms = int((t + 0.25) * 1000)
        filters.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms}[v{i}]")
        labels.append(f"[v{i}]")
        t += d
    total = t
    filters.append(f"{''.join(labels)}amix=inputs={len(labels)}:normalize=0,apad=whole_dur={total}[voice]")
    if music:
        m = len(parts)
        inputs += ["-stream_loop", "-1", "-i", music]
        filters.append(f"[{m}:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.13,"
                       f"atrim=0:{total},afade=t=in:d=1,afade=t=out:st={max(0, total - 2)}:d=2[bg]")
        filters.append("[voice][bg]amix=inputs=2:normalize=0:duration=first[mix]")
        last = "[mix]"
    else:
        last = "[voice]"
    filters.append(f"{last}loudnorm=I=-14:TP=-1.5:LRA=11,atrim=0:{total}[out]")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(filters),
                    "-map", "[out]", "-ar", "44100", out_wav], check=True)
