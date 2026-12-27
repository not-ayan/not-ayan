"""Render the profile dashboard from GitHub and public ListenBrainz history."""

import argparse
from base64 import b64encode
import json
import re
from html import escape
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
STATS = (
    ("stars", "Stars"),
    ("commits", "Commits"),
    ("prs", "Pull requests"),
    ("issues", "Issues"),
    ("contribs", "Repos contributed to (1y)"),
)
PALETTE = ("#193348", "#285d7a", "#398aab", "#64bdd2", "#abe9f4")
CALENDAR = "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM8 3v4m8-4v4M3 10h18M8 14h1m3 0h1m3 0h1M8 17h1m3 0h1"
CODE = "m7 6-6 6 6 6m10-12 6 6-6 6M14 3l-4 18"
ACTIVITY = "M2 12h5l3-9 4 18 3-9h5"
HEADPHONES = "M3 15v-3a9 9 0 0 1 18 0v3M3 15q0-2 2-2h3v8H5q-2 0-2-2zm18 0q0-2-2-2h-3v8h3q2 0 2-2z"
ICONS = (
    "M12 2 15 8.5 22 9.5 17 14.5 18 21 12 18 6 21 7 14.5 2 9.5 9 8.5Z",
    "M2 12h5m10 0h5m-5 0a5 5 0 1 1-10 0 5 5 0 0 1 10 0Z",
    "M5 8v8M8 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM8 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z"
    "M22 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM19 16V9a4 4 0 0 0-4-4h-3m3-3-3 3 3 3",
    "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 8v5m0 3v.1",
    "M4 19V5q0-2 2-2h14v14H6a2 2 0 0 0 0 4h14M8 7h7M8 11h4",
)


def widget(base, **params):
    request = Request(f"{base}?{urlencode(params)}", headers={"User-Agent": "Profile README"})
    with urlopen(request, timeout=15) as response:
        return ET.fromstring(response.read(1_000_000))


def text_nodes(svg, test_id):
    return [node.text.strip() for node in svg.iter(f"{{{SVG}}}text")
            if node.get("data-testid") == test_id and node.text]


def stats_panel(user):
    source = widget("https://github-readme-stats.vercel.app/api", username=user,
                    include_all_commits="true", count_private="true")
    rows = []
    for key, label in STATS:
        values = text_nodes(source, key)
        if not values:
            raise ValueError(f"Missing GitHub metric: {key}")
        rows.append((label, values[0]))
    return rows


def languages_panel(user):
    source = widget("https://github-readme-stats.vercel.app/api/top-langs", username=user,
                    layout="compact", langs_count=6)
    rows = []
    for entry in text_nodes(source, "lang-name"):
        name, percent = entry.rsplit(" ", 1)
        if not re.fullmatch(r"(?:100|\d{1,2})(?:\.\d+)?%", percent):
            raise ValueError("Invalid language percentage")
        rows.append((name, percent))
    if not rows or len(rows) > 6 or not any(float(percent[:-1]) for _, percent in rows):
        raise ValueError("Missing or invalid language breakdown")
    return rows


def listens_panel(user):
    url = f"https://api.listenbrainz.org/1/user/{quote(user, safe='')}/listens?count=2"
    request = Request(url, headers={"User-Agent": "AyanProfile/1.0 (https://github.com/not-ayan/not-ayan)"})
    with urlopen(request, timeout=15) as response:
        listens = json.load(response)["payload"]["listens"]
    tracks = []
    for listen in listens:
        metadata = listen["track_metadata"]
        tracks.append((metadata["track_name"], metadata["artist_name"], metadata.get("release_name") or ""))
    if not tracks:
        raise ValueError("Listening data missing")
    return tracks[:2]


def track_artwork(title, artist, album):
    def normalized(value):
        return " ".join(re.findall(r"\w+", value.casefold()))

    search = urlencode({"term": f"{title} {artist}", "entity": "song", "limit": 15})
    try:
        with urlopen(f"https://itunes.apple.com/search?{search}", timeout=8) as response:
            results = json.load(response)["results"]
        title_key = normalized(title)
        artist_key = normalized(artist)
        matches = []
        for item in results:
            name = normalized(item.get("trackName", ""))
            performers = normalized(item.get("artistName", ""))
            cover = item.get("artworkUrl100", "")
            url = urlsplit(cover)
            if (name == title_key or name.startswith(title_key + " from ")) and artist_key in performers:
                if url.scheme == "https" and url.hostname and url.hostname.endswith(".mzstatic.com"):
                    matches.append(item)
        if matches:
            match = next((item for item in matches if album and normalized(item.get("collectionName", "")).startswith(normalized(album))), matches[0])
            with urlopen(match["artworkUrl100"], timeout=8) as response:
                cover = response.read(150_001)
            if cover.startswith(b"\xff\xd8\xff") and len(cover) <= 150_000:
                return "data:image/jpeg;base64," + b64encode(cover).decode("ascii"), artist
    except (OSError, ValueError, KeyError):
        pass
    return "", artist


def label(x, y, value, kind="", align="start"):
    return f'<text x="{x}" y="{y}" class="{kind}" text-anchor="{align}">{escape(value)}</text>'


def icon(x, y, path, size=20):
    return (f'<path class="icon" d="{path}" '
            f'transform="translate({x} {y}) scale({size / 24:.4f})"/>')


def panel(x, y, width, height, title, body, symbol=None, heading_class="heading"):
    heading = label(56 if symbol else 24, 40, title, heading_class)
    if symbol:
        heading = icon(24, 22, symbol, 21) + heading
    return f"""<g transform="translate({x} {y})">
    <rect class="surface" x=".75" y=".75" width="{width - 1.5}" height="{height - 1.5}" rx="20"/>
    {heading}
    {''.join(body)}
  </g>"""


def profile_card(x, y, width, user):
    pin = "M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z"
    globe = "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM2 12h20M12 2C6 8 6 16 12 22C18 16 18 8 12 2Z"
    phone = "M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2ZM11 18h2"
    parts = [
        label(width - 24, 40, f"@{user}", "muted", "end"),
        label(24, 65, "Designer & developer", "body"),
        icon(width - 94, 51, pin, 16),
        label(width - 24, 65, "Assam", "muted", "end"),
        f'<path d="M24 82H{width - 24}" stroke="#b2cbdd" stroke-opacity=".18"/>',
    ]
    rows = (
        (CODE, "Languages", "TypeScript · JavaScript · Python"),
        (globe, "Web", "React · HTML · CSS"),
        (phone, "Mobile", "Android"),
    )
    for index, (symbol, key, value) in enumerate(rows):
        line = 107 + index * 25
        parts.append(icon(24, line - 14, symbol, 17))
        parts.append(label(50, line, key, "muted"))
        parts.append(label(150, line, value, "profile-value"))
    return panel(x, y, width, 180, "Ayan Biswas", parts, heading_class="profile-name")


def stat_card(x, y, width, rows):
    parts = []
    for index, ((name, value), path) in enumerate(zip(rows, ICONS)):
        line = 74 + index * 30
        parts.append(icon(24, line - 16, path))
        parts.append(label(56, line, name, "body"))
        parts.append(label(width - 24, line, value, "metric", "end"))
    return panel(x, y, width, 220, "GitHub activity", parts, ACTIVITY)


def language_card(x, y, width, rows):
    colors = ("#92e1ef", "#74abef", "#b6a1ef", "#efd18b", "#71d0b8", "#e7a6cf")
    total = sum(float(percent[:-1]) for _, percent in rows)
    if total <= 0 or len(rows) > len(colors):
        raise ValueError("Invalid language breakdown")
    bar_width = width - 48
    parts = [
        f'<clipPath id="bar"><rect x="24" y="62" width="{bar_width}" height="12" rx="6"/></clipPath>',
        '<g clip-path="url(#bar)">',
    ]
    left = 24
    for (_, percent), color in zip(rows, colors):
        segment = float(percent[:-1]) / total * bar_width
        parts.append(f'<rect x="{left:.2f}" y="62" width="{segment:.2f}" height="12" fill="{color}"/>')
        left += segment
    parts.append('</g>')
    gap = 24
    column = (bar_width - gap) / 2
    for index, (name, percent) in enumerate(rows):
        left = 24 + index // 3 * (column + gap)
        line = 112 + index % 3 * 37
        parts.append(f'<circle cx="{left + 5}" cy="{line - 6}" r="5" fill="{colors[index]}"/>')
        parts.append(label(left + 17, line, fit_lines(name, column - 78, 15, 1)[0], "language"))
        parts.append(label(left + column, line, percent, "share", "end"))
    return panel(x, y, width, 220, "Top languages", parts, CODE)


def fit_lines(value, width, size, limit=2):
    """Wrap by estimated glyph width so wide letters and non-Latin titles fit the card."""
    def measure(text):
        units = 0
        for char in text:
            if char in "ilItf jr.,:!'|":
                units += .31
            elif char in "saceopuvnxz":
                units += .54
            elif char in "WMwm@%&" or ord(char) > 0x2ff:
                units += 1
            else:
                units += .71 if char.isupper() else .58
        return units * size

    lines = []
    pending = " ".join(value.split())
    while pending and len(lines) < limit:
        if measure(pending) <= width:
            lines.append(pending)
            break
        last = len(lines) == limit - 1
        end = 1
        while end < len(pending) and measure(pending[:end + 1] + ("…" if last else "")) <= width:
            end += 1
        if not last:
            end = max(pending.rfind(" ", 0, end + 1), 0) or end
        lines.append(pending[:end].rstrip() + ("…" if last else ""))
        pending = pending[end:].lstrip()
    return lines or [""]


def listen_card(x, y, width, rows, artwork):
    title, _, _ = rows[0]
    cover, artist = artwork
    cx, cy = width - 74, 110
    text_width = width - 160
    title_lines = fit_lines(title, text_width, 25)
    artist_lines = fit_lines(artist, text_width, 15)
    # Keep the title and its credits centred together against the disc.
    top = cy - (len(title_lines) * 28 + len(artist_lines) * 19 + 7) / 2
    parts = [label(24, top + 22 + index * 28, line, "track")
             for index, line in enumerate(title_lines)]
    top += len(title_lines) * 28 + 7
    parts.extend(label(24, top + 15 + index * 19, line, "artist")
                 for index, line in enumerate(artist_lines))
    if cover:
        parts.append(f'<clipPath id="cover"><circle cx="{cx}" cy="{cy}" r="50"/></clipPath>'
                     f'<image x="{cx - 50}" y="{cy - 50}" width="100" height="100" href="{cover}" clip-path="url(#cover)"/>')
    else:
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="50" fill="#18394e"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="36" fill="none" stroke="#3d6480"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="16" fill="#83bbce"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="4" fill="#132c42"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="50" fill="none" stroke="#fff" stroke-opacity=".22"/>')
    if len(rows) > 1:
        previous, singer, _ = rows[1]
        text = fit_lines(f"{previous} · {singer}", width - 132, 14, 1)[0]
        parts.append(f'<path d="M24 176H{width - 24}" stroke="#b2cbdd" stroke-opacity=".18"/>')
        parts.append(label(24, 201, "Previous", "previous"))
        parts.append(label(101, 201, text, "previous-track"))
    return panel(x, y, width, 220, "Last played", parts, HEADPHONES, heading_class="music-label")


def snake_card(x, y, width, height, source, still):
    snake = ET.parse(source).getroot()
    style = snake.find(f"{{{SVG}}}style")
    if style is None or not style.text:
        raise ValueError("Snake artwork missing its animation")
    colors = {"cb": "transparent", "cs": "#eefbff", "ce": PALETTE[0]}
    colors.update({f"c{index}": color for index, color in enumerate(PALETTE)})
    theme = ";".join(f"--{name}:{color}" for name, color in colors.items())
    style.text = re.sub(r":root\{[^}]*\}", "", style.text, count=1)
    if still:
        style.text += ".c,.s,.u{animation:none!important}"
    # Fit the calendar's painted grid to the same inset as its heading. Leave
    # the outer lane visible so the snake can turn outside the grid.
    snake.attrib.update(x="24", y="58", width=str(width - 48), height=str(height - 74),
                        viewBox="0 -16 848 176", preserveAspectRatio="none",
                        overflow="visible", style=theme)
    return panel(x, y, width, height, "Contribution snake",
                 [ET.tostring(snake, encoding="unicode")], CALENDAR)


STYLES = """
    text {font-family:Aspekta,system-ui,sans-serif;font-weight:450;fill:#f3f9ff}
    .surface {fill:#071522;fill-opacity:.89;stroke:#badeff;stroke-opacity:.22;stroke-width:1.5}
    .icon {fill:none;stroke:#9edbf3;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
    .profile-name {font-size:22px;font-weight:600;letter-spacing:-.4px}
    .heading {font-size:20px;font-weight:600;letter-spacing:-.3px}
    .music-label {font-size:17px;font-weight:500;opacity:.76}
    .body {font-size:16px;fill:#e3effb}
    .profile-value {font-size:15px;fill:#e3effb}
    .muted,.artist {font-size:15px;fill:#aec4d9}
    .language {font-size:15px;fill:#dbe9f5}
    .metric,.share {font-weight:600;font-variant-numeric:tabular-nums}
    .metric {font-size:17px;fill:#c2ecff}
    .share {font-size:15px}
    .track {font-size:25px;font-weight:550;letter-spacing:-.5px}
    .previous,.previous-track {font-size:14px;fill:#a1bad1}
    .previous-track {fill:#d7e6f1}
"""


def music_panel(tracks, artwork, compact):
    layout = (16, 836, 432) if compact else (828, 448, 340)
    return MUSIC_START + listen_card(*layout, tracks, artwork) + MUSIC_END


MUSIC_START = "<!-- ListenBrainz -->"
MUSIC_END = "<!-- /ListenBrainz -->"


def refresh_music(output, tracks):
    # Replace just the marked group, keeping the existing snake and GitHub data
    # byte-for-byte identical across music checks.
    scenes = {}
    for size in ("", "-compact"):
        for motion in ("", "-still"):
            target = output / f"waterside{size}{motion}.svg"
            before, start, rest = target.read_text(encoding="utf-8").partition(MUSIC_START)
            current, end, after = rest.partition(MUSIC_END)
            if not start or not end:
                raise ValueError(f"Missing music panel in {target}. Run a full refresh first.")
            scenes[target] = (before, current, after, bool(size))

    # Reuse the existing cover to compare the rendered text before calling Apple.
    artist = tracks[0][1]
    for _, current, _, compact in scenes.values():
        image = ET.fromstring(current).find("image")
        cover = image.get("href", "") if image is not None else ""
        if music_panel(tracks, (cover, artist), compact) != MUSIC_START + current + MUSIC_END:
            break
    else:
        return

    artwork = track_artwork(*tracks[0])
    for target, (before, _, after, compact) in scenes.items():
        save_scene(target, before + music_panel(tracks, artwork, compact) + after)


def save_scene(target, scene):
    staged = target.with_suffix(".svg.tmp")
    staged.write_text(scene, encoding="utf-8", newline="\n")
    staged.replace(target)


def fetch_github_card(fetch, user, heading):
    try:
        return fetch(user)
    except (OSError, ValueError, ET.ParseError) as error:
        print(f"Warning: {heading} refresh failed ({error}). Using the published card.")
        return None


def published_card(scene, user, heading):
    tag = f"{{{SVG}}}text"
    if not any(node.text == f"@{user}" for node in scene.iter(tag)):
        raise ValueError(f"Published artwork does not belong to @{user}")
    for group in scene.findall(f"{{{SVG}}}g"):
        if any(node.text == heading and node.get("class") == "heading" for node in group.findall(tag)):
            return ET.tostring(group, encoding="unicode").strip()
    raise ValueError(f"Published artwork has no {heading} card")


def waterside(stats, languages, tracks, artwork, snake, user, backdrop, font, compact, still, target):
    if compact:
        width, height = 464, 1072
        profile_layout = (16, 16, 432)
        snake_layout = (16, 208, 432, 152)
        language_layout = (16, 372, 432)
        stats_layout = (16, 604, 432)
    else:
        width, height = 1200, 700
        profile_layout = (32, 32, 412)
        snake_layout = (32, 228, 780, 204)
        language_layout = (32, 448, 412)
        stats_layout = (460, 448, 352)

    previous = ET.parse(target).getroot() if stats is None or languages is None else None
    panels = (
        profile_card(*profile_layout, user),
        snake_card(*snake_layout, snake, still),
        language_card(*language_layout, languages) if languages is not None
        else published_card(previous, user, "Top languages"),
        stat_card(*stats_layout, stats) if stats is not None
        else published_card(previous, user, "GitHub activity"),
        music_panel(tracks, artwork, compact),
    )

    return f"""<svg xmlns="{SVG}" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">
  <title id="title">Ayan Biswas’s profile, GitHub activity, top languages and recent listens over ASCII water.</title>
  <style>{font}{STYLES}</style>
  <rect width="{width}" height="{height}" fill="#081625"/>
  <image width="{width}" height="{height}" preserveAspectRatio="xMidYMid slice" href="{backdrop}"/>
  <rect width="{width}" height="{height}" fill="#020d1b" fill-opacity=".18"/>
  {''.join(panels)}
</svg>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github", default="not-ayan")
    parser.add_argument("--listenbrainz", default="notayan")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--snake", type=Path)
    mode.add_argument("--music-only", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("assets"))
    parser.add_argument("--art", type=Path, default=Path("assets"))
    args = parser.parse_args()

    tracks = listens_panel(args.listenbrainz)
    if args.music_only:
        refresh_music(args.output, tracks)
        return

    stats = fetch_github_card(stats_panel, args.github, "GitHub activity")
    languages = fetch_github_card(languages_panel, args.github, "Top languages")
    artwork = track_artwork(*tracks[0])
    font_dir = args.art / "fonts"
    font_data = b64encode((font_dir / "AspektaVF.woff2").read_bytes()).decode("ascii")
    font = (font_dir / "font.css").read_text(encoding="utf-8").replace(
        "AspektaVF.woff2", f"data:font/woff2;base64,{font_data}")
    args.output.mkdir(parents=True, exist_ok=True)
    scenes = {}
    for still in (False, True):
        motion_suffix = "-still" if still else ""
        water = args.art / f"petal-water{motion_suffix}.webp"
        backdrop = "data:image/webp;base64," + b64encode(water.read_bytes()).decode("ascii")
        for compact in (False, True):
            size_suffix = "-compact" if compact else ""
            target = args.output / f"waterside{size_suffix}{motion_suffix}.svg"
            scenes[target] = waterside(stats, languages, tracks, artwork, args.snake, args.github,
                                       backdrop, font, compact, still, target)
    for target, scene in scenes.items():
        save_scene(target, scene)


if __name__ == "__main__":
    main()
