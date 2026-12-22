"""Dark admin dashboard HTML in the skgate visual language: dark, thin lines, square corners."""

from __future__ import annotations

import html
import json
from typing import Any

LOGO_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" aria-hidden="true">'
    '<path d="M64,13L64,51C64,58.175 58.175,64 51,64L13,64C5.825,64 0,58.175 0,51L0,13C0,5.825 5.825,0 13,0L51,0C58.175,0 64,5.825 64,13Z" fill="#111318"/>'
    '<path d="M25 22.5v19l16.5-9.5z" fill="#ffd100"/>'
    '<path d="M45 20a17 17 0 0 1 0 24" fill="none" stroke="#ffffff" stroke-width="4.5"/>'
    '<path d="M19 20a17 17 0 0 0 0 24" fill="none" stroke="#ffffff" stroke-width="4.5"/>'
    "</svg>"
)

FAVICON_HREF = (
    "data:image/svg+xml,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
    "%3Cpath d='M64,13L64,51C64,58.175 58.175,64 51,64L13,64C5.825,64 0,58.175 0,51L0,13C0,5.825 5.825,0 13,0L51,0C58.175,0 64,5.825 64,13Z' fill='%23111318'/%3E"
    "%3Cpath d='M25 22.5v19l16.5-9.5z' fill='%23ffd100'/%3E"
    "%3Cpath d='M45 20a17 17 0 0 1 0 24' fill='none' stroke='%23ffffff' stroke-width='4.5'/%3E"
    "%3Cpath d='M19 20a17 17 0 0 0 0 24' fill='none' stroke='%23ffffff' stroke-width='4.5'/%3E"
    "%3C/svg%3E"
)

CSS = """
:root{color-scheme:dark;--bg:#0e0f11;--panel:#121417;--hover:#171a1e;--fg:#d6d8db;--dim:#8b9097;--line:#2c3036;--line2:#22262b;
--acc:#7fb8ff;--bad:#ff8a80;--ok:#8fd694;--warn:#e6c07b;--well:#0c0d0f;--btn:#131518;--bad-bg:#211514;--press:#1b2c40;
--bad-line:#5a3532;--ok-line:#2f4a33;--warn-line:#57492f;
--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
--sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
*{box-sizing:border-box;border-radius:0}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 var(--sans)}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
code{font-family:var(--mono);font-size:13px;background:var(--well);border:1px solid var(--line);padding:1px 6px;white-space:nowrap}
:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
h2{font-size:13px;font-weight:600;margin:0;text-transform:uppercase;letter-spacing:.09em;color:var(--dim)}
p{margin:6px 0}

header{position:sticky;top:0;z-index:30;border-bottom:1px solid var(--line);display:flex;align-items:stretch;background:var(--panel)}
header .brand{display:flex;align-items:center;gap:8px;padding:9px 14px;border-right:1px solid var(--line);font-weight:700;letter-spacing:.04em}
header .brand svg{display:block;width:18px;height:18px}
header .here{padding:9px 14px;color:var(--fg);border-right:1px solid var(--line)}
header .right{margin-left:auto;display:flex;align-items:stretch}
header .brand,header .here,header .ver,header button{white-space:nowrap}
header .ver{align-self:center;padding:0 10px;font-size:12px;font-family:var(--mono);color:var(--dim)}
a.ver{text-decoration:none}
a.ver:hover{text-decoration:underline}
header .ver.ver-update,a.ver.ver-update{color:var(--warn)}
select.maxres{max-width:150px;font-size:12px;padding:4px 6px}
header form{display:flex;margin:0}
header form button{border:0;border-left:1px solid var(--line);height:100%;background:none}

main{max-width:1200px;margin:0 auto;padding:16px clamp(12px,2.5vw,32px) 40px}
main.solo{max-width:none;min-height:100vh;min-height:100dvh;display:flex;align-items:center;justify-content:center;padding:24px 16px}

.card{border:1px solid var(--line);background:var(--panel);padding:12px 14px;margin:0 0 12px}
.card>:first-child{margin-top:0}.card>:last-child{margin-bottom:0}
.card.flush{padding:0}
.card-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.card.flush .card-head{padding:12px 14px 0;margin-bottom:6px}
.muted{color:var(--dim)}
.small{font-size:13px}

.tablewrap{overflow-x:auto;max-width:100%}
.table{border-collapse:collapse;width:100%}
.table th,.table td{padding:8px 12px;text-align:left;vertical-align:middle;border-bottom:1px solid var(--line2);height:44px}
.table tr:last-child td{border-bottom:0}
.table thead th{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.08em;color:var(--dim);white-space:nowrap;background:var(--bg);border-bottom:1px solid var(--line);height:34px}
.table tbody tr:hover td{background:var(--hover)}
.table td.actions-cell,.table th.actions-th{text-align:right;width:1%}
.table td.id{font-family:var(--mono);font-size:13px;color:var(--dim)}
.table td.name{font-weight:600}
.empty{color:var(--dim);text-align:center;padding:18px 12px}

button,input[type=submit]{font:inherit;font-size:14px;color:var(--fg);background:var(--btn);border:1px solid var(--line);padding:3px 10px;line-height:20px;cursor:pointer;white-space:nowrap}
button:hover{border-color:var(--acc);color:var(--acc);background:var(--hover)}
button.accent{color:var(--acc);border-color:var(--acc);background:#14202e}
button.accent:hover{background:var(--press);color:#fff}
button.small{padding:1px 8px;font-size:12px}
button.fill{background:var(--acc);border-color:var(--acc);color:#0b1117;font-weight:600;padding:5px 16px;font-size:13px}
button.fill:hover{background:#a6cdff;color:#0b1117}

input,select{font:inherit;color:var(--fg);background:var(--well);border:1px solid var(--line);padding:5px 8px;min-width:0}
input:focus,select:focus{border-color:var(--acc);outline:none}
input:focus-visible,select:focus-visible{outline:2px solid var(--acc);outline-offset:0}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.row>input,.row>select{flex:1 1 160px}

.pill{display:inline-flex;align-items:center;gap:6px;padding:1px 9px;border:1px solid var(--line);font-size:12px;line-height:20px;white-space:nowrap;color:var(--dim)}
.pill.ok{color:var(--ok);border-color:var(--ok-line)}
.pill.bad{color:var(--bad);border-color:var(--bad-line)}
.pill.warn{color:var(--warn);border-color:var(--warn-line)}

.notice{border:1px solid var(--line);background:var(--panel);padding:8px 12px;margin:0 0 12px;font-size:14px}
.notice.ok{color:var(--ok);border-color:var(--ok-line)}
.notice.bad{color:var(--bad);border-color:var(--bad-line)}
#cast-result{margin-top:8px;font-size:13px;color:var(--dim);min-height:1.2em}
#cast-result.bad{color:var(--bad)}
#cast-result.ok{color:var(--ok)}
.buffer{display:flex;align-items:center;gap:10px;margin-top:10px;font-size:13px;color:var(--dim)}
.buffer label{white-space:nowrap}
.buffer output{font-family:var(--mono);color:var(--fg);min-width:3ch;text-align:right}

.login{width:min(420px,100%)}
.login .card{margin:0;padding:22px 22px 24px}
.brandmark{display:flex;align-items:center;gap:8px;margin:0 0 18px;padding-bottom:14px;border-bottom:1px solid var(--line2);font-weight:700;letter-spacing:.04em}
.brandmark svg{width:22px;height:22px;display:block}
.brandmark .ver{margin-left:auto;font-family:var(--mono);font-size:12px;font-weight:400;letter-spacing:0;color:var(--dim)}
.login label{display:block;font-size:13px;color:var(--dim);margin:0 0 6px}
.login input{width:100%;display:block}
.login .actions{margin-top:12px;display:flex;justify-content:flex-end}
@media (max-width:720px),(pointer:coarse){input,select{font-size:16px}}

/* Live buffer slider: flat skgate track and square thumb, 44px touch height */
.buffer input[type=range]{-webkit-appearance:none;appearance:none;flex:0 1 220px;width:220px;height:44px;margin:0;padding:0;border:0;background:transparent;cursor:pointer;--fill:27%}
.buffer input[type=range]::-webkit-slider-runnable-track{height:4px;border:1px solid var(--line);background:linear-gradient(to right,var(--acc) 0 var(--fill),var(--well) var(--fill) 100%)}
.buffer input[type=range]::-moz-range-track{height:4px;border:1px solid var(--line);background:var(--well)}
.buffer input[type=range]::-moz-range-progress{height:4px;background:var(--acc)}
.buffer input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;width:14px;height:22px;margin-top:-10px;border:1px solid var(--acc);background:var(--fg)}
.buffer input[type=range]::-moz-range-thumb{width:14px;height:22px;border:1px solid var(--acc);background:var(--fg);border-radius:0}
.buffer input[type=range]:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
.buffer output{min-width:4ch}

/* Phones: list tables become stacked rows, following skgate (title + status on line 1, details below). */
@media (max-width:720px){
  main{padding:10px 10px 32px}
  header{flex-wrap:nowrap;align-items:stretch;min-height:48px}
  header .brand{padding:9px 10px;border-right:0}
  header .here{padding:9px 10px;border-right:0;color:var(--dim);min-width:0;overflow:hidden;text-overflow:ellipsis}
  header .ver{padding:0 8px}
  header form button{padding:3px 10px}
  .tablewrap{overflow:visible}
  /* One outer frame per list: the card keeps its border, rows only divide from each other. */
  .table thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
  .table,.table tbody{display:block;width:100%}
  .table tbody tr{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;margin:0;padding:10px 12px;border:0;border-bottom:1px solid var(--line2);background:var(--panel)}
  .table tbody tr:last-child{border-bottom:0}
  .table tbody tr:hover td{background:none}
  .table td{display:flex;align-items:center;gap:8px;flex:1 1 100%;min-width:0;height:auto;padding:0;border:0;white-space:normal;overflow-wrap:anywhere;text-align:left}
  .table td.name{flex:1 1 0;order:-2;font-size:16px;line-height:1.3;color:#eef0f2}
  .table td.state,.table td.jobstate{flex:0 0 auto;order:-1;justify-content:flex-end}
  .table td.id{font-size:12px}
  .table td.actions-cell{flex:0 0 auto;justify-content:flex-start;margin-top:4px}
  .table td.empty{justify-content:center}
  .table .pill{white-space:nowrap}
  button,.act{min-height:44px}
  button.small{min-height:36px;padding:3px 14px}
  input:not([type=range]),select{min-height:44px}
  #cast-form{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px}
  #cast-form #cast-url,#cast-form #cast-target{grid-column:1/-1;width:100%}
  #cast-form #cast-quality{width:100%}
  #cast-form button{min-width:96px}
  .buffer{gap:12px;margin-top:12px}
  .buffer input[type=range]{flex:1 1 auto;width:auto;min-width:0}
  tr[data-pick]{cursor:pointer}
}

/* Share page (Android Cast to TV): one frame, display rows are the only buttons. */
.share{max-width:520px;margin:0 auto}
.share .link{font-family:var(--mono);font-size:13px;color:var(--dim);overflow-wrap:anywhere;margin:0 0 12px}
.share .list{border:1px solid var(--line);background:var(--panel)}
.share .pick{display:flex;align-items:center;justify-content:space-between;gap:10px;width:100%;min-height:52px;padding:8px 14px;border:0;border-bottom:1px solid var(--line2);background:var(--panel);text-align:left;font-size:16px;white-space:normal}
.share .pick:last-child{border-bottom:0}
.share .pick .name{font-weight:600;color:#eef0f2;overflow-wrap:anywhere}
.share .pick:disabled{cursor:default;opacity:.6}
.share .pick:disabled:hover{border-color:var(--line2);color:var(--fg);background:var(--panel)}
.share #share-result{margin-top:12px;font-size:14px;min-height:1.2em;color:var(--dim)}
.share #share-result.bad{color:var(--bad)}
.share #share-result.ok{color:var(--ok)}

/* Top level tabs */
header .tabs{display:flex;align-items:stretch}
header .tab{display:flex;align-items:center;padding:9px 14px;color:var(--dim);border-right:1px solid var(--line);white-space:nowrap;text-decoration:none}
header a.tab:hover{color:var(--acc);background:var(--hover);text-decoration:none}
header .tab.current{color:var(--fg);box-shadow:inset 0 -2px 0 var(--acc)}
main.wide{max-width:1600px}

/* Live logs */
.logs-title{margin:6px 0 8px}
.logtools .row+.row{margin-top:8px}
.loglevels{gap:6px}
.lvl-filter[aria-pressed=false]{color:var(--dim);opacity:.55;text-decoration:line-through}
.lvl-filter.lv-warning[aria-pressed=true]{color:var(--warn);border-color:var(--warn-line)}
.lvl-filter.lv-error[aria-pressed=true]{color:var(--bad);border-color:var(--bad-line)}
.lvl-filter.lv-debug[aria-pressed=true]{color:var(--fg)}
#log-autoscroll[aria-pressed=true]{color:var(--acc);border-color:var(--acc)}
.logview{height:calc(100vh - 330px);height:calc(100dvh - 330px);min-height:240px;overflow:auto;background:var(--well);font-family:var(--mono);font-size:12.5px;line-height:1.55}
.logline{display:grid;grid-template-columns:max-content max-content max-content minmax(0,1fr);gap:0 12px;padding:1px 12px;border-bottom:1px solid var(--line2)}
.logline:hover{background:var(--hover)}
.logline .ts{color:var(--dim);white-space:nowrap}
.logline .lvl{font-weight:600;min-width:7ch}
.logline .src{color:var(--acc);white-space:nowrap}
.logline .msg{white-space:pre-wrap;overflow-wrap:anywhere}
.logline.debug .lvl,.logline.debug .msg{color:var(--dim)}
.logline.warning .lvl{color:var(--warn)}
.logline.error .lvl,.logline.error .msg{color:var(--bad)}
@media (max-width:720px){
  header .tab{padding:9px 10px}
  header .brand span{display:none}
  .logview{height:calc(100dvh - 420px);min-height:220px;font-size:12px}
  .logline{display:block;padding:4px 10px}
  .logline .ts,.logline .lvl,.logline .src{display:inline}
  .logline .lvl{margin-left:8px;min-width:0}
  .logline .src{margin-left:8px;white-space:normal;overflow-wrap:anywhere}
  .logline .msg{display:block}
  .logactions button{flex:1 1 auto}
}
"""


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _head(title: str) -> str:
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="format-detection" content="telephone=no">'
        f"<title>{_esc(title)}</title>"
        f'<link rel="icon" href="{FAVICON_HREF}" type="image/svg+xml">'
        '<link rel="manifest" href="/manifest.webmanifest">'
        '<meta name="theme-color" content="#0e0f11">'
        f"<style>{CSS}</style></head>"
    )


def render_login_page(error: str = "", version: str = "1.0.0", next_path: str = "") -> str:
    err_html = f'<div class="notice bad">{_esc(error)}</div>' if error else ""
    next_html = f'<input type="hidden" name="next" value="{_esc(next_path)}">' if next_path else ""
    return f"""{_head("Sign in - cast")}
<body>
<main class="solo">
  <div class="login">
    <div class="card">
      <div class="brandmark">{LOGO_SVG}<span>cast</span><span class="ver">v{_esc(version)}</span></div>
      <p class="muted small">Enter your <code>CAST_TOKEN</code> to open the dashboard.</p>
      {err_html}
      <form method="post" action="/admin/login">
        {next_html}
        <label for="token">API token</label>
        <input id="token" name="token" type="password" autocomplete="current-password" required autofocus>
        <div class="actions"><button type="submit" class="accent">Sign in</button></div>
      </form>
    </div>
  </div>
</main>
</body>
</html>"""


def _state_pill(state: str) -> str:
    cls = {
        "playing": "ok",
        "idle": "",
        "on": "",
        "paused": "warn",
        "buffering": "warn",
        "off": "off",
        "standby": "off",
        "unavailable": "bad",
    }.get(state, "")
    return f'<span class="pill {cls}">{_esc(state)}</span>'


def _semver_tuple(value: str) -> tuple[int, ...]:
    parts = []
    for bit in (value or "").strip().lstrip("vV").split("."):
        num = ""
        for ch in bit:
            if ch.isdigit():
                num += ch
            else:
                break
        parts.append(int(num or 0))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts[:3])


def _semver_newer(remote: str, local: str) -> bool:
    return _semver_tuple(remote) > _semver_tuple(local)


def _buffer_cell(auto: int | None, global_seconds: int) -> str:
    """Show a target's automatic live buffer when it is above the global slider."""
    if auto and int(auto) > int(global_seconds):
        return f"{int(auto)}s <span class=\"muted small\">auto</span>"
    return f'<span class="muted">{int(global_seconds)}s</span>'


def _resolution_select(target_id: str, chosen: str, learned: str) -> str:
    auto_label = f"Auto ({learned})" if learned else "Auto (Max)"
    options = [
        ("auto", auto_label),
        ("2160p", "4K (2160p)"),
        ("1080p", "1080p"),
        ("720p", "720p"),
        ("480p", "480p"),
    ]
    opts = []
    for value, label in options:
        sel = " selected" if value == (chosen or "auto") else ""
        opts.append(f'<option value="{value}"{sel}>{_esc(label)}</option>')
    return (
        f'<select class="maxres" data-res="{_esc(target_id)}" aria-label="Max resolution" '
        f'onclick="event.stopPropagation()" onmousedown="event.stopPropagation()">'
        + "".join(opts)
        + "</select>"
    )


def render_dashboard_page(
    *,
    version: str,
    active_backend: str,
    configured_backend: str,
    ha_status: dict[str, Any],
    chromecast_status: dict[str, Any],
    targets: list[dict[str, Any]],
    targets_error: str,
    active_jobs: list[dict[str, Any]],
    notice: str = "",
    live_buffer_seconds: int = 8,
    target_max_resolution: dict[str, str] | None = None,
    learned_max_resolution: dict[str, str] | None = None,
    latest_version: str = "",
    target_live_buffer_seconds: dict[str, int] | None = None,
) -> str:
    auto_buf = target_live_buffer_seconds or {}
    chosen_res = target_max_resolution or {}
    learned_res = learned_max_resolution or {}
    ver_cls = ""
    ver_title = ""
    if latest_version and _semver_newer(latest_version, version):
        ver_cls = " ver-update"
        ver_title = f' title="Update available: v{_esc(latest_version)}"'

    notice_map = {
        "ha_connected": ("Connected to Home Assistant via OAuth2.", "ok"),
        "ha_disconnected": ("Signed out of Home Assistant OAuth.", "ok"),
        "ha_oauth_error": ("Home Assistant sign-in failed. Check the Home Assistant URL and try again.", "bad"),
    }
    notice_html = ""
    if notice in notice_map:
        msg, kind = notice_map[notice]
        notice_html = f'<div class="notice {kind}">{_esc(msg)}</div>'

    auth_mode = ha_status.get("auth_mode", "unauthenticated")
    ha_url = ha_status.get("ha_url") or ""
    auth_badge = {
        "oauth": '<span class="pill ok">oauth2 connected</span>',
        "token": '<span class="pill ok">long-lived token</span>',
        "unauthenticated": '<span class="pill">not connected</span>',
    }.get(auth_mode, '<span class="pill">unknown</span>')

    disconnect_btn = (
        '<form method="post" action="/auth/logout"><button type="submit">Disconnect</button></form>'
        if auth_mode == "oauth"
        else ""
    )
    signin_btn = (
        ""
        if auth_mode == "oauth"
        else '<button type="submit" class="accent">Sign in with Home Assistant</button>'
    )
    url_field = (
        f'<input name="ha_url" type="url" value="{_esc(ha_url)}" readonly>'
        if auth_mode == "oauth"
        else f'<input name="ha_url" type="url" placeholder="http://homeassistant.local:8123" value="{_esc(ha_url)}" required>'
    )

    if targets_error:
        targets_html = f'<div class="notice bad" style="margin:0 14px 12px">{_esc(targets_error)}</div>'
    elif not targets:
        targets_html = '<div class="empty">No targets yet. Connect Home Assistant or configure Chromecast targets.</div>'
    else:
        rows = []
        for t in targets:
            rows.append(
                f'<tr data-pick="{_esc(t["name"])}" title="Use {_esc(t["name"])} in Quick Cast">'
                f'<td class="name">{_esc(t["name"])}</td>'
                f'<td class="id">{_esc(t["id"])}</td>'
                f'<td class="state">{_state_pill(str(t.get("state") or "unknown"))}</td>'
                f'<td class="res-cell">{_resolution_select(t["id"], chosen_res.get(t["id"], "auto"), learned_res.get(t["id"], ""))}</td>'
                f'<td class="buf-cell">{_buffer_cell(auto_buf.get(t["id"]), live_buffer_seconds)}</td>'
                f'<td class="actions-cell"><button type="button" class="small" data-stop="{_esc(t["id"])}">Stop</button></td>'
                "</tr>"
            )
        targets_html = (
            '<div class="tablewrap"><table class="table"><thead><tr>'
            '<th>Name</th><th>ID</th><th>State</th><th>Max resolution</th><th>Live buffer</th><th class="actions-th"></th>'
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
        )

    target_options = "".join(
        f'<option value="{_esc(t["name"])}">{_esc(t["name"])}</option>' for t in targets
    )

    if not active_jobs:
        jobs_html = '<div class="empty">No active streams.</div>'
    else:
        jrows = []
        for j in active_jobs:
            running = bool(j.get("running"))
            jrows.append(
                "<tr>"
                f'<td class="name">{_esc(j.get("target_name"))}</td>'
                f'<td class="jobstate"><span class="pill {"ok" if running else ""}">{"running" if running else "stopped"}</span></td>'
                f'<td>{_esc(j.get("title") or "Stream")}</td>'
                f'<td class="id">{_esc(j.get("mode"))}</td>'
                "</tr>"
            )
        jobs_html = (
            '<div class="tablewrap"><table class="table"><thead><tr>'
            "<th>Target</th><th>Status</th><th>Title</th><th>Mode</th>"
            f"</tr></thead><tbody>{''.join(jrows)}</tbody></table></div>"
        )

    label = ha_status.get("target_label") or "all play_media entities"
    mdns = "on" if chromecast_status.get("mdns_enabled") else "off"
    static_n = chromecast_status.get("static_targets", 0)

    return f"""{_head("Dashboard - cast")}
<body>
<header>
  <span class="brand">{LOGO_SVG}cast</span>
  {_tabs("dashboard")}
  <div class="right">
    <a class="ver{ver_cls}" href="https://github.com/helv-io/cast" target="_blank" rel="noopener"{ver_title}>v{_esc(version)}</a>
    <form method="post" action="/admin/logout"><button type="submit">logout</button></form>
  </div>
</header>
<main>
  {notice_html}

  <h2 style="margin:6px 0 8px">Home Assistant</h2>
  <section class="card">
    <div class="card-head">
      <span class="muted small">Backend <code>{_esc(active_backend)}</code> &middot; mode <code>{_esc(configured_backend)}</code></span>
      {auth_badge}
    </div>
    <form method="get" action="/auth/login" class="row">
      {url_field}
      {signin_btn}
      {disconnect_btn}
    </form>
    <p class="muted small">Target label <code>{_esc(label)}</code> &middot; Chromecast fallback: mDNS {mdns}, static {static_n}</p>
  </section>

  <h2 style="margin:22px 0 8px">Discovered Targets ({len(targets)})</h2>
  <section class="card flush">{targets_html}</section>

  <h2 style="margin:22px 0 8px">Quick Cast</h2>
  <section class="card">
    <form id="cast-form" class="row">
      <input id="cast-url" type="url" placeholder="https://..." style="flex:2 1 260px" required>
      <select id="cast-target">{target_options}</select>
      <select id="cast-quality" style="flex:0 0 auto">
        <option value="best">Best</option>
        <option value="1080p">1080p</option>
        <option value="720p">720p</option>
      </select>
      <button type="submit" class="accent">Cast</button>
    </form>
    <div class="buffer">
      <label for="live-buffer">Live buffer</label>
      <input id="live-buffer" type="range" min="0" max="30" step="2" value="{int(live_buffer_seconds)}">
      <output id="live-buffer-value" for="live-buffer">{int(live_buffer_seconds)}s</output>
    </div>
    <p class="muted small">Applies to every display. When a display keeps switching between playing and buffering during a live stream, cast raises that display's own live buffer by 2s at a time, up to 30s, and uses it from its next cast. A display never uses less than this slider.</p>
    <div id="cast-result"></div>
  </section>

  <h2 style="margin:22px 0 8px">Active Streams</h2>
  <section class="card flush">{jobs_html}</section>
</main>

<script>
document.querySelectorAll('select[data-res]').forEach((sel) => {{
  sel.addEventListener('click', (e) => e.stopPropagation());
  sel.addEventListener('change', async (e) => {{
    e.stopPropagation();
    const payload = {{ target_max_resolution: {{}} }};
    payload.target_max_resolution[sel.dataset.res] = sel.value;
    await fetch('/settings', {{
      method: 'PATCH',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify(payload)
    }});
  }});
}});
document.querySelectorAll('[data-stop]').forEach((btn) => {{
  btn.addEventListener('click', async () => {{
    const res = await fetch('/stop', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ target: btn.dataset.stop }})
    }});
    if (res.ok) location.reload();
  }});
}});
document.querySelectorAll('tr[data-pick]').forEach((row) => {{
  row.addEventListener('click', (e) => {{
    if (e.target.closest('button, select')) return;
    const sel = document.getElementById('cast-target');
    sel.value = row.dataset.pick;
    document.getElementById('cast-url').focus({{ preventScroll: true }});
    document.getElementById('cast-form').scrollIntoView({{ block: 'center', behavior: 'smooth' }});
  }});
}});
const bufferSlider = document.getElementById('live-buffer');
const bufferValue = document.getElementById('live-buffer-value');
const fillSlider = () => {{
  const min = Number(bufferSlider.min), max = Number(bufferSlider.max);
  bufferSlider.style.setProperty('--fill', (100 * (Number(bufferSlider.value) - min) / (max - min)) + '%');
}};
fillSlider();
bufferSlider.addEventListener('input', () => {{ bufferValue.textContent = bufferSlider.value + 's'; fillSlider(); }});
bufferSlider.addEventListener('change', async () => {{
  await fetch('/settings', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ live_buffer_seconds: Number(bufferSlider.value) }})
  }});
}});
document.getElementById('cast-form').addEventListener('submit', async (e) => {{
  e.preventDefault();
  const out = document.getElementById('cast-result');
  out.className = '';
  out.textContent = 'Resolving stream...';
  const res = await fetch('/play', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{
      url: document.getElementById('cast-url').value,
      target: document.getElementById('cast-target').value,
      quality: document.getElementById('cast-quality').value
    }})
  }});
  const data = await res.json();
  out.className = res.ok ? 'ok' : 'bad';
  out.textContent = res.ok
    ? ('Playing ' + (data.title || 'stream') + ' (' + (data.resolution || 'auto') + ') on ' + data.target_name + '.')
    : ('Error: ' + (data.message || res.status));
}});
</script>
</body>
</html>"""


def render_share_page(*, version: str, url: str, error: str = "") -> str:
    """Android share target page: pick a display for the shared link, then POST /play."""
    if error:
        body = f'<div class="notice bad">{_esc(error)}</div>'
    else:
        body = (
            f'<p class="link">{_esc(url)}</p>'
            '<div class="list" id="share-list"><div class="empty">Loading displays...</div></div>'
        )
    return f"""{_head("Cast to TV")}
<body>
<header>
  <span class="brand">{LOGO_SVG}cast</span>
  <span class="here">Cast to TV</span>
  <div class="right"><span class="ver">v{_esc(version)}</span></div>
</header>
<main>
  <div class="share">
    {body}
    <div id="share-result" role="status"></div>
  </div>
</main>
<script>
const shareUrl = {json.dumps(url)};
const list = document.getElementById('share-list');
const out = document.getElementById('share-result');
const esc = (s) => String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c]));
const pillClass = (s) => ({{playing:'ok',paused:'warn',buffering:'warn',unavailable:'bad'}}[s] || '');
let busy = false;

function say(text, kind) {{
  out.className = kind || '';
  out.textContent = text;
}}

function renderTargets(targets) {{
  if (!targets.length) {{
    list.innerHTML = '<div class="empty">No displays found.</div>';
    return;
  }}
  list.innerHTML = targets.map((t) => {{
    const state = String(t.state || 'unknown');
    const off = state === 'unavailable';
    return '<button type="button" class="pick" data-id="' + esc(t.id) + '" data-name="' + esc(t.name) + '"' + (off ? ' disabled' : '') + '>'
      + '<span class="name">' + esc(t.name) + '</span>'
      + '<span class="pill ' + pillClass(state) + '">' + esc(state) + '</span></button>';
  }}).join('');
  list.querySelectorAll('.pick:not(:disabled)').forEach((btn) => btn.addEventListener('click', () => castTo(btn)));
}}

async function loadTargets() {{
  if (!list) return;
  try {{
    const res = await fetch('/tvs', {{ headers: {{ 'Accept': 'application/json' }} }});
    if (res.status === 401) {{ location.reload(); return; }}
    const data = await res.json();
    if (!res.ok) {{
      list.innerHTML = '<div class="empty">' + esc(data.message || ('Error ' + res.status)) + '</div>';
      return;
    }}
    renderTargets(data.targets || []);
  }} catch (e) {{
    list.innerHTML = '<div class="empty">Could not load displays.</div>';
  }}
}}

async function castTo(btn) {{
  if (busy) return;
  busy = true;
  const buttons = list.querySelectorAll('.pick');
  buttons.forEach((b) => {{ b.disabled = true; }});
  say('Casting to ' + btn.dataset.name + '...', '');
  try {{
    const res = await fetch('/play', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify({{ url: shareUrl, target: btn.dataset.id }})
    }});
    const data = await res.json().catch(() => ({{}}));
    if (res.ok) {{
      say('Playing ' + (data.title || 'stream') + ' on ' + (data.target_name || btn.dataset.name) + '.', 'ok');
    }} else {{
      say('Error: ' + (data.message || res.status), 'bad');
      busy = false;
      await loadTargets();
    }}
  }} catch (e) {{
    say('Error: could not reach the cast server.', 'bad');
    busy = false;
    buttons.forEach((b) => {{ b.disabled = false; }});
  }}
}}

loadTargets();
</script>
</body>
</html>"""


def _tabs(active: str) -> str:
    items = (("dashboard", "/", "Dashboard"), ("logs", "/logs", "Live logs"))
    out = []
    for key, href, label in items:
        if key == active:
            out.append(f'<span class="tab current" aria-current="page">{label}</span>')
        else:
            out.append(f'<a class="tab" href="{href}">{label}</a>')
    return '<nav class="tabs" aria-label="Sections">' + "".join(out) + "</nav>"


_LOGS_JS = r"""
(function () {
  var MAX = 2000;
  var entries = [];
  var lastSeq = 0;
  var paused = false;
  var pending = [];
  var clearedUpTo = 0;
  var autoScroll = true;
  var levels = {};
  var view = document.getElementById('log-view');
  var statusEl = document.getElementById('log-status');
  var countEl = document.getElementById('log-count');
  var searchEl = document.getElementById('log-search');
  var loggerEl = document.getElementById('log-logger');
  var pauseBtn = document.getElementById('log-pause');
  var scrollBtn = document.getElementById('log-autoscroll');
  var knownLoggers = [];
  var failures = 0;

  function levelClass(level) {
    if (level === 'ERROR' || level === 'CRITICAL') return 'error';
    if (level === 'WARNING') return 'warning';
    if (level === 'DEBUG') return 'debug';
    return 'info';
  }
  function levelKey(level) {
    if (level === 'CRITICAL') return 'ERROR';
    if (levels.hasOwnProperty(level)) return level;
    return 'INFO';
  }
  function esc(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function visible() {
    var q = searchEl.value.trim().toLowerCase();
    var lg = loggerEl.value;
    return entries.filter(function (e) {
      if (e.seq <= clearedUpTo) return false;
      if (!levels[levelKey(e.level)]) return false;
      if (lg && e.logger !== lg) return false;
      if (q && (e.message + ' ' + e.logger + ' ' + e.level).toLowerCase().indexOf(q) === -1) return false;
      return true;
    });
  }
  function lineText(e) {
    return e.time + '  ' + e.level.padEnd(7) + '  ' + e.logger + ': ' + e.message;
  }
  function render() {
    var rows = visible();
    if (!rows.length) {
      view.innerHTML = '<div class="empty">' + (entries.length ? 'No log lines match the filters.' : 'No log lines yet.') + '</div>';
    } else {
      view.innerHTML = rows.map(function (e) {
        return '<div class="logline ' + levelClass(e.level) + '">'
          + '<span class="ts">' + esc(e.time) + '</span>'
          + '<span class="lvl">' + esc(e.level) + '</span>'
          + '<span class="src">' + esc(e.logger) + '</span>'
          + '<span class="msg">' + esc(e.message) + '</span></div>';
      }).join('');
    }
    countEl.textContent = rows.length + ' of ' + entries.filter(function (e) { return e.seq > clearedUpTo; }).length + ' lines';
    if (autoScroll) view.scrollTop = view.scrollHeight;
  }
  function add(list) {
    if (!list.length) return;
    entries = entries.concat(list);
    if (entries.length > MAX) entries = entries.slice(entries.length - MAX);
  }
  function updateLoggers(names) {
    var changed = false;
    (names || []).forEach(function (n) { if (knownLoggers.indexOf(n) === -1) { knownLoggers.push(n); changed = true; } });
    if (!changed) return;
    knownLoggers.sort();
    var cur = loggerEl.value;
    loggerEl.innerHTML = '<option value="">All loggers</option>' + knownLoggers.map(function (n) {
      return '<option value="' + esc(n) + '">' + esc(n) + '</option>';
    }).join('');
    loggerEl.value = cur;
  }
  function setStatus(text, cls) {
    statusEl.textContent = text;
    statusEl.className = 'pill' + (cls ? ' ' + cls : '');
  }
  function poll() {
    var first = lastSeq === 0 && entries.length === 0;
    var url = '/api/logs?after=' + lastSeq + (first ? '' : '&wait=20');
    fetch(url, { credentials: 'same-origin', cache: 'no-store' }).then(function (res) {
      if (res.status === 401) { location.href = '/logs'; return null; }
      if (!res.ok) throw new Error('HTTP ' + res.status);
      return res.json();
    }).then(function (data) {
      if (!data) return;
      failures = 0;
      var list = data.entries || [];
      if (list.length) lastSeq = list[list.length - 1].seq;
      else if (data.last_seq > lastSeq && data.oldest_seq > lastSeq + 1) lastSeq = data.last_seq;
      if (paused) {
        pending = pending.concat(list);
        if (pending.length > MAX) pending = pending.slice(pending.length - MAX);
        setStatus('paused' + (pending.length ? ' (' + pending.length + ' new)' : ''), 'warn');
      } else {
        add(list);
        setStatus('live', 'ok');
      }
      updateLoggers(data.loggers);
      if (!paused) render();
      setTimeout(poll, 50);
    }).catch(function () {
      failures++;
      setStatus('reconnecting', 'bad');
      setTimeout(poll, Math.min(10000, 1000 * failures));
    });
  }

  document.querySelectorAll('.lvl-filter').forEach(function (btn) {
    levels[btn.dataset.level] = true;
    btn.setAttribute('aria-pressed', 'true');
    btn.addEventListener('click', function () {
      var on = !levels[btn.dataset.level];
      levels[btn.dataset.level] = on;
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
      render();
    });
  });
  searchEl.addEventListener('input', render);
  loggerEl.addEventListener('change', render);
  pauseBtn.addEventListener('click', function () {
    paused = !paused;
    pauseBtn.textContent = paused ? 'Resume' : 'Pause';
    if (!paused) {
      add(pending);
      pending = [];
      setStatus('live', 'ok');
      render();
    } else {
      setStatus('paused', 'warn');
    }
  });
  scrollBtn.addEventListener('click', function () {
    autoScroll = !autoScroll;
    scrollBtn.setAttribute('aria-pressed', autoScroll ? 'true' : 'false');
    if (autoScroll) view.scrollTop = view.scrollHeight;
  });
  view.addEventListener('scroll', function () {
    if (!autoScroll) return;
    if (view.scrollHeight - view.scrollTop - view.clientHeight > 48) {
      autoScroll = false;
      scrollBtn.setAttribute('aria-pressed', 'false');
    }
  });
  document.getElementById('log-clear').addEventListener('click', function () {
    clearedUpTo = entries.length ? entries[entries.length - 1].seq : lastSeq;
    if (pending.length) clearedUpTo = Math.max(clearedUpTo, pending[pending.length - 1].seq);
    render();
  });
  document.getElementById('log-copy').addEventListener('click', function () {
    var text = visible().map(lineText).join('\n');
    var btn = this;
    function done(ok) { btn.textContent = ok ? 'Copied' : 'Copy failed'; setTimeout(function () { btn.textContent = 'Copy'; }, 1500); }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
    } else {
      var ta = document.createElement('textarea');
      ta.value = text; document.body.appendChild(ta); ta.select();
      var ok = false; try { ok = document.execCommand('copy'); } catch (e) {}
      document.body.removeChild(ta); done(ok);
    }
  });
  document.getElementById('log-download').addEventListener('click', function () {
    var text = visible().map(lineText).join('\n') + '\n';
    var blob = new Blob([text], { type: 'text/plain' });
    var a = document.createElement('a');
    var stamp = new Date().toISOString().replace(/[:.]/g, '-');
    a.href = URL.createObjectURL(blob);
    a.download = 'cast-logs-' + stamp + '.txt';
    document.body.appendChild(a); a.click(); document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 1000);
  });
  scrollBtn.setAttribute('aria-pressed', 'true');
  poll();
})();
"""


def render_logs_page(*, version: str, latest_version: str = "") -> str:
    ver_cls = ""
    ver_title = ""
    if latest_version and _semver_newer(latest_version, version):
        ver_cls = " ver-update"
        ver_title = f' title="Update available: v{_esc(latest_version)}"'
    level_buttons = "".join(
        f'<button type="button" class="lvl-filter lv-{lvl.lower()}" data-level="{lvl}">{lvl.title() if lvl != "INFO" else "Info"}</button>'
        for lvl in ("DEBUG", "INFO", "WARNING", "ERROR")
    )
    return f"""{_head("Live logs - cast")}
<body class="logs-page">
<header>
  <span class="brand">{LOGO_SVG}cast</span>
  {_tabs("logs")}
  <div class="right">
    <a class="ver{ver_cls}" href="https://github.com/helv-io/cast" target="_blank" rel="noopener"{ver_title}>v{_esc(version)}</a>
    <form method="post" action="/admin/logout"><button type="submit">logout</button></form>
  </div>
</header>
<main class="wide">
  <div class="card-head logs-title">
    <h2>Live logs</h2>
    <span class="row"><span id="log-count" class="muted small"></span><span id="log-status" class="pill">connecting</span></span>
  </div>
  <section class="card logtools">
    <div class="row">
      <input id="log-search" type="search" placeholder="Search logs" aria-label="Search logs">
      <select id="log-logger" aria-label="Logger"><option value="">All loggers</option></select>
    </div>
    <div class="row loglevels" role="group" aria-label="Levels">{level_buttons}</div>
    <div class="row logactions">
      <button type="button" id="log-pause">Pause</button>
      <button type="button" id="log-autoscroll" aria-pressed="true">Auto-scroll</button>
      <button type="button" id="log-clear">Clear view</button>
      <button type="button" id="log-copy">Copy</button>
      <button type="button" id="log-download">Download</button>
    </div>
  </section>
  <section class="card flush">
    <div id="log-view" class="logview" role="log" aria-live="off"><div class="empty">Loading logs...</div></div>
  </section>
  <p class="muted small">Times are America/New_York (EST or EDT). The last 2,000 lines are kept in memory. Tokens, passwords, and sign-in codes are redacted.</p>
</main>
<script>{_LOGS_JS}</script>
</body>
</html>"""
