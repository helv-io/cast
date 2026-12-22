"""URL sanitization, yt-dlp stream resolution, and local ffmpeg HLS buffering/remux."""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from typing import Any
from urllib.parse import urlsplit

from .config import Settings
from .errors import CastError

log = logging.getLogger("cast.media")

URL_RE = re.compile(r"https?://[^\s<>\"'\u201c\u201d\u2018\u2019]+", re.I)
MEDIA_ID_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
MEDIA_NAME_RE = re.compile(r"^(index\.m3u8|init\.mp4|seg\d+\.m4s|seg\d+\.ts)$")

_BLOCKED_SUFFIXES = (".local", ".internal", ".lan", ".home.arpa")
_QUALITY_MAX_HEIGHT = {"best": None, "4k": None, "2160p": 2160, "1080p": 1080, "720p": 720, "480p": 480}


def extract_url(value: Any) -> str:
    """Extract and validate an external http(s) URL, blocking loopback/private/LAN targets."""
    if isinstance(value, list):
        value = " ".join(str(v) for v in value)
    if not isinstance(value, str):
        raise CastError(400, "missing_url", "Send a 'url' string.")
    match = URL_RE.search(value)
    if not match:
        raise CastError(400, "no_url_found", "No http(s) URL found in 'url'.")
    url = match.group(0).rstrip(".,;:!?)]}'\"")
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if not host or host == "localhost" or host.endswith(_BLOCKED_SUFFIXES):
        raise CastError(400, "unsupported_url", "That URL host is not allowed.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise CastError(400, "unsupported_url", "That URL host is not allowed.")
    except ValueError:
        pass
    return url


def ytdlp_info(url: str, timeout: int = 60) -> dict[str, Any]:
    """Resolve media metadata via yt-dlp without downloading."""
    cmd = ["yt-dlp", "-J", "--no-warnings", "--no-playlist", "--socket-timeout", "15", url]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise CastError(504, "resolve_timeout", "Timed out resolving the video URL.")
    if proc.returncode != 0 or not proc.stdout.strip():
        lines = (proc.stderr or "").strip().splitlines()
        last = lines[-1] if lines else "yt-dlp failed"
        last = re.sub(r"^ERROR:\s*", "", last)
        raise CastError(422, "unsupported_or_unavailable", last[:300])
    try:
        info = json.loads(proc.stdout)
    except json.JSONDecodeError:
        raise CastError(502, "resolver_error", "Could not parse yt-dlp output.")
    if info.get("_type") == "playlist" and info.get("entries"):
        info = info["entries"][0]
    return info


def _height(fmt: dict[str, Any]) -> int:
    return int(fmt.get("height") or 0)


def _vcodec(fmt: dict[str, Any]) -> str:
    return (fmt.get("vcodec") or "none").lower()


def _acodec(fmt: dict[str, Any]) -> str:
    return (fmt.get("acodec") or "none").lower()


def _is_hls(fmt: dict[str, Any]) -> bool:
    return str(fmt.get("protocol") or "").startswith("m3u8")


def _is_variant(fmt: dict[str, Any]) -> bool:
    return bool(fmt.get("manifest_url")) and fmt.get("manifest_url") != fmt.get("url")


def _video_rank(fmt: dict[str, Any]) -> tuple[int, int, float]:
    vc = _vcodec(fmt)
    h264 = 1 if vc.startswith(("avc1", "h264")) else 0
    return (_height(fmt), h264, float(fmt.get("tbr") or 0))


def _apply_quality_cap(formats: list[dict[str, Any]], quality: str) -> list[dict[str, Any]]:
    max_h = _QUALITY_MAX_HEIGHT.get((quality or "best").strip().lower())
    if not max_h:
        return formats
    capped = [f for f in formats if _height(f) == 0 or _height(f) <= max_h]
    return capped or formats


_DESCRIPTIVE_MARKERS = ("audio description", "descriptive", "described", "description")


def parse_audio_langs(value: Any, default: str = "original") -> list[str]:
    """Parse a comma-separated audio language priority list (e.g. 'pt,en,original')."""
    raw = value if isinstance(value, str) and value.strip() else default
    prefs = [p.strip().lower().replace("_", "-") for p in str(raw or "original").split(",")]
    prefs = [p for p in prefs if p]
    return prefs or ["original"]


def _note(fmt: dict[str, Any]) -> str:
    return str(fmt.get("format_note") or "").lower()


def _lang(fmt: dict[str, Any]) -> str:
    return str(fmt.get("language") or "").lower().replace("_", "-")


def _is_descriptive(fmt: dict[str, Any]) -> bool:
    note = _note(fmt)
    return any(mk in note for mk in _DESCRIPTIVE_MARKERS)


def _is_drc(fmt: dict[str, Any]) -> bool:
    note = _note(fmt)
    return "drc" in note.replace("(", " ").replace(")", " ").replace(",", " ").split()


def _is_dubbed(fmt: dict[str, Any]) -> bool:
    return "dub" in _note(fmt)


def _lang_pref(fmt: dict[str, Any]) -> float:
    try:
        return float(fmt.get("language_preference") or 0)
    except (TypeError, ValueError):
        return 0.0


def _lang_matches(lang: str, code: str) -> bool:
    if not lang or not code:
        return False
    return lang == code or lang.split("-", 1)[0] == code.split("-", 1)[0]


def _is_original(fmt: dict[str, Any], info_language: str) -> bool:
    if _is_dubbed(fmt) or _is_descriptive(fmt):
        return False
    if _lang_pref(fmt) > 0:
        return True
    note = _note(fmt)
    if "original" in note or "default" in note:
        return True
    lang = _lang(fmt)
    if info_language and lang and _lang_matches(lang, info_language):
        return True
    return False


def _audio_bitrate(fmt: dict[str, Any]) -> float:
    return float(fmt.get("abr") or fmt.get("tbr") or 0)


def audio_rank(fmt: dict[str, Any], prefs: list[str], info_language: str = "") -> tuple:
    """Rank an audio-bearing format: track quality flags, preference match, codec, bitrate."""
    clean = 0 if (_is_descriptive(fmt) or _is_drc(fmt)) else 1
    match = 0
    for i, pref in enumerate(prefs):
        if pref in ("original", "default"):
            ok = _is_original(fmt, info_language) or (pref == "default" and "default" in _note(fmt))
        else:
            ok = _lang_matches(_lang(fmt), pref) and not _is_descriptive(fmt)
        if ok:
            match = len(prefs) - i
            break
    not_dubbed = 0 if _is_dubbed(fmt) else 1
    aac = 1 if _acodec(fmt).startswith("mp4a") else 0
    return (clean, match, not_dubbed, aac, _audio_bitrate(fmt), _lang_pref(fmt))


def select_audio(auds: list[dict[str, Any]], audio_lang: str = "original", info_language: str = "") -> dict[str, Any]:
    prefs = parse_audio_langs(audio_lang)
    return max(auds, key=lambda f: audio_rank(f, prefs, info_language))


def pick_stream(info: dict[str, Any], quality: str = "best", audio_lang: str = "original") -> dict[str, Any]:
    """Choose the best castable stream, preferring live local HLS buffering for live HLS."""
    formats = [f for f in info.get("formats") or [] if f.get("url")]
    formats = _apply_quality_cap(formats, quality)
    live = info.get("live_status") == "is_live" or bool(info.get("is_live"))
    title = info.get("title") or ""

    # 1. Muxed HLS variants (live broadcasts, Periscope, Twitch, direct HLS)
    hls_muxed = [f for f in formats if _is_hls(f) and _vcodec(f) != "none" and _acodec(f) != "none"]
    if hls_muxed:
        prefs = parse_audio_langs(audio_lang)
        info_language = str(info.get("language") or "").lower()
        best = max(hls_muxed, key=lambda f: (_video_rank(f), audio_rank(f, prefs, info_language)))
        chosen_url = (
            best.get("manifest_url")
            if best.get("manifest_url") and not _is_variant(best)
            else best["url"]
        )
        return {
            "url": chosen_url,
            "content_type": "application/x-mpegURL",
            "stream_type": "LIVE" if live else "BUFFERED",
            "format_id": best.get("format_id"),
            "height": _height(best),
            "width": best.get("width"),
            "title": title,
            "live": live,
            "remux": None,
            "vcodec": _vcodec(best),
            "headers": best.get("http_headers") or {},
            "live_buffer": bool(live),
        }

    # 2. Progressive muxed files (MP4/H.264)
    prog = [
        f for f in formats
        if not _is_hls(f)
        and _vcodec(f) != "none"
        and _acodec(f) != "none"
        and str(f.get("protocol") or "https").startswith(("http", "https"))
    ]
    if prog:
        mp4 = (
            [f for f in prog if f.get("ext") == "mp4" and _vcodec(f).startswith(("avc1", "h264"))]
            or [f for f in prog if f.get("ext") == "mp4"]
            or prog
        )
        prefs = parse_audio_langs(audio_lang)
        info_language = str(info.get("language") or "").lower()
        best = max(mp4, key=lambda f: (_video_rank(f), audio_rank(f, prefs, info_language)))
        ctype = "video/mp4" if best.get("ext") == "mp4" else f"video/{best.get('ext') or 'mp4'}"
        return {
            "url": best["url"],
            "content_type": ctype,
            "stream_type": "BUFFERED",
            "format_id": best.get("format_id"),
            "height": _height(best),
            "width": best.get("width"),
            "title": title,
            "live": live,
            "remux": None,
            "vcodec": _vcodec(best),
            "headers": best.get("http_headers") or {},
            "live_buffer": False,
        }

    # 3. Separate video + audio (YouTube, Vimeo): lossless fMP4 HLS remux
    vids = [f for f in formats if _vcodec(f) != "none" and _acodec(f) == "none"]
    auds = [f for f in formats if _vcodec(f) == "none" and _acodec(f) != "none"]
    if vids and auds:
        h264 = [f for f in vids if _vcodec(f).startswith(("avc1", "h264"))]
        cand = h264 if h264 and max(_height(f) for f in h264) >= 1080 else vids
        vid = max(cand, key=_video_rank)
        info_language = str(info.get("language") or "").lower()
        aud = select_audio(auds, audio_lang, info_language)
        return {
            "url": None,
            "content_type": "application/x-mpegURL",
            "stream_type": "LIVE" if live else "BUFFERED",
            "format_id": f"{vid.get('format_id')}+{aud.get('format_id')}",
            "height": _height(vid),
            "width": vid.get("width"),
            "title": title,
            "live": live,
            "vcodec": _vcodec(vid),
            "live_buffer": False,
            "audio_language": aud.get("language"),
            "audio_format_note": aud.get("format_note"),
            "remux": {
                "video": vid["url"],
                "audio": aud["url"],
                "video_headers": vid.get("http_headers") or {},
                "audio_headers": aud.get("http_headers") or {},
            },
        }

    # 4. Fallback: top-level URL
    if info.get("url"):
        proto = str(info.get("protocol") or "")
        hls = proto.startswith("m3u8")
        return {
            "url": info["url"],
            "content_type": "application/x-mpegURL" if hls else "video/mp4",
            "stream_type": "LIVE" if live else "BUFFERED",
            "format_id": info.get("format_id"),
            "height": int(info.get("height") or 0),
            "width": info.get("width"),
            "title": title,
            "live": live,
            "remux": None,
            "vcodec": (info.get("vcodec") or "").lower(),
            "live_buffer": bool(live and hls),
        }

    raise CastError(422, "no_playable_stream", "No playable video stream found at that URL.")


def format_resolution(pick: dict[str, Any]) -> str | None:
    height = pick.get("height") or 0
    if not height:
        return None
    labels = {2160: "4K", 1440: "1440p", 1080: "1080p", 720: "720p", 480: "480p"}
    suffix = f" ({labels[height]})" if height in labels else ""
    return f"{pick.get('width')}x{height}{suffix}"


def _hdr_args(headers: dict[str, Any]) -> list[str]:
    ua = headers.get("User-Agent")
    rest = {k: v for k, v in headers.items() if k.lower() != "user-agent"}
    args: list[str] = []
    if ua:
        args += ["-user_agent", str(ua)]
    if rest:
        args += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in rest.items())]
    return args


MIN_SEGMENT_SECONDS = 0.5
RETIRED_MEDIA_GRACE_SECONDS = 90.0
MIN_SEGMENT_BYTES = 1024


def _playlist_entries(playlist_path: str) -> list[tuple[str, float]]:
    """Return (segment name, EXTINF duration) for each media segment listed in the playlist."""
    entries: list[tuple[str, float]] = []
    pending: float | None = None
    try:
        with open(playlist_path, "r", encoding="utf-8", errors="ignore") as fh:
            lines = [ln.strip() for ln in fh]
    except OSError:
        return entries
    for line in lines:
        if line.startswith("#EXTINF:"):
            try:
                pending = float(line[len("#EXTINF:"):].split(",", 1)[0])
            except ValueError:
                pending = 0.0
        elif line and not line.startswith("#") and line.endswith((".m4s", ".ts")):
            entries.append((line, pending if pending is not None else 0.0))
            pending = None
    return entries


def _playlist_segments(playlist_path: str) -> int:
    """Count real, non-empty segments (duration > MIN_SEGMENT_SECONDS)."""
    return sum(1 for _, dur in _playlist_entries(playlist_path) if dur > MIN_SEGMENT_SECONDS)


def _real_segments_on_disk(out_dir: str, playlist_path: str) -> int:
    """Count listed real segments that exist on disk and are larger than a bare header."""
    count = 0
    for name, dur in _playlist_entries(playlist_path):
        if dur <= MIN_SEGMENT_SECONDS:
            continue
        try:
            if os.path.getsize(os.path.join(out_dir, os.path.basename(name))) >= MIN_SEGMENT_BYTES:
                count += 1
        except OSError:
            pass
    return count


def _playlist_ended(playlist_path: str) -> bool:
    try:
        with open(playlist_path, "r", encoding="utf-8", errors="ignore") as fh:
            return "#EXT-X-ENDLIST" in fh.read()
    except OSError:
        return False



_SEG_NUM_RE = re.compile(r"(\d+)\.(?:m4s|ts)$")


def parse_playlist_full(playlist_path: str) -> dict[str, Any]:
    """Parse an ffmpeg HLS playlist: media sequence, target duration, map URI, segments, ended."""
    out: dict[str, Any] = {"media_sequence": 0, "target_duration": 2, "map": None, "segments": [], "ended": False}
    pending: float | None = None
    try:
        with open(playlist_path, "r", encoding="utf-8", errors="ignore") as fh:
            lines = [ln.strip() for ln in fh]
    except OSError:
        return out
    for line in lines:
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            try:
                out["media_sequence"] = int(line.split(":", 1)[1])
            except ValueError:
                pass
        elif line.startswith("#EXT-X-TARGETDURATION:"):
            try:
                out["target_duration"] = int(float(line.split(":", 1)[1]))
            except ValueError:
                pass
        elif line.startswith("#EXT-X-MAP:"):
            out["map"] = line
        elif line.startswith("#EXTINF:"):
            try:
                pending = float(line[len("#EXTINF:"):].split(",", 1)[0])
            except ValueError:
                pending = 0.0
        elif line == "#EXT-X-ENDLIST":
            out["ended"] = True
        elif line and not line.startswith("#") and line.endswith((".m4s", ".ts")):
            m = _SEG_NUM_RE.search(line)
            seq = int(m.group(1)) if m else out["media_sequence"] + len(out["segments"])
            out["segments"].append({"seq": seq, "name": line, "dur": pending if pending is not None else 0.0})
            pending = None
    return out


def reserve_segments_for(seconds: float, hls_time: float) -> int:
    """Map a live buffer in seconds to held-back segments. 0 seconds means no holdback."""
    if seconds <= 0:
        return 0
    return max(1, int(round(seconds / max(0.1, hls_time))))


class LiveEdgePacer:
    """Publish a live playlist on a steady cadence, holding a reserve of newer segments back.

    The first playlist request anchors a monotonic clock and exposes everything up to
    latest - reserve. Later requests advance the exposed end on the real segment cadence,
    never past the newest written segment, and never backwards. If the reserve grows past
    reserve + max_extra (upstream ran ahead), the window is nudged forward so latency
    stays bounded.
    """

    def __init__(self, reserve: int, window: int = 14, max_extra: int = 6, default_duration: float = 2.0):
        self.reserve = max(0, int(reserve))
        self.window = max(3, int(window))
        self.max_extra = max(1, int(max_extra))
        self.default_duration = default_duration
        self.published_end: int | None = None
        self.media_sequence: int | None = None
        self._next_release = 0.0
        self._durations: dict[int, float] = {}
        self.lock = threading.Lock()

    def _avg_duration(self) -> float:
        vals = [d for d in self._durations.values() if d > MIN_SEGMENT_SECONDS]
        if not vals:
            return self.default_duration
        return sum(vals) / len(vals)

    def update(self, segments: list[dict[str, Any]], now: float) -> tuple[int, int] | None:
        """Return (window_start_seq, published_end_seq) for the segments available now."""
        segs = [sg for sg in segments if sg["dur"] > MIN_SEGMENT_SECONDS]
        if not segs:
            return None
        for sg in segs:
            self._durations[sg["seq"]] = sg["dur"]
        if len(self._durations) > 200:
            for k in sorted(self._durations)[:-100]:
                del self._durations[k]
        first = segs[0]["seq"]
        latest = segs[-1]["seq"]
        if self.reserve == 0:
            self.published_end = latest
        elif self.published_end is None:
            self.published_end = max(first, latest - self.reserve)
            self._next_release = now + self._avg_duration()
        else:
            avg = self._avg_duration()
            prev = self.published_end
            end = prev
            # Release at most the segments whose cadence time has passed, one tick at a time.
            while now + 1e-6 >= self._next_release and end < latest:
                end += 1
                self._next_release += avg
            if end >= latest and now + 1e-6 >= self._next_release:
                # Held at the newest written segment: drop missed ticks so a later burst
                # is released on the normal cadence instead of all at once.
                self._next_release = now + avg
            if latest - end > self.reserve + self.max_extra:
                end = latest - (self.reserve + self.max_extra)
                self._next_release = now + avg
            if end < first:
                end = min(first, latest)
            self.published_end = end
        end = min(max(self.published_end, first), latest)
        self.published_end = end
        start = max(first, end - self.window + 1)
        if self.media_sequence is not None and start < self.media_sequence:
            start = self.media_sequence
        self.media_sequence = start
        return start, end


def render_paced_playlist(parsed: dict[str, Any], start: int, end: int) -> str:
    segs = [sg for sg in parsed["segments"] if start <= sg["seq"] <= end and sg["dur"] > MIN_SEGMENT_SECONDS]
    lines = [
        "#EXTM3U",
        "#EXT-X-VERSION:7",
        "#EXT-X-TARGETDURATION:%d" % (parsed.get("target_duration") or 2),
        "#EXT-X-MEDIA-SEQUENCE:%d" % start,
        "#EXT-X-INDEPENDENT-SEGMENTS",
        parsed.get("map") or '#EXT-X-MAP:URI="init.mp4"',
    ]
    for sg in segs:
        lines.append("#EXTINF:%.6f," % sg["dur"])
        lines.append(sg["name"])
    if parsed.get("ended") and parsed["segments"] and end >= parsed["segments"][-1]["seq"]:
        lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


class MediaManager:
    """Manages local ffmpeg live HLS buffers and lossless remux jobs per target."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._procs: dict[str, subprocess.Popen[bytes]] = {}
        self._jobs: dict[str, dict[str, Any]] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._live_mids: dict[str, dict[str, Any]] = {}
        self._retired: dict[str, float] = {}
        self._segment_fetches: dict[str, int] = {}

    def target_lock(self, target_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(target_id, threading.Lock())

    def cleanup_media(self) -> None:
        self._purge_retired()
        now = time.time()
        try:
            for name in os.listdir(self.settings.media_dir):
                path = os.path.join(self.settings.media_dir, name)
                if now - os.path.getmtime(path) > self.settings.media_ttl:
                    proc = self._procs.pop(name, None)
                    if proc and proc.poll() is None:
                        proc.kill()
                    shutil.rmtree(path, ignore_errors=True)
        except FileNotFoundError:
            pass

    def _stop_job(self, job: dict[str, Any] | None, retire: bool = False) -> None:
        if not job:
            return
        mid = job.get("mid")
        proc = job.get("proc")
        if mid:
            self._procs.pop(mid, None)
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
        if mid:
            if retire:
                # Keep the finished playlist and segments briefly so a receiver that is
                # still playing the previous URL does not get 404s while the replacement
                # stream is being prepared.
                with self._guard:
                    self._retired[mid] = time.time() + RETIRED_MEDIA_GRACE_SECONDS
                return
            with self._guard:
                self._live_mids.pop(mid, None)
                self._retired.pop(mid, None)
            shutil.rmtree(os.path.join(self.settings.media_dir, mid), ignore_errors=True)

    def _purge_retired(self) -> None:
        now = time.time()
        expired: list[str] = []
        with self._guard:
            for mid, until in list(self._retired.items()):
                if now >= until:
                    expired.append(mid)
                    self._retired.pop(mid, None)
                    self._live_mids.pop(mid, None)
        for mid in expired:
            shutil.rmtree(os.path.join(self.settings.media_dir, mid), ignore_errors=True)

    def stop_target_job(self, target_id: str, retire: bool = False) -> bool:
        job = self._jobs.pop(target_id, None)
        if not job:
            return False
        self._stop_job(job, retire=retire)
        return True

    def note_segment_fetch(self, mid: str, name: str) -> None:
        if not (name.endswith(".m4s") or name.endswith(".ts") or name == "init.mp4"):
            return
        with self._guard:
            self._segment_fetches[mid] = self._segment_fetches.get(mid, 0) + 1

    def segment_fetches(self, mid: str) -> int:
        with self._guard:
            return int(self._segment_fetches.get(mid, 0))

    def register_job(self, target_id: str, job: dict[str, Any]) -> None:
        self._jobs[target_id] = job

    def active_jobs_summary(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for target_id, job in list(self._jobs.items()):
            proc = job.get("proc")
            alive = bool(proc and proc.poll() is None)
            out.append(
                {
                    "target_id": target_id,
                    "target_name": job.get("target_name", target_id),
                    "mid": job.get("mid"),
                    "title": job.get("title", ""),
                    "mode": job.get("mode", "live_buffer"),
                    "running": alive,
                    "started_at": job.get("started_at"),
                }
            )
        return out

    def _log_stderr(self, target_id: str, mid: str, proc: subprocess.Popen[bytes]) -> None:
        def _reader() -> None:
            try:
                if proc.stderr is None:
                    return
                for raw in proc.stderr:
                    line = raw.decode(errors="replace").strip()
                    if line:
                        log.warning("ffmpeg[%s/%s]: %s", target_id, mid[:8], line[:240])
            except Exception:
                pass

        threading.Thread(target=_reader, daemon=True).start()

    def live_buffer_plan(self, seconds: float | None = None) -> dict[str, int]:
        """Map live buffer seconds to reserve, prefill, and ring size (segments)."""
        try:
            hls_time = float(self.settings.live_hls_time)
        except ValueError:
            hls_time = 2.0
        secs = self.settings.live_buffer_seconds if seconds is None else float(seconds)
        secs = min(30.0, max(0.0, secs))
        reserve = reserve_segments_for(secs, hls_time)
        prefill = reserve + 3 if reserve else 2
        try:
            configured = int(self.settings.live_hls_list_size)
        except ValueError:
            configured = 30
        list_size = max(configured, reserve + 20, 30)
        return {"seconds": int(round(secs)), "reserve": reserve, "prefill": prefill, "list_size": list_size}

    def start_live_buffer(
        self,
        target_id: str,
        target_name: str,
        pick: dict[str, Any],
        live_buffer_seconds: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Relay a live HLS stream through a local ffmpeg -c copy HLS ring buffer."""
        plan = self.live_buffer_plan(live_buffer_seconds)
        os.makedirs(self.settings.media_dir, exist_ok=True)
        self.cleanup_media()
        mid = secrets.token_urlsafe(18)
        out_dir = os.path.join(self.settings.media_dir, mid)
        os.makedirs(out_dir)

        cmd = [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "warning",
            "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5",
            "-rw_timeout", "15000000",
            "-fflags", "+genpts+discardcorrupt",
            "-seg_max_retry", "5",
            *_hdr_args(pick.get("headers") or {}),
            "-i", pick["url"],
            "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
            # MPEG-TS HLS carries AAC as ADTS; fMP4 needs ASC. No-op for ASC input.
            "-bsf:a", "aac_adtstoasc",
            "-f", "hls",
            "-hls_segment_type", "fmp4",
            "-hls_fmp4_init_filename", "init.mp4",
            "-hls_time", self.settings.live_hls_time,
            "-hls_list_size", str(plan["list_size"]),
            "-hls_flags", "delete_segments+independent_segments+temp_file",
            "-hls_segment_filename", os.path.join(out_dir, "seg%d.m4s"),
            os.path.join(out_dir, "index.m3u8"),
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self._procs[mid] = proc
        self._log_stderr(target_id, mid, proc)
        job = {
            "mid": mid,
            "proc": proc,
            "target_name": target_name,
            "title": pick.get("title") or "",
            "mode": "live_buffer",
            "started_at": int(time.time()),
            "reserve": plan["reserve"],
            "live_buffer_seconds": plan["seconds"],
        }
        with self._guard:
            self._live_mids[mid] = {
                "dir": out_dir,
                "pacer": LiveEdgePacer(plan["reserve"]),
                "reserve": plan["reserve"],
            }

        playlist = os.path.join(out_dir, "index.m3u8")
        init_file = os.path.join(out_dir, "init.mp4")
        started = time.time()
        deadline = started + self.settings.live_prefill_timeout
        want = max(1, plan["prefill"])

        def _ready(min_segments: int) -> bool:
            has_init = os.path.isfile(init_file) and os.path.getsize(init_file) > 0
            return has_init and _real_segments_on_disk(out_dir, playlist) >= min_segments

        finished_short = False
        while time.time() < deadline:
            if _ready(want):
                break
            rc = proc.poll()
            if rc is not None:
                time.sleep(0.2)  # let the playlist flush before judging content
                if rc == 0 and _playlist_ended(playlist) and _ready(1):
                    finished_short = True  # short stream that ended cleanly
                    break
                self._stop_job(job)
                raise CastError(
                    502,
                    "buffer_failed",
                    f"The local live buffer stopped before it filled (ffmpeg exit {rc}).",
                )
            time.sleep(0.25)

        rc = proc.poll()
        segments = _real_segments_on_disk(out_dir, playlist)
        if rc not in (None, 0) or not _ready(1):
            self._stop_job(job)
            if rc is not None and rc != 0:
                raise CastError(502, "buffer_failed", f"The local live buffer did not produce playable segments (ffmpeg exit {rc}).")
            raise CastError(504, "buffer_timeout", "Timed out filling the local live buffer.")
        if segments < want and not finished_short:
            self._stop_job(job)
            raise CastError(504, "buffer_timeout", "Timed out filling the local live buffer.")

        url = f"{self.settings.public_url}/media/{mid}/index.m3u8"
        info = {
            "job": job,
            "segments": segments,
            "prefill_sec": round(time.time() - started, 2),
            "live_buffer_seconds": plan["seconds"],
            "reserve_segments": plan["reserve"],
        }
        return url, info

    def start_remux(self, target_id: str, target_name: str, pick: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Losslessly remux separate video + audio streams into local fMP4 HLS."""
        os.makedirs(self.settings.media_dir, exist_ok=True)
        self.cleanup_media()
        remux = pick["remux"]
        mid = secrets.token_urlsafe(18)
        out_dir = os.path.join(self.settings.media_dir, mid)
        os.makedirs(out_dir)

        cmd = [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
            *_hdr_args(remux["video_headers"]), "-i", remux["video"],
            *_hdr_args(remux["audio_headers"]), "-i", remux["audio"],
            "-map", "0:v:0", "-map", "1:a:0", "-c", "copy",
            # No-op when audio is already ASC (MP4/M4A); converts ADTS if present.
            "-bsf:a", "aac_adtstoasc",
            "-f", "hls", "-hls_time", "4", "-hls_segment_type", "fmp4",
            "-hls_playlist_type", "event", "-hls_flags", "independent_segments",
            "-hls_fmp4_init_filename", "init.mp4",
            "-hls_segment_filename", os.path.join(out_dir, "seg%d.m4s"),
            os.path.join(out_dir, "index.m3u8"),
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self._procs[mid] = proc
        job = {
            "mid": mid,
            "proc": proc,
            "target_name": target_name,
            "title": pick.get("title") or "",
            "mode": "remux",
            "started_at": int(time.time()),
        }

        playlist = os.path.join(out_dir, "index.m3u8")
        deadline = time.time() + 25.0
        while time.time() < deadline:
            if (
                os.path.exists(playlist)
                and os.path.getsize(playlist) > 0
                and (os.path.exists(os.path.join(out_dir, "seg1.m4s")) or proc.poll() is not None)
            ):
                break
            if proc.poll() is not None and not os.path.exists(playlist):
                err_out = (proc.stderr.read() if proc.stderr else b"") or b""
                lines = err_out.decode(errors="replace").strip().splitlines()
                self._stop_job(job)
                raise CastError(502, "remux_failed", (lines[-1] if lines else "ffmpeg failed")[:300])
            time.sleep(0.25)

        if not os.path.exists(playlist):
            self._stop_job(job)
            raise CastError(504, "remux_timeout", "Timed out preparing the stream.")

        return f"{self.settings.public_url}/media/{mid}/index.m3u8", job

    def paced_playlist(self, mid: str, now: float | None = None) -> str | None:
        """Return the paced live-edge playlist for a live buffer job, or None to serve the file."""
        if not MEDIA_ID_RE.match(mid):
            return None
        with self._guard:
            entry = self._live_mids.get(mid)
        if not entry:
            return None
        playlist = os.path.join(entry["dir"], "index.m3u8")
        if not os.path.isfile(playlist):
            return None
        parsed = parse_playlist_full(playlist)
        on_disk = []
        for sg in parsed["segments"]:
            try:
                if os.path.getsize(os.path.join(entry["dir"], os.path.basename(sg["name"]))) >= MIN_SEGMENT_BYTES:
                    on_disk.append(sg)
            except OSError:
                pass
        parsed["segments"] = on_disk
        pacer: LiveEdgePacer = entry["pacer"]
        with pacer.lock:
            pos = pacer.update(on_disk, time.monotonic() if now is None else now)
            if pos is None:
                return None
            return render_paced_playlist(parsed, pos[0], pos[1])

    def resolve_media_file(self, mid: str, name: str) -> tuple[str, str, str] | None:
        if not MEDIA_ID_RE.match(mid) or not MEDIA_NAME_RE.match(name):
            return None
        path = os.path.join(self.settings.media_dir, mid, name)
        if not os.path.isfile(path):
            return None
        ext = name.rsplit(".", 1)[1]
        ctype = {
            "m3u8": "application/vnd.apple.mpegurl",
            "mp4": "video/mp4",
            "m4s": "video/mp4",
            "ts": "video/mp2t",
        }[ext]
        cache = (
            "public, max-age=60"
            if ext in ("ts", "m4s", "mp4")
            else "no-cache, no-store, must-revalidate"
        )
        return path, ctype, cache
