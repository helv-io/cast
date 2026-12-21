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

3. Start the container:

   ```bash
   docker compose up -d --build
   ```

4. Open `https://cast.example.com/`, sign in with `CAST_TOKEN`, and click **Sign in with Home Assistant** (or set `HA_TOKEN` in `.env` for headless setup).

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

## iPhone Share Sheet Shortcut (Dynamic Targets)

<p align="center"><img src="docs/images/ios-shortcut-preview.png" alt="Dynamic iOS Shortcut: four actions and the live TV picker"></p>

Download the full 4-page dark-mode step-by-step guide with screenshots: **[iOS Shortcut Guide (PDF)](docs/ios-shortcut-guide.pdf)**.

The Shortcut uses **4 actions** and never hardcodes TV names:

1. **Get Contents of URL** — `GET https://cast.example.com/tvs` with Header `Authorization: Bearer <CAST_TOKEN>`
2. **Get Dictionary Value** — Key `names` from `Contents of URL`
3. **Choose from List** — from `Dictionary Value` (Prompt: `Which TV?`)
4. **Get Contents of URL** — `POST https://cast.example.com/play` with Headers `Authorization: Bearer <CAST_TOKEN>` and `Content-Type: application/json`, JSON body:
   - `url` → `Shortcut Input`
   - `target` → `Chosen Item`

---

## API Reference

All endpoints except `GET /healthz` and `GET /media/{mid}/{name}` require `Authorization: Bearer <CAST_TOKEN>` (or an active admin dashboard session cookie).

| Method & Path | Description |
| --- | --- |
| `GET /healthz` | Unauthenticated health check (`version`, `backend`, `ha_connected`, `targets_count`). |
| `GET /tvs` or `GET /targets` | Returns live targets (`targets` objects + `names` array for iOS Shortcuts). Pass `?refresh=true` to force mDNS refresh. |
| `POST /play` | Resolves `url`, buffers/remuxes if needed, and starts playback on `target` (matched by entity ID, friendly name, or slug). Supports `"dry_run": true` and `"quality": "best"|"1080p"|"720p"`. |
| `POST /stop` | Stops any local `ffmpeg` buffer for `target` and stops playback on the TV. |
| `GET /api/status` | Returns backend mode, Home Assistant auth status, Chromecast status, and active local streams. |
| `GET /` | Dark-mode admin dashboard for Home Assistant OAuth2 sign-in, target inspection, and quick testing. |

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
| `CAST_LIVE_PREFILL_SEGMENTS` | `6` | Number of HLS segments to buffer locally before starting TV playback. |

---

## Development

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

## License

[MIT](LICENSE)
