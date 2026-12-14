"""AGENT 1 - Video research: YouTube URL or manual transcript file -> videos + transcripts tables.
Captions via youtube-transcript-api (translated to English when YouTube offers it), metadata via yt-dlp when
installed. Videos without captions are stored with status 'no_transcript' (never invented)."""

import re
from pathlib import Path

from xr.db import now

FAMILY_HINTS = {
    "ict_smc": r"\b(ict|smc|smart money|liquidity|order ?block|fvg|fair value|bos|choch|mss|inducement|crt)\b",
    "aox_fibonacci": r"\b(aox|ax|fib|fibonacci|standard deviation)\b",
    "indicator": r"\b(ema|sma|rsi|macd|bollinger|vwap|atr|stochastic)\b",
    "session_breakout": r"\b(asian|london|new york|ny session|session|opening range|breakout)\b",
    "support_resistance": r"\b(support|resistance|key level|snr|msnr|supply|demand)\b",
}


NETWORK_ERRORS = ("ConnectionError", "ConnectTimeout", "ReadTimeout", "Timeout", "ProxyError", "URLError",
                  "SSLError", "MaxRetryError", "NameResolution", "gaierror", "IpBlocked", "RequestBlocked",
                  "TooManyRequests", "STTWait")


def video_id(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/|shorts/|embed/|live/)([A-Za-z0-9_-]{11})", url)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", url):
        return url
    raise ValueError(f"no YouTube video id in {url!r}")


def classify(text: str) -> str:
    t = text.lower()
    scores = {k: len(re.findall(p, t)) for k, p in FAMILY_HINTS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "unknown"


def fetch_subs_ytdlp(vid: str):
    """Second route when the transcript API is blocked: yt-dlp reads the caption track list from the watch page and
    downloads the json3 captions (en first, else hi/te/any). (text, source) or (None, reason)."""
    import json as _json
    import urllib.request
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL({"skip_download": True, "quiet": True, "no_warnings": True}) as y:
            info = y.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
        for kind in ("subtitles", "automatic_captions"):
            tracks = info.get(kind) or {}
            lang = next((l for l in ("en", "en-US", "en-GB", "en-orig", "hi", "te") if l in tracks),
                        next(iter(tracks), None))
            if not lang:
                continue
            url = next((f["url"] for f in tracks[lang] if f.get("ext") == "json3"), None)
            if not url:
                continue
            data = _json.loads(urllib.request.urlopen(url, timeout=30).read())
            text = " ".join(s.get("utf8", "") for e in data.get("events", []) for s in e.get("segs") or [])
            text = " ".join(text.split())
            if text:
                return text, f"yt-dlp {kind} ({lang})"
        return None, "no captions"
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {str(e)[:80]}"


def clean_stt(text: str) -> str:
    """Fix the usual speech-to-text slips in gold talk: spaced / dotted price digits and 'goal' for gold."""
    import re as _re
    text = _re.sub(r"\b(\d)\.(\d)\.(\d\d)\b", r"\1\2\3", text)
    text = _re.sub(r"\b\d(?: \d){2,4}\b", lambda m: m.group(0).replace(" ", ""), text)
    return _re.sub(r"\bgoal\b", "gold", text, flags=_re.I)


def stt_transcribe(vid: str, model_size: str = "small"):
    """Third route for videos WITHOUT captions: download the audio (yt-dlp, no ffmpeg needed) and transcribe it
    offline with faster-whisper (CPU int8, 2 threads, translated to English). The audio is deleted afterwards.
    (text, source) or (None, 'STTWait: ...') when it should be retried later (network / RAM)."""
    from pathlib import Path
    from xr import resources
    if not resources.enough_memory(1500):
        return None, "STTWait: low free RAM"
    out = Path(__file__).resolve().parents[1] / "data" / "videos" / "audio"
    out.mkdir(parents=True, exist_ok=True)
    try:
        import yt_dlp
        url = f"https://www.youtube.com/watch?v={vid}"
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as y:
            pre = y.extract_info(url, download=False)
        if pre.get("is_live") or pre.get("live_status") in ("is_live", "is_upcoming", "post_live"):
            return None, f"STTWait: stream {pre.get('live_status')} - transcribe after it is archived"
        if (pre.get("duration") or 0) > 4 * 3600:
            return None, "too long for offline STT (> 4 h)"
        with yt_dlp.YoutubeDL({"format": "bestaudio[ext=m4a]/bestaudio", "quiet": True, "no_warnings": True,
                               "outtmpl": str(out / f"{vid}.%(ext)s")}) as y:
            info = y.extract_info(url, download=True)
        f = out / f"{vid}.{info.get('ext', 'm4a')}"
    except Exception as e:  # noqa: BLE001
        return None, f"STTWait: audio download {type(e).__name__}"
    try:
        import faster_whisper.audio as fwa
        from faster_whisper import WhisperModel
        if not getattr(fwa.av.open, "_xr_patched", False):     # PyAV >= 15 dropped `metadata_errors`
            _orig = fwa.av.open

            def _open(*a, **k):
                k.pop("metadata_errors", None)
                return _orig(*a, **k)
            _open._xr_patched = True
            fwa.av.open = _open
        model = WhisperModel(model_size, device="cpu", compute_type="int8", cpu_threads=2)
        segs, meta = model.transcribe(str(f), task="translate", vad_filter=False, beam_size=1, condition_on_previous_text=False)
        text = clean_stt(" ".join(s.text.strip() for s in segs))
        return (text or None), f"whisper-{model_size} ({meta.language}->en)" if text else "no speech"
    except Exception as e:  # noqa: BLE001
        return None, f"STTWait: whisper {type(e).__name__}: {str(e)[:60]}"
    finally:
        for g in out.glob(f"{vid}.*"):
            try:
                g.unlink()
            except OSError:
                pass


def fetch_transcript(vid: str):
    """(text, source) or (None, reason). Transcript API first; when YouTube blocks it, the yt-dlp caption route;
    when the video has no captions at all, offline speech-to-text (faster-whisper)."""
    text, src = _fetch_api(vid)
    if text is None and any(k in src for k in ("IpBlocked", "RequestBlocked", "TooManyRequests")):
        t2, s2 = fetch_subs_ytdlp(vid)
        if t2:
            return t2, s2
    if text is None and any(k in src for k in ("TranscriptsDisabled", "NoTranscriptFound", "no captions")):
        return stt_transcribe(vid)
    return text, src


def _fetch_api(vid: str):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        return None, "youtube-transcript-api not installed"
    try:
        api = YouTubeTranscriptApi()
        items = list(api.list(vid))
        if not items:
            return None, "no captions"
        pick = next((t for c in ("en", "en-US", "en-GB") for t in items if t.language_code == c), items[0])
        lang = pick.language_code
        if not lang.startswith("en") and getattr(pick, "is_translatable", False):
            try:
                pick, lang = pick.translate("en"), f"{lang}->en"
            except Exception:  # noqa: BLE001
                pass
        text = " ".join(s.text.replace("\n", " ") for s in pick.fetch())
        return text, f"captions ({'auto' if pick.is_generated else 'manual'}, {lang})"
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}"


def fetch_meta(url: str) -> dict:
    try:
        import yt_dlp
        with yt_dlp.YoutubeDL({"skip_download": True, "quiet": True, "no_warnings": True}) as y:
            i = y.extract_info(url, download=False)
        return {k: i.get(k) for k in ("title", "uploader", "upload_date", "duration")}
    except Exception:  # noqa: BLE001
        return {}


class VideoAgent:
    name = "video"

    def __init__(self, settings, db):
        self.s, self.db = settings, db

    def _store(self, vid, url, meta, text, source):
        fam = classify(text or meta.get("title") or "")
        if not self.db.query("SELECT 1 FROM videos WHERE video_id=?", (vid,)):
            self.db.insert("videos", video_id=vid, url=url, title=meta.get("title"), channel=meta.get("uploader"),
                           upload_date=meta.get("upload_date"), duration_s=meta.get("duration"),
                           language=source if text else None, family=fam,
                           status="transcribed" if text else "no_transcript", added_utc=now())
        if text:
            self.db.insert("transcripts", video_id=vid, source=source, text=text, words=len(text.split()),
                           added_utc=now())
        self.db.log(self.name, f"{vid}: {'%d words' % len(text.split()) if text else source}, family {fam}")
        return {"video_id": vid, "family": fam, "words": len(text.split()) if text else 0, "source": source}

    def add_url(self, url: str) -> dict:
        vid = video_id(url)
        if self.db.query("SELECT 1 FROM transcripts WHERE video_id=?", (vid,)):
            return {"video_id": vid, "skipped": "already transcribed"}
        text, source = fetch_transcript(vid)
        if text is None and any(k in source for k in NETWORK_ERRORS):
            raise ConnectionError(f"network unavailable ({source}) - retry later")   # job stays queued
        return self._store(vid, url, fetch_meta(url), text, source)

    def add_file(self, path: Path, title: str = None, vid: str = None, meta: dict = None) -> dict:
        """Manually supplied transcript (any language the operator pasted); `vid` keeps a real YouTube id."""
        path = Path(path)
        text = path.read_text(encoding="utf-8", errors="replace")
        vid = vid or "file_" + re.sub(r"[^A-Za-z0-9_-]", "_", path.stem)[:40]
        if self.db.query("SELECT 1 FROM transcripts WHERE video_id=?", (vid,)):
            return {"video_id": vid, "skipped": "already transcribed"}
        return self._store(vid, str(path), {"title": title or path.stem, **(meta or {})}, text, "manual file")

    def search(self, query: str, n: int = 3) -> list:
        """YouTube search without an API key (yt-dlp 'ytsearch'); returns watch URLs (no download)."""
        import yt_dlp
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}) as y:
            info = y.extract_info(f"ytsearch{n}:{query}", download=False)
        return [f"https://www.youtube.com/watch?v={e['id']}" for e in info.get("entries", []) if e.get("id")]

    def learn_concept(self, concept: str, queries, n: int = 3) -> list:
        """Search, fetch transcripts, tag them with the concept (videos.notes) - for the knowledge base."""
        out = []
        for q in queries:
            for url in self.search(q, n):
                r = self.add_batch([url])[0]
                vid = r.get("video_id")
                if vid and not r.get("error"):
                    with self.db.tx() as c:
                        c.execute("UPDATE videos SET notes=COALESCE(notes || '; ', '') || ? WHERE video_id=?",
                                  (f"concept:{concept}", vid))
                out.append({"concept": concept, "query": q, **r})
        return out

    def add_batch(self, urls) -> list:
        out = []
        for u in urls:
            try:
                out.append(self.add_url(u))
            except Exception as e:  # noqa: BLE001
                out.append({"url": u, "error": f"{type(e).__name__}: {e}"})
        return out
