# Reel Autopilot

A GitHub Action that runs every day and, with **free tools only**:

1. **Picks a topic.** It takes the next line of `topics.txt`. When the list runs out, it uses Wikipedia's featured article of the day.
2. **Researches it** with the Wikipedia API (no key).
3. **Writes a 5-part story** (a hook, three build-up parts, and a payoff) using a free LLM:
   Gemini free tier → Groq free tier → an offline fallback that builds the parts from Wikipedia's own sentences.
4. **Voices it** with Microsoft Edge neural TTS (`edge-tts`, no key), with word-by-word timing.
5. **Adds background music**: a CC0 track from Openverse (no key), or a synthesized pad if none is found.
6. **Draws the video in code** (Pillow + ffmpeg, no stock or AI images): a 1080×1920 Reel with
   "PART n / 5" labels, a progress bar, karaoke-style captions and a slow camera drift.
7. **Posts it** to Instagram Reels through the official Graph API (free). It also keeps the MP4 as a workflow artifact.

## Setup (one time)

### 1. Put this folder on GitHub
```bash
git init && git add . && git commit -m "reel autopilot" && gh repo create reel-autopilot --public --source=. --push
```
Public repos get unlimited Actions minutes. A private repo works too: each run takes about 3 minutes of the 2,000 free minutes a month.

### 2. Instagram access (free)
1. Switch your Instagram account to a **Professional** account (Creator or Business).
2. Go to https://developers.facebook.com → **Create app** → use case **"Manage messaging & content on Instagram"**
   (this is the *Instagram API with Instagram Login*, and it needs no Facebook Page).
3. In the app, open **Instagram → API setup with Instagram login**, add your account as an Instagram tester and accept the invite,
   then click **Generate token**. Make sure the token has the `instagram_business_basic` and `instagram_business_content_publish` permissions.
4. Copy the **long-lived access token** and your **Instagram user ID**. The ID is shown next to the token, or you can get it with
   `curl "https://graph.instagram.com/me?fields=user_id,username&access_token=TOKEN"`.

### 3. Add repo secrets (Settings → Secrets and variables → Actions)
| Secret | Required | What |
|---|---|---|
| `IG_USER_ID` | yes | Instagram user ID |
| `IG_ACCESS_TOKEN` | yes | Long-lived token (lasts 60 days) |
| `GH_PAT` | recommended | Fine-grained PAT for this repo with *Secrets: read & write*. It lets `refresh-ig-token.yml` renew the token automatically. |
| `GEMINI_API_KEY` | strongly recommended | Free key from https://aistudio.google.com/apikey: writes the story |
| `GROQ_API_KEY` | optional | Free key from https://console.groq.com/keys: backup story writer |

### 4. Test it
Go to **Actions → Daily Reel → Run workflow**, tick **dry_run**, and download the `reel-N` artifact to watch the video.
When it looks right, run it again without dry_run, or let the schedule (13:30 UTC daily) take over.

## Customize
- **Topics / niche:** edit `topics.txt`, or type a topic when you run the workflow by hand.
- **Story style:** edit `PROMPT` in `reelbot/story.py`.
- **Voice:** set the env `TTS_VOICE` (list voices with `edge-tts --list-voices`), e.g. `en-IN-PrabhatNeural`, `hi-IN-MadhurNeural`.
- **Music mood:** set the env `MUSIC_QUERY` (default `ambient music`).
- **Schedule:** change the `cron` in `.github/workflows/daily-reel.yml`.
- **Look:** colours, fonts and layout are in `reelbot/render.py`.

## Run locally
```bash
pip install -r requirements.txt   # needs ffmpeg installed
DRY_RUN=true python -m reelbot.main
```
The output goes to `out/reel.mp4`, `out/story.json` and `out/caption.txt`.

## Notes
- `history.json` records what was posted, so topics don't repeat. It is committed after each post, which also keeps
  GitHub from pausing the schedule after 60 days without activity.
- Instagram allows up to 50 API-published posts per 24 hours.
- The font is Anton (SIL Open Font License, see `assets/fonts/OFL.txt`).
