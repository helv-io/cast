"""Minimal dark-mode admin dashboard HTML."""

from __future__ import annotations

import html
from typing import Any


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def render_login_page(error: str = "", version: str = "1.0.0") -> str:
    err_html = f'<div class="alert alert-error">{_esc(error)}</div>' if error else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cast Admin</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 24px;
    background: #0b0d12; color: #e6eaf2;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
  }}
  .card {{
    width: 100%; max-width: 400px; background: #131722; border: 1px solid #23293a;
    border-radius: 14px; padding: 28px;
  }}
  h1 {{ margin: 0 0 6px; font-size: 20px; font-weight: 650; }}
  p {{ margin: 0 0 20px; color: #94a0b8; font-size: 14px; line-height: 1.5; }}
  label {{ display: block; font-size: 13px; color: #b8c2d6; margin-bottom: 8px; }}
  input {{
    width: 100%; padding: 11px 13px; border-radius: 9px; border: 1px solid #2c344a;
    background: #0d1018; color: #f2f5fa; font-size: 14px; outline: none;
  }}
  input:focus {{ border-color: #4f8cff; }}
  button {{
    margin-top: 16px; width: 100%; padding: 11px 14px; border: 0; border-radius: 9px;
    background: #3b82f6; color: #fff; font-size: 14px; font-weight: 600; cursor: pointer;
  }}
  button:hover {{ background: #2563eb; }}
  .alert-error {{
    margin-bottom: 16px; padding: 10px 12px; border-radius: 8px; font-size: 13px;
    background: rgba(239, 68, 68, 0.14); border: 1px solid rgba(239, 68, 68, 0.35); color: #fca5a5;
  }}
  .meta {{ margin-top: 18px; font-size: 12px; color: #64748b; text-align: center; }}
</style>
</head>
<body>
  <div class="card">
    <h1>Cast</h1>
    <p>Enter your <code>CAST_TOKEN</code> to manage Home Assistant login, targets, and active streams.</p>
    {err_html}
    <form method="post" action="/admin/login">
      <label for="token">API Token</label>
      <input id="token" name="token" type="password" autocomplete="current-password" required autofocus>
      <button type="submit">Sign in</button>
    </form>
    <div class="meta">v{_esc(version)}</div>
  </div>
</body>
</html>"""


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
) -> str:
    notice_map = {
        "ha_connected": ("Connected to Home Assistant via OAuth2.", "ok"),
        "ha_disconnected": ("Signed out of Home Assistant OAuth.", "ok"),
        "ha_oauth_error": ("Home Assistant sign-in failed. Check HA URL and try again.", "error"),
    }
    notice_html = ""
    if notice in notice_map:
        msg, kind = notice_map[notice]
        notice_html = f'<div class="alert alert-{kind}">{_esc(msg)}</div>'

    auth_mode = ha_status.get("auth_mode", "unauthenticated")
    ha_url = ha_status.get("ha_url") or ""
    auth_badge = {
        "oauth": '<span class="pill pill-ok">OAuth2 connected</span>',
        "token": '<span class="pill pill-ok">Long-Lived Token</span>',
        "unauthenticated": '<span class="pill pill-muted">Not connected</span>',
    }.get(auth_mode, '<span class="pill pill-muted">Unknown</span>')

    disconnect_btn = (
        '<form method="post" action="/auth/logout" style="display:inline">'
        '<button type="submit" class="btn btn-secondary">Disconnect OAuth</button>'
        "</form>"
        if auth_mode == "oauth"
        else ""
    )

    if targets_error:
        targets_html = f'<div class="alert alert-error">{_esc(targets_error)}</div>'
    elif not targets:
        targets_html = '<p class="muted">No targets found yet. Connect Home Assistant or configure Chromecast targets.</p>'
    else:
        rows = []
        for t in targets:
            state = str(t.get("state") or "unknown")
            pill_cls = "pill-ok" if state in ("playing", "idle", "on") else "pill-muted"
            rows.append(
                f"<tr>"
                f"<td><strong>{_esc(t['name'])}</strong></td>"
                f"<td><code>{_esc(t['id'])}</code></td>"
                f'<td><span class="pill {pill_cls}">{_esc(state)}</span></td>'
                f'<td class="right"><button type="button" class="btn btn-sm btn-secondary" '
                f'onclick="stopTarget(&#39;{_esc(t['id'])}&#39;)">Stop</button></td>'
                f"</tr>"
            )
        targets_html = (
            "<table><thead><tr><th>Name</th><th>ID</th><th>State</th><th></th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
        )

    target_options = "".join(
        f'<option value="{_esc(t["name"])}">{_esc(t["name"])} ({_esc(t["state"])})</option>'
        for t in targets
    )

    if not active_jobs:
        jobs_html = '<p class="muted">No active local HLS buffers or remuxes.</p>'
    else:
        jrows = []
        for j in active_jobs:
            status_lbl = "Running" if j.get("running") else "Stopped"
            jrows.append(
                f"<tr>"
                f"<td>{_esc(j.get('target_name'))}</td>"
                f"<td>{_esc(j.get('title') or 'Stream')}</td>"
                f"<td><code>{_esc(j.get('mode'))}</code></td>"
                f'<td><span class="pill {'pill-ok' if j.get('running') else 'pill-muted'}">{status_lbl}</span></td>'
                f"</tr>"
            )
        jobs_html = (
            "<table><thead><tr><th>Target</th><th>Title</th><th>Mode</th><th>Status</th></tr></thead>"
            f"<tbody>{''.join(jrows)}</tbody></table>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Cast Dashboard</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 28px 20px 56px; background: #0b0d12; color: #e6eaf2;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", Roboto, sans-serif;
  }}
  .wrap {{ max-width: 880px; margin: 0 auto; display: grid; gap: 18px; }}
  header {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; }}
  h1 {{ margin: 0; font-size: 22px; font-weight: 650; }}
  h2 {{ margin: 0 0 12px; font-size: 16px; font-weight: 600; }}
  .card {{
    background: #131722; border: 1px solid #23293a; border-radius: 14px; padding: 20px 22px;
  }}
  .row {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
  .muted {{ color: #94a0b8; font-size: 14px; margin: 0; }}
  code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12.5px; color: #cbd5e1; }}
  .pill {{
    display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 12px; font-weight: 600;
  }}
  .pill-ok {{ background: rgba(34, 197, 94, 0.16); color: #86efac; }}
  .pill-muted {{ background: rgba(148, 163, 184, 0.15); color: #cbd5e1; }}
  .btn {{
    padding: 9px 14px; border: 0; border-radius: 9px; background: #3b82f6; color: #fff;
    font-size: 13.5px; font-weight: 600; cursor: pointer; text-decoration: none; display: inline-block;
  }}
  .btn:hover {{ background: #2563eb; }}
  .btn-secondary {{ background: #232a3b; color: #e2e8f0; }}
  .btn-secondary:hover {{ background: #2f384e; }}
  .btn-sm {{ padding: 6px 10px; font-size: 12px; }}
  input, select {{
    padding: 9px 12px; border-radius: 9px; border: 1px solid #2c344a;
    background: #0d1018; color: #f2f5fa; font-size: 13.5px; outline: none;
  }}
  input:focus, select:focus {{ border-color: #4f8cff; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 14px; }}
  th, td {{ text-align: left; padding: 10px 8px; border-bottom: 1px solid #1f2535; }}
  th {{ color: #94a0b8; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; }}
  tr:last-child td {{ border-bottom: 0; }}
  .right {{ text-align: right; }}
  .alert {{ padding: 11px 14px; border-radius: 10px; font-size: 13.5px; }}
  .alert-ok {{ background: rgba(34, 197, 94, 0.14); border: 1px solid rgba(34, 197, 94, 0.35); color: #86efac; }}
  .alert-error {{ background: rgba(239, 68, 68, 0.14); border: 1px solid rgba(239, 68, 68, 0.35); color: #fca5a5; }}
  #cast-result {{ margin-top: 10px; font-size: 13px; color: #94a0b8; }}
</style>
</head>
<body>
  <div class="wrap">
    <header>
      <div class="row">
        <h1>Cast</h1>
        <span class="pill pill-ok">v{_esc(version)}</span>
        <span class="pill pill-muted">Backend: {_esc(active_backend)} (mode: {_esc(configured_backend)})</span>
      </div>
      <form method="post" action="/admin/logout">
        <button type="submit" class="btn btn-secondary">Sign out</button>
      </form>
    </header>

    {notice_html}

    <section class="card">
      <div class="row" style="justify-content:space-between; margin-bottom:12px;">
        <h2 style="margin:0;">Home Assistant</h2>
        {auth_badge}
      </div>
      <form method="get" action="/auth/login" class="row">
        <input name="ha_url" type="url" placeholder="http://homeassistant.local:8123" value="{_esc(ha_url)}" style="flex:1; min-width:240px;" required>
        <button type="submit" class="btn">Sign in with Home Assistant</button>
        {disconnect_btn}
      </form>
      <p class="muted" style="margin-top:10px;">
        Target label: <code>{_esc(ha_status.get("target_label") or "all PLAY_MEDIA entities")}</code> &middot;
        Chromecast fallback: <code>mDNS={"on" if chromecast_status.get("mdns_enabled") else "off"}, static={chromecast_status.get("static_targets", 0)}</code>
      </p>
    </section>

    <section class="card">
      <h2>Discovered Targets ({len(targets)})</h2>
      {targets_html}
    </section>

    <section class="card">
      <h2>Quick Cast</h2>
      <form id="cast-form" class="row">
        <input id="cast-url" type="url" placeholder="https://..." style="flex:2; min-width:240px;" required>
        <select id="cast-target" style="flex:1; min-width:160px;">{target_options}</select>
        <select id="cast-quality">
          <option value="best">Best</option>
          <option value="1080p">1080p</option>
          <option value="720p">720p</option>
        </select>
        <button type="submit" class="btn">Cast</button>
      </form>
      <div id="cast-result"></div>
    </section>

    <section class="card">
      <h2>Active Streams</h2>
      {jobs_html}
    </section>
  </div>

<script>
async function stopTarget(id) {{
  const res = await fetch('/stop', {{
    method: 'POST',
    headers: {{ 'Content-Type': 'application/json' }},
    body: JSON.stringify({{ target: id }})
  }});
  if (res.ok) location.reload();
}}
document.getElementById('cast-form').addEventListener('submit', async (e) => {{
  e.preventDefault();
  const out = document.getElementById('cast-result');
  out.textContent = 'Resolving stream and starting cast...';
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
  out.textContent = res.ok
    ? ('Playing ' + (data.title || 'stream') + ' (' + (data.resolution || 'auto') + ') on ' + data.target_name + '.')
    : ('Error: ' + (data.message || res.status));
}});
</script>
</body>
</html>"""
