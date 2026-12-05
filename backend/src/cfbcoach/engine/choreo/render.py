"""A snap's picture for checking by eye (``cfbcoach render-play``): an HTML page with the field
drawn sideways, every player's path (offense blue, defense red), the ball's track, the events,
and a slider that plays the frames."""

import html
import json
from typing import Any

SCALE = 9.0  # pixels a yard


def _xy(x: float, y: float) -> tuple[float, float]:
    """Field (x across, y along) to the picture: along runs left to right."""
    return (y + 10.0) * SCALE, (53.3 - x) * SCALE


def page(anim: dict[str, Any], play: dict[str, Any], title: str) -> str:
    w, h = 120 * SCALE, 53.3 * SCALE
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w:.0f} {h:.0f}" '
             f'width="{w:.0f}" height="{h:.0f}" style="background:#2e6b34">']
    for yl in range(0, 101, 5):
        x1, _ = _xy(0, yl)
        parts.append(f'<line x1="{x1}" y1="0" x2="{x1}" y2="{h}" stroke="#ffffff" '
                     f'stroke-opacity="{0.8 if yl % 10 == 0 else 0.35}" />')
    for hx in (23.58, 29.75):
        _, y1 = _xy(hx, 0)
        parts.append(f'<line x1="{_xy(0, 0)[0]}" y1="{y1}" x2="{_xy(0, 100)[0]}" y2="{y1}" '
                     'stroke="#fff" stroke-dasharray="2 7" stroke-opacity="0.6" />')
    for ez in (-10, 100):
        x1, _ = _xy(0, ez)
        parts.append(f'<rect x="{x1}" y="0" width="{10 * SCALE}" height="{h}" fill="#1d4d24" />')
    los = play.get("yardline", 0)
    lx, _ = _xy(0, los)
    parts.append(f'<line x1="{lx}" y1="0" x2="{lx}" y2="{h}" stroke="#3b82f6" stroke-width="2" />')
    frames = anim["frames"]
    for i in range(22):
        pts = " ".join("{:.1f},{:.1f}".format(*_xy(f[5 + 2 * i], f[6 + 2 * i])) for f in frames)
        color = "#93c5fd" if i < 11 else "#fca5a5"
        parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.4" '
                     'stroke-opacity="0.8" />')
        sx, sy = _xy(anim["pre"][2 * i], anim["pre"][2 * i + 1])
        ex, ey = _xy(frames[-1][5 + 2 * i], frames[-1][6 + 2 * i])
        parts.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="3" fill="{color}" />')
        parts.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="5" fill="none" stroke="{color}" />')
        parts.append(f'<text x="{ex + 6:.1f}" y="{ey + 3:.1f}" font-size="9" fill="#fff">'
                     f'{html.escape(anim["roles"][i])}</text>')
    ball = " ".join("{:.1f},{:.1f}".format(*_xy(f[1], f[2])) for f in frames)
    parts.append(f'<polyline points="{ball}" fill="none" stroke="#fbbf24" stroke-width="2" '
                 'stroke-dasharray="5 3" />')
    parts.append('<g id="now"></g></svg>')
    svg = "\n".join(parts)
    events = "".join(f"<li>{e['t']:.1f}s {html.escape(e['kind'])}"
                     f"{' — ' + html.escape(e['text']) if e.get('text') else ''}</li>"
                     for e in anim["events"])
    tags = html.escape(", ".join(play.get("tags", [])))
    data = json.dumps({"frames": frames, "roles": anim["roles"], "scale": SCALE})
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>body{{font:14px system-ui;background:#111;color:#eee;margin:16px}}
svg{{max-width:100%;height:auto}}</style></head><body>
<h2>{html.escape(title)}</h2><p>{html.escape(play.get("text", ""))}</p>
<p>{html.escape(json.dumps(play.get("call")))} · tags {tags}</p>
{svg}
<p><input id="t" type="range" min="0" max="{len(frames) - 1}" value="0" style="width:600px">
<span id="tl"></span></p><ol>{events}</ol>
<script>
const d = {data};
const s = d.scale, g = document.getElementById('now'), r = document.getElementById('t');
function xy(x, y) {{ return [(y + 10) * s, (53.3 - x) * s] }}
function draw() {{
  const f = d.frames[+r.value]; let out = '';
  for (let i = 0; i < 22; i++) {{
    const [px, py] = xy(f[5 + 2 * i], f[6 + 2 * i]);
    out += `<circle cx="${{px}}" cy="${{py}}" r="5" fill="${{i < 11 ? '#2563eb' : '#dc2626'}}"
      stroke="${{f[4] === i ? '#fbbf24' : '#fff'}}" stroke-width="2"/>`;
  }}
  const [bx, by] = xy(f[1], f[2]);
  out += `<circle cx="${{bx}}" cy="${{by - f[3] * 2}}" r="3.5" fill="#92400e" stroke="#fbbf24"/>`;
  g.innerHTML = out; document.getElementById('tl').textContent = f[0].toFixed(1) + ' s';
}}
r.oninput = draw; draw();
</script></body></html>"""
