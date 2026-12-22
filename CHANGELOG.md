# Changelog

All notable changes to cast are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Releases are cut with `tools/release X.Y.Z`, which bumps the version, commits `Version X.Y.Z` and tags `vX.Y.Z`. Pushing the tag publishes `ghcr.io/helv-io/cast` and creates the GitHub Release with generated notes.

## [Unreleased]

## [1.0.9] - 2026-12-22

### Added

- **Live logs** tab in the web UI, next to Dashboard: live application, request, and ffmpeg log lines with America/New_York timestamps, level filters, a logger filter, text search, pause and resume, auto-scroll, clear view, and copy or download of the visible lines. The last 2,000 lines are kept in memory, and secrets such as tokens, passwords, and sign-in codes are redacted

### Changed

- The Docker image uses Python 3.15, and CI uses current checkout and setup-python actions

## [1.0.8] - 2026-12-21

### Added

- Android share flow: cast is an installable web app named **Cast to TV** with a Web Share Target. Sharing a link from Android opens a page that lists the displays from `GET /tvs` and casts the shared link to the one you tap with `POST /play`, using the dashboard sign-in

## [1.0.7] - 2026-12-21

### Added

- Automatic per-display live buffer: cast watches each display's player state during live playback and, when it keeps switching between playing and buffering, raises that display's own live buffer by 2 seconds at a time, up to 30 seconds, for its next cast. The global Live buffer slider is not changed, and the dashboard shows each display's automatic value

## [1.0.6] - 2026-12-21

### Added

- GitHub Actions publishes the image to `ghcr.io/helv-io/cast` on every version tag, with the `vX.Y.Z`, `X.Y.Z`, `latest` and commit tags, and creates the GitHub Release
- `tools/release` and `tools/release-version` cut releases and check that the version files match the tag
- This changelog

### Changed

- `docker-compose.yml` and the README run the published image `ghcr.io/helv-io/cast:latest` instead of a local build
- `docker-compose.yml` mounts a 1 GB `tmpfs` at `/tmp/cast-media`, so HLS buffer segments stay in RAM

### Fixed

- The mobile lists no longer show a double border at the bottom, and iOS no longer turns stream titles into phone number links
- A replaced live stream keeps its old segments for 90 seconds, so a Chromecast still reading them during a handoff no longer gets 404s

## [1.0.5] - 2026-12-21

### Added

- Per-display max resolution setting, with automatic step-down and learned caps
- The dashboard version links to GitHub and turns yellow when a newer version exists

### Fixed

- Resolution step-down waits for the full monitor window

## [1.0.4] - 2026-12-21

### Added

- Signed, shareable Cast to TV iOS Shortcut with import questions

### Fixed

- Mobile dashboard layout, and the live buffer slider styling

## [1.0.3] - 2026-12-21

### Added

- Live buffer slider

### Changed

- Live-edge playlists are paced

## [1.0.2] - 2026-12-21

### Fixed

- Multi-language videos prefer the original audio track

## [1.0.1] - 2026-12-21

### Changed

- Dashboard, login, README visuals and iOS Shortcut guide restyled in the skgate design language

### Fixed

- Live fMP4 buffer for ADTS AAC, and the stream fails fast when ffmpeg dies

## [1.0.0] - 2026-12-21

### Added

- Initial release: Home Assistant targets, OAuth2 sign-in, Chromecast fallback, local live HLS buffer and iOS Shortcut guide

[Unreleased]: https://github.com/helv-io/cast/compare/v1.0.8...HEAD
[1.0.8]: https://github.com/helv-io/cast/compare/v1.0.7...v1.0.8
[1.0.7]: https://github.com/helv-io/cast/compare/v1.0.6...v1.0.7
[1.0.6]: https://github.com/helv-io/cast/releases/tag/v1.0.6
[1.0.5]: https://github.com/helv-io/cast/compare/v1.0.5...v1.0.6
[1.0.4]: https://github.com/helv-io/cast/compare/v1.0.4...v1.0.5
[1.0.3]: https://github.com/helv-io/cast/compare/v1.0.3...v1.0.4
[1.0.2]: https://github.com/helv-io/cast/compare/v1.0.2...v1.0.3
[1.0.1]: https://github.com/helv-io/cast/compare/v1.0.1...v1.0.2
[1.0.0]: https://github.com/helv-io/cast/releases/tag/v1.0.0
