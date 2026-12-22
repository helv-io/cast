<p align="center"><img src="docs/images/logo.svg" width="72" alt="Cast logo"></p>
<h1 align="center">cast</h1>

<p align="center">Self-hosted media casting gateway that resolves web video and live broadcast URLs via `yt-dlp`, buffers live HLS locally with `ffmpeg -c copy` for stutter-free 4K playback, and sends streams to dynamic targets discovered from **Home Assistant** or **standalone Chromecast**.</p>

<p align="center"><img src="docs/images/web-ui.png" alt="Cast dashboard: Home Assistant connection, discovered targets, quick cast, and active streams"></p>

## Highlights

- **Dynamic Home Assistant Targets:** Queries Home Assistant `media_player` entities tagged with your chosen label (default `cast_target`), automatically wakes TVs in `off`/`standby`, and reflects playback state in HA.
- **First-Class Home Assistant Auth:** Supports both browser-based **IndieAuth OAuth2** (one-click *Sign in with Home Assistant* in the built-in dark-mode dashboard, with automatic token refresh) and headless **Long-Lived Access Tokens** (`HA_TOKEN`).
- **Standalone Non-HA Fallback:** Works without Home Assistant using direct Chromecast playback via automatic **mDNS/Zeroconf discovery** and/or static `CAST_TARGETS_JSON` for routed VLANs.
- **Local Live HLS Buffer:** Relays live HLS streams through a local `ffmpeg -c copy` fMP4 HLS ring buffer (2s segments, zero transcoding, native Chromecast MSE playback without JS TS-to-fMP4 transmuxing) so Chromecast receivers absorb upstream CDN jitter without stuttering.
- **Lossless Split-Stream Remux:** Remuxes separate video + audio tracks (e.g., YouTube 1080p/4K) into local fMP4 HLS on the fly.
- **Zero-Maintenance iOS Shortcut:** `GET /tvs` returns a live list of friendly target names, so your iPhone Share Sheet picker stays in sync automatically.

---

## Supported Services

Cast resolves links with [`yt-dlp`](https://github.com/yt-dlp/yt-dlp), which ships [1,000+ site extractors](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md), and it also plays direct `.m3u8` (HLS) and `.mp4` stream URLs. Major supported platforms include:

| Category | Platforms |
| --- | --- |
| Video platforms | YouTube (videos, Shorts, and live streams), Vimeo, Dailymotion, Bilibili, Rumble |
| Social media | X / Twitter (posts and live broadcasts, including 4K), Reddit, TikTok, Instagram, Facebook |
| Live streaming | Twitch (live channels, VODs, and clips), Kick, X / Twitter live broadcasts |
| Audio | SoundCloud |
| Direct streams | Any direct HLS (`.m3u8`) or MP4 (`.mp4`) URL, such as public broadcaster live streams |

For the complete list, see [yt-dlp supported sites](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md). DRM-protected subscription services such as Netflix, Disney+, and Max are not supported.

---

## Architecture

```text
iPhone Share Sheet (4-action Shortcut)
  │
  ├── GET  /tvs   ──► Home Assistant (label: cast_target)
  │               └── or Standalone Chromecast (mDNS / static JSON)
  │
  └── POST /play  ──► yt-dlp resolver
                       ├── Live HLS   ──► ffmpeg -c copy local buffer (/media/<id>/index.m3u8)
                       ├── Split VOD  ──► ffmpeg fMP4 lossless remux  (/media/<id>/index.m3u8)
                       └── Direct MP4 ──► direct URL
                                           └──► HA media_player.play_media (auto-wake)
                                                or pychromecast
```

---

## Quick Start (Docker Compose)

1. Clone the repository and create your environment file:

   ```bash
   git clone https://github.com/helv-io/cast.git
   cd cast
   cp .env.example .env
   ```

2. Edit `.env` and set at least `CAST_TOKEN` and `CAST_PUBLIC_URL` (the URL reachable by both your TVs and your iPhone):

   ```env
   CAST_TOKEN=replace-with-a-long-random-token
   CAST_PUBLIC_URL=https://cast.example.com
   CAST_BACKEND=auto
   HA_URL=http://homeassistant.local:8123
   ```

3. Pull the published image (`ghcr.io/helv-io/cast:latest`) and start the container:

   ```bash
   docker compose pull
   docker compose up -d
   ```

4. Open `https://cast.example.com/`, sign in with `CAST_TOKEN`, and click **Sign in with Home Assistant** (or set `HA_TOKEN` in `.env` for headless setup).

To upgrade, run `docker compose pull && docker compose up -d`.

Image tags:

- `latest`: the newest stable release.
- `X.Y.Z` and `vX.Y.Z`: one specific release, for example `ghcr.io/helv-io/cast:1.0.6`.

Every release is listed on the [GitHub Releases](https://github.com/helv-io/cast/releases) page and in [CHANGELOG.md](CHANGELOG.md).

---

## Home Assistant Setup

### Option A: IndieAuth OAuth2 (Recommended)

Home Assistant natively supports IndieAuth OAuth2 without registering any client secrets:

1. Ensure `CAST_PUBLIC_URL` matches the URL you open in your browser (e.g., `https://cast.example.com`).
2. Mount a persistent volume at `/data` (included in `docker-compose.yml`).
3. Visit `https://cast.example.com/`, enter `CAST_TOKEN`, confirm your Home Assistant URL, and click **Sign in with Home Assistant**.
4. Tokens are saved to `/data/ha_auth.json` (`0600`) and refreshed automatically before expiry.

### Option B: Long-Lived Access Token (Headless)

Create a Long-Lived Access Token in your Home Assistant profile and set `HA_URL` and `HA_TOKEN` in `.env`.

### Tagging Targets with `cast_target`

To keep speakers and non-video entities out of your TV picker:

1. In Home Assistant, go to **Settings → Labels** and create a label named `cast_target`.
2. Assign the `cast_target` label to each TV or display `media_player` entity you want to expose.
3. If no entities have the label and `HA_DISCOVER_ALL_MEDIA_PLAYERS=true`, Cast falls back to discovering all available `media_player` entities supporting `PLAY_MEDIA`.

---

## Standalone Non-Home-Assistant Fallback (Chromecast)

When `CAST_BACKEND=auto` (default) and Home Assistant is not configured, or when `CAST_BACKEND=chromecast`, Cast talks directly to Chromecast devices:

- **Automatic LAN discovery (mDNS):** Enabled by default (`CAST_CHROMECAST_MDNS=true`). For Docker on Linux, use `network_mode: host` or an mDNS reflector so multicast discovery reaches your TVs.
- **Static targets for routed VLANs or bridge Docker:** Define `CAST_TARGETS_JSON` in `.env`:

  ```env
  CAST_TARGETS_JSON=[{"id":"living_room","name":"Living Room TV","host":"192.0.2.10"},{"id":"bedroom","name":"Bedroom TV","host":"192.0.2.11"},{"id":"office","name":"Office Display","host":"192.0.2.12"},{"id":"patio","name":"Patio Projector","host":"192.0.2.13"}]
  ```

---

## iPhone Shortcut: Cast to TV

**Cast to TV** is a signed, ready-to-use Apple Shortcut. It asks for your Cast server URL and API token once, when you import it, and then lets you cast from the Share Sheet or your clipboard.

### 1. Get your API token

Your API token is the `CAST_TOKEN` value you set in `.env` (or in your Docker Compose environment). If you have not set one yet, generate a long random token, for example with:

```bash
openssl rand -hex 24
```

Put it in `.env` as `CAST_TOKEN=...` and restart the container. The same token signs you in to the web dashboard and authorizes API calls.

### 2. Import and set up Cast to TV

1. Download [**Cast to TV.shortcut**](docs/Cast%20to%20TV.shortcut) and open it on your iPhone, iPad, or Mac.
2. Tap **Set Up Shortcut**.
3. Enter your Cast server URL with no trailing slash (for example `https://cast.example.com`), then tap next.
4. Enter your `CAST_TOKEN`, then tap **Add Shortcut**.

### 3. Use it

- **From the Share Sheet:** share any video or live stream link from X, YouTube, Safari, or another app, then tap **Cast to TV**.
- **Directly:** tap **Cast to TV** in the Shortcuts app to cast whatever URL is on your clipboard.

Either way, the shortcut loads your current TV list from the server, asks **Cast to which TV?**, and starts playback on the TV you pick.

---

## Android: Cast to TV

On Android, install cast as a web app named **Cast to TV**. It then appears in the Android share menu.

### 1. Install Cast to TV

1. Open your Cast server (for example `https://cast.example.com`) in Chrome on Android and sign in with your `CAST_TOKEN`.
2. Open the Chrome menu and tap **Install app** (or **Add to Home screen**, then **Install**).

### 2. Use it

Share a video or live stream link from X, YouTube, Chrome, or another app, then tap **Cast to TV**. The app finds the link in what you shared, lists your displays, and starts playback on the display you tap. Displays that are unavailable are shown but cannot be picked. If you are not signed in, the app asks for your `CAST_TOKEN` first and then continues with the shared link.

---

## API Reference

All endpoints except `GET /healthz` and `GET /media/{mid}/{name}` require `Authorization: Bearer <CAST_TOKEN>` (or an active admin dashboard session cookie).

| Method & Path | Description |
| --- | --- |
| `GET /healthz` | Unauthenticated health check (`version`, `backend`, `ha_connected`, `targets_count`). |
| `GET /tvs` or `GET /targets` | Returns live targets (`targets` objects + `names` array for iOS Shortcuts). Pass `?refresh=true` to force mDNS refresh. |
| `POST /play` | Resolves `url`, buffers/remuxes if needed, and starts playback on `target` (matched by entity ID, friendly name, or slug). Supports `"dry_run": true`, `"quality": "best"|"1080p"|"720p"`, and an optional `"audio_lang"` override (see `CAST_AUDIO_LANG`), and an optional `"live_buffer_seconds"` override (see `CAST_LIVE_BUFFER_SECONDS`). |
| `GET /settings` | Returns the saved runtime settings (`live_buffer_seconds`, `reserve_segments`, `prefill_segments`). |
| `POST /settings` or `PATCH /settings` | Saves runtime settings, for example `{"live_buffer_seconds": 8}`. |
| `POST /stop` | Stops any local `ffmpeg` buffer for `target` and stops playback on the TV. |
| `GET /api/status` | Returns backend mode, Home Assistant auth status, Chromecast status, and active local streams. |
| `GET /` | Dark-mode admin dashboard for Home Assistant OAuth2 sign-in, target inspection, and quick testing. |
| `GET /logs` | **Live logs** tab: recent application, request, and ffmpeg log lines, updated live. Uses the dashboard sign-in. |
| `GET /api/logs` | Returns buffered log lines as JSON. `after=<seq>` returns only newer lines, and `wait=<seconds>` (up to 25) waits for new lines. |


## Live Logs

Open the dashboard, then tap **Live logs** in the top bar, or go straight to `/logs`. It uses the same sign-in as the dashboard.

- Shows the last 2,000 log lines kept in memory, including lines from before the tab was opened, and adds new lines as they happen.
- Includes application logs, one line per request (method, path, status, and duration), and ffmpeg warnings from the local live buffer.
- Each line has a timestamp in America/New_York time, labeled EST or EDT, plus its level and logger.
- Filter by level (Debug, Info, Warning, Error), by logger, or by search text.
- **Pause** and **Resume** hold and release live updates, **Auto-scroll** follows the newest line and turns off when you scroll up, **Clear view** hides the lines shown so far, and **Copy** and **Download** export the lines that match the current filters.
- Tokens, passwords, cookies, authorization headers, and sign-in codes are replaced with `[redacted]`.

---

## Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `CAST_TOKEN` | *(required)* | Bearer token for API calls and admin dashboard login. |
| `CAST_PUBLIC_URL` | `http://localhost:8080` | Public URL used for local HLS playback URLs and HA OAuth2 `client_id`/`redirect_uri`. |
| `CAST_BACKEND` | `auto` | `auto` (HA if configured, else Chromecast), `homeassistant`, or `chromecast`. |
| `HA_URL` | *(empty)* | Base URL of your Home Assistant instance. |
| `HA_TOKEN` | *(empty)* | Optional Long-Lived Access Token (alternative to OAuth2). |
| `HA_TARGET_LABEL` | `cast_target` | Home Assistant label used to filter `media_player` entities. |
| `HA_DISCOVER_ALL_MEDIA_PLAYERS` | `true` | Fall back to all available `PLAY_MEDIA` entities when label is empty or unmatched. |
| `HA_ALLOWLIST` / `HA_DENYLIST` | *(empty)* | Optional comma-separated entity IDs to include or exclude. |
| `HA_AUTO_WAKE` | `true` | Automatically call `media_player.turn_on` if target is `off` or `standby`. |
| `CAST_CHROMECAST_MDNS` | `true` | Enable Zeroconf/mDNS discovery in standalone Chromecast mode. |
| `CAST_TARGETS_JSON` | *(empty)* | Static JSON array of Chromecast targets for routed networks. |
| `CAST_LIVE_BUFFER_SECONDS` | `8` | Seconds of live video held back locally (0 to 30, step 2). The WebUI **Live buffer** slider saves this to `/data/settings.json`, so WebUI and iOS Shortcut casts both use it. `POST /play` accepts an optional `live_buffer_seconds` override. |
| `CAST_AUDIO_LANG` | `original` | Audio track preference, as a comma-separated priority list. See [Audio Track Selection](#audio-track-selection). |

### Audio Track Selection

`CAST_AUDIO_LANG` chooses which audio track is used when a video offers several, both for split video + audio remuxes (such as YouTube 1080p/4K) and for muxed HLS or progressive streams that carry per-language variants. It defaults to `original`.

The default matters because `yt-dlp` lists every audio track of multi-language and auto-dubbed YouTube videos, and those dubs often have the same or a slightly higher bitrate than the original track. Picking by bitrate alone can therefore play a dub (for example Arabic) instead of the video's original language. `original` selects the track that `yt-dlp` marks as the original or default audio (via `language_preference`, the `original`/`default` note, or the video's own language), and skips tracks marked as dubbed.

The value is a comma-separated priority list, tried left to right:

| Value | Behavior |
| --- | --- |
| `original` | The video's original audio track (default). |
| `en` | English audio; falls back to the best available track if there is none. |
| `en,pt,original` | English if available, otherwise Portuguese, otherwise the original track. |
| `pt,en,original` | Portuguese if available, otherwise English, otherwise the original track. |

Language codes are case-insensitive and match regional variants, so `en` matches `en`, `en-US`, and `en-GB`. Audio description (descriptive) tracks and dynamic range compressed (`drc`) tracks are only used when no normal track matches. Ties go to the higher audio bitrate.

`POST /play` accepts an optional `"audio_lang"` field that overrides `CAST_AUDIO_LANG` for that request, for example `{"url": "https://www.youtube.com/watch?v=...", "target": "Living Room TV", "audio_lang": "pt,en,original"}`.

### Live Buffer

Live HLS streams are relayed through a local ring buffer. Cast holds back a reserve of newer segments and publishes the playlist to the TV on a steady segment cadence, so short upstream stalls or bursty segment arrivals do not make the TV skip ahead.

`CAST_LIVE_BUFFER_SECONDS` sets that reserve in seconds and defaults to `8`. With 2 second segments, `8` holds back 4 segments, and playback starts after the reserve plus 3 more segments are written. `0` disables the holdback and always publishes the newest segment. The ring keeps at least the reserve plus 20 segments, so held-back segments are not deleted early.

The **Live buffer** slider in the dashboard saves the same setting for every client, including iOS Shortcut casts.

**Automatic per-display buffer:** while a live stream plays through Home Assistant, cast reads the display's player state about every 0.2 seconds. If the display keeps switching from playing to buffering (3 times within 15 seconds) after the first 20 seconds of playback, cast raises that display's own live buffer by 2 seconds, waits at least 45 seconds, and repeats while the buffering continues, up to 30 seconds. The raised value is saved per display in `/data/settings.json` and used from that display's next cast. A display always uses the larger of its automatic value and the slider, so the slider setting itself is not changed. The dashboard **Live buffer** column shows each display's automatic value when it is above the slider.

The ring lives under `/tmp/cast-media` (`CAST_MEDIA_DIR`). `docker-compose.yml` mounts a 1 GB `tmpfs` there, so HLS buffer segments are kept in RAM and never written to disk, which avoids disk scratch and wear from the constant segment writes.

---

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

To build the image locally for development only, run `docker build -t cast:dev .`. Normal deployments run the published `ghcr.io/helv-io/cast:latest` image.

### Releasing

1. Run `tools/release X.Y.Z`. It bumps the version in `pyproject.toml` and `cast_app/__init__.py`, checks they agree, runs the tests, commits `Version X.Y.Z` and tags `vX.Y.Z`.
2. Update `CHANGELOG.md` and push `main` and the tag: `git push origin main && git push origin vX.Y.Z`.
3. The Release workflow checks that the version files match the tag, runs the tests, and publishes `ghcr.io/helv-io/cast` for amd64 and arm64 with the tags `vX.Y.Z`, `X.Y.Z`, `latest` and the commit. It also creates the GitHub Release page with generated notes.

## License

[MIT](LICENSE)
