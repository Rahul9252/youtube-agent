# YouTube Agent — Vedic mantra channel (free stack)

Every morning this agent picks the next topic from `topics.csv` and then:

1. **Writes the script** in Hindi with Gemini (free API): scenes, title, description, tags.
2. **Records the voice-over** with edge-tts (free Microsoft Hindi voices).
3. **Finds footage** on Pixabay (free stock videos; Pexels too if you have an old key), with a generated saffron background as a fallback.
4. **Edits the video** with FFmpeg: a 9:16 Short and a 16:9 long video with Hindi captions and optional music.
5. **Makes a thumbnail** with big gold Hindi text.
6. **Sends you a preview on Telegram** with ✅ Approve / ❌ Reject buttons.
7. **Publishes after you approve:**
   - `upload_mode: manual` (start here): the bot sends you the video, thumbnail, title, description and tags. You upload in the YouTube Studio app (about 2 minutes).
   - `upload_mode: api`: the agent uploads by itself. Switch to this only after your API project passes YouTube's audit (step 6 below). Before that, YouTube locks every API upload as private, and the lock can't be appealed.

All of it runs free on GitHub Actions. You don't need to keep a laptop on.

---

## Setup (about 30 minutes, once)

### 1. Put the code on GitHub
Create a **private** repo, for example `youtube-agent`, and upload all of these files to it, including the `.github` folder.

### 2. Get the free keys
| Secret name | Where to get it |
|---|---|
| `GEMINI_API_KEY` | aistudio.google.com → **Get API key** |
| `PIXABAY_API_KEY` | pixabay.com/api/docs → log in → the green **key** in the Parameters table |
| `TELEGRAM_BOT_TOKEN` | In Telegram, message **@BotFather** → `/newbot` → copy the token |
| `TELEGRAM_CHAT_ID` | Send any message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `"chat":{"id": ...}` |

### 3. Add them as GitHub secrets
Repo → **Settings → Secrets and variables → Actions → New repository secret**, one secret per row above.

### 4. Set your channel name
Edit `config.yaml`: set `channel_name`, and change the voice if you want a male voice (`hi-IN-MadhurNeural`).
Optional: put a royalty-free track at `assets/music/bg.mp3`, for example from the YouTube Audio Library.

### 5. Run it once
Repo → **Actions → Daily YouTube video → Run workflow**. In a few minutes you'll get the preview on Telegram.
After that it runs by itself every day at 06:47 IST.

### 6. Later: let the agent post by itself (optional)
1. console.cloud.google.com → new project → enable **YouTube Data API v3**.
2. **OAuth consent screen** → External → add your Gmail as a test user → then click **Publish app**.
   (If the app stays in *Testing*, Google expires the login every 7 days.)
3. **Credentials → Create OAuth client ID → Desktop app** → download it as `client_secret.json`.
4. On your laptop: `pip install -r requirements.txt` → `python auth_youtube.py` → sign in → copy the printed token into the secret `YT_TOKEN_JSON`.
5. Apply for the audit with the **YouTube API Services Audit and Quota Extension form** (search that name). Describe it as "personal tool that uploads videos to my own channel after my manual approval".
6. Once approved, set `upload_mode: "api"` in `config.yaml`.

---

## Everyday use
- **Add topics:** add rows to `topics.csv` with status `pending`. Rejected topics get status `rejected`. Change them back to `pending` to retry.
- **One-off topic:** Actions → Run workflow → type a topic.
- **Test without Gemini:** `python -m agent.pipeline --script samples/gayatri_short.json --formats short --no-approval`
- **Full-quality files:** every run keeps the 1080p videos for 7 days under Actions → the run → **Artifacts**.

## Keeping the channel safe and monetizable
- Always set **Altered or synthetic content = Yes** in Studio. The API mode sets it automatically.
- Watch each preview before you approve. Reject anything that's wrong or repetitive. YouTube doesn't monetize mass-produced, template-like videos.
- The script prompt already avoids promising cures, money or guaranteed results, and never invents scripture sources. Don't loosen those rules: health and "guaranteed result" claims are what get channels flagged.
- Over time, add your own touch: your voice for the intro, your own experiences, viewer questions. That's what makes the channel "authentic" in YouTube's eyes.

## Files
```
agent/script_writer.py  Gemini script + metadata
agent/voice.py          edge-tts Hindi voice
agent/visuals.py        Pixabay/Pexels footage / fallback backgrounds
agent/editor.py         FFmpeg assembly + Hindi captions
agent/thumbnail.py      thumbnail
agent/telegram_bot.py   preview + approve/reject
agent/uploader.py       YouTube Data API upload
agent/pipeline.py       runs everything
config.yaml             settings
topics.csv              your content calendar
```
