"""Writes the Hindi script + YouTube metadata with Gemini (free tier)."""
import json
import time

import requests

from .common import env, log

FORMAT_BRIEF = {
    "short": (
        "a YouTube Short (vertical), 40-55 seconds total, 6-8 scenes, "
        "about 110-140 Hindi words in all"
    ),
    "long": (
        "a long YouTube video, 5-7 minutes, 30-40 scenes, about 750-950 Hindi words, "
        "in this order: hook, background/source, the mantra line by line with "
        "word-by-word meaning, how it is traditionally practiced, common mistakes, summary"
    ),
}

PROMPT = """You write scripts for a Hindi YouTube channel called "{channel}" about Vedic mantras,
tantra traditions and spiritual practices.

Topic: {topic}
Make: {brief}

Rules:
- Narration in simple, warm Hindi (Devanagari script). Write Sanskrit mantras in Devanagari,
  exactly as in the source text, with an accurate meaning.
- Present practices as tradition and belief ("शास्त्रों के अनुसार", "मान्यता है"). Never promise
  cures, money, love, success or any guaranteed result. No medical, legal or financial advice.
  Nothing aimed at controlling or harming another person (no vashikaran, maran, black magic).
  No fear-mongering.
- Name the source text (e.g. ऋग्वेद 3.62.10) only when you are sure; never invent a source.
- Start with a one-line hook. End with a short, gentle request to subscribe.
- Each scene: "narration" = 1-3 sentences; "caption" = 2-6 words of on-screen text (Hindi, or a
  mantra line); "visual_query" = 2-4 concrete
  English words for Indian stock footage of things a camera can film, e.g. "hindu temple", "diya lamp",
  "ganga ghat aarti", "incense smoke", "himalaya sunrise", "sadhu meditation", "temple bells",
  "river sunrise", "forest ashram", "fire yajna". Never abstract words like "divine light", "energy",
  "soul", "universe", "spiritual power". Avoid close-ups of people.

Return ONLY JSON in this shape:
{{
  "title": "max 90 characters, Hindi with a few English keywords{short_tag}",
  "description": "3-6 lines in Hindi, then 5-8 hashtags. Last line exactly: इस वीडियो में AI आवाज़ का प्रयोग किया गया है।",
  "tags": ["10 to 15 tags, Hindi and English"],
  "thumbnail_text": "2-4 Hindi words",
  "scenes": [{{"narration": "...", "caption": "...", "visual_query": "..."}}]
}}"""


STORY_PROMPT = """You turn the user's own story into a narrated Hindi YouTube video script for the
channel "{channel}". Make: {brief}

Rules:
- Stay faithful to the story: keep its characters, events, order and message. Do not add new events,
  claims or sources. You may simplify wording and translate into simple, warm Hindi (Devanagari).
- Keep any Sanskrit lines exactly as written in the story.
- Never add promises of cures, money or guaranteed results.
- Start with a one-line hook taken from the story. End with a short, gentle request to subscribe.
- Each scene: "narration" = 1-3 sentences; "caption" = 2-6 words of on-screen text; "visual_query" = 2-4 concrete
  English words for Indian stock footage of things a camera can film, e.g. "hindu temple", "diya lamp",
  "ganga ghat aarti", "incense smoke", "himalaya sunrise", "sadhu meditation", "temple bells",
  "river sunrise", "forest ashram", "fire yajna". Never abstract words like "divine light", "energy",
  "soul", "universe", "spiritual power". Avoid close-ups of people.

THE STORY:
\"\"\"{story}\"\"\"

Return ONLY JSON in this shape:
{{
  "title": "max 90 characters, Hindi with a few English keywords{short_tag}",
  "description": "3-6 lines in Hindi, then 5-8 hashtags. Last line exactly: इस वीडियो में AI आवाज़ का प्रयोग किया गया है।",
  "tags": ["10 to 15 tags, Hindi and English"],
  "thumbnail_text": "2-4 Hindi words",
  "scenes": [{{"narration": "...", "caption": "...", "visual_query": "..."}}]
}}"""

STORY_BRIEF = {
    "short": "a YouTube Short (vertical), 40-55 seconds, 6-8 scenes, telling the story's core",
    "long": "a long YouTube video that tells the whole story, one scene per story beat (15-45 scenes)",
}


KIDS_PROMPT = """You write a YouTube Short for a Hindi kids channel (ages 4-10) that tells
Vedic and Puranic stories.

Story: {topic}

Rules:
- 45-55 seconds, 7-9 scenes, about 120-140 words of very simple, warm Hindi (Devanagari), like a
  loving grandparent telling a bedtime story. Short sentences. Explain any hard word.
- Stay true to the traditional story, but keep it gentle: no violence, gore, fear or death
  described in detail; say it softly ("राक्षस भाग गया") if the story needs it.
- Start with "बच्चों, क्या आप जानते हो..." or a similar friendly hook.
- End with one clear lesson starting with "सीख:".
- Do NOT ask viewers to subscribe, like, comment or click anything (kids' content rules).
- Each scene: "narration" = 1-2 short sentences; "caption" = 2-5 simple Hindi words;
  "visual_query" = 2-4 concrete English words for colourful stock footage a camera can film
  (e.g. "monkey tree", "elephant river", "sunrise sky", "flute grass", "butter pot", "cows village",
  "squirrel stones", "fish ocean", "lotus pond", "kids temple"). Never abstract words.
{avoid}
Return ONLY JSON in this shape:
{{
  "title": "max 80 characters, Hindi + English, ending with #Shorts",
  "description": "2-4 simple lines in Hindi about the story and its lesson, then 4-6 hashtags such as #KidsStories #HindiKahani. Last line exactly: इस वीडियो में AI आवाज़ का प्रयोग किया गया है।",
  "tags": ["10 to 15 tags, Hindi and English, kids story related"],
  "thumbnail_text": "2-4 Hindi words",
  "scenes": [{{"narration": "...", "caption": "...", "visual_query": "..."}}]
}}"""


def write_kids_script(topic: str | None, cfg: dict, done: list[str]) -> dict:
    """topic=None lets Gemini pick a new classic story that isn't in `done`."""
    if topic:
        avoid = ""
    else:
        topic = "Choose one well-known Vedic, Upanishad or Puranic story that children love."
        avoid = ("- Do not use any of these already-made stories: " + "; ".join(done[-80:])
                 + "\n- Put the story's name in the title.\n")
    return _ask_gemini(KIDS_PROMPT.format(topic=topic, avoid=avoid), cfg)


def write_script(topic: str, fmt: str, cfg: dict, story: str | None = None) -> dict:
    short_tag = ", ending with #Shorts" if fmt == "short" else ""
    if story:
        prompt = STORY_PROMPT.format(channel=cfg["channel_name"], brief=STORY_BRIEF[fmt],
                                     story=story.strip()[:12000], short_tag=short_tag)
    else:
        prompt = PROMPT.format(channel=cfg["channel_name"], topic=topic,
                               brief=FORMAT_BRIEF[fmt], short_tag=short_tag)
    return _ask_gemini(prompt, cfg)


def _ask_gemini(prompt: str, cfg: dict) -> dict:
    key = env("GEMINI_API_KEY")
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{cfg['gemini_model']}:generateContent")
    gen = {"responseMimeType": "application/json", "temperature": 0.8,
           "thinkingConfig": {"thinkingLevel": "low"}}  # less thinking = faster long scripts
    for attempt in range(6):
        body = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": gen}
        try:
            r = requests.post(url, params={"key": key}, json=body, timeout=420)
        except (requests.Timeout, requests.ConnectionError) as e:
            log(f"Gemini timed out / dropped ({type(e).__name__}), retrying in 15s")
            time.sleep(15)
            continue
        if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in gen:
            gen = {k: v for k, v in gen.items() if k != "thinkingConfig"}  # model doesn't support it
            continue
        if r.status_code in (429, 500, 502, 503, 504):
            wait = 20 * (attempt + 1)
            log(f"Gemini busy ({r.status_code}), retrying in {wait}s")
            time.sleep(wait)
            continue
        r.raise_for_status()
        parts = r.json()["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        script = json.loads(text)
        validate(script)
        log(f"Script ready: {script['title']} ({len(script['scenes'])} scenes)")
        return script
    raise RuntimeError("Gemini did not respond after 6 tries")


def validate(script: dict) -> None:
    for field in ("title", "description", "tags", "thumbnail_text", "scenes"):
        if field not in script:
            raise ValueError(f"Script is missing '{field}'")
    if not script["scenes"]:
        raise ValueError("Script has no scenes")
    for i, s in enumerate(script["scenes"]):
        if not s.get("narration", "").strip():
            raise ValueError(f"Scene {i + 1} has no narration")
        s.setdefault("caption", "")
        s.setdefault("visual_query", "temple diya")
    script["title"] = script["title"][:100]
