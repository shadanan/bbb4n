#!/usr/bin/env -S uv run --no-project --with streamlit streamlit run --server.headless true --browser.gatherUsageStats false
"""Imports a song from Ultimate Guitar into this repository. Run ./import_song.py"""

import html
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

import streamlit as st

REPO = Path(__file__).parent

# The chords markdown-it-music knows. It won't show a song with any others.
CHORD = re.compile(
    r"([A-G][#b]?|N\.C\.)"
    r"(maj(7|9|11|13|9#11|13#11|7b5|7#5)?"
    r"|m(7|9|9/6|11|13|6|add9|6add9|7add9|maj7|maj9|7b5|7#5)?"
    r"|5|6|6/9|7(/6|sus2|sus4|b5|#5|b9|#9|b5b9|b5#9|#5b9|b9#5|aug|aug5|aug9|dim5|dim9)?"
    r"|9(/6|b5|#5|aug5|dim5|sus|sus4)?|11(b9|dim9|aug)?"
    r"|13(#11|b9|b9b5|dim9|dim11)?|add[249]|aug|dim(5|7|11|13)?|sus(2|4|2sus4)?)?"
    r"(/[A-G][#b]?)?"
)
HEADING = re.compile(r"\[(?!ch\])([^\[\]]+)\](.*)|(\S.{0,30}):")
TAB_STAFF = re.compile(r"\|.*--|--.*\|")


@dataclass
class Song:
    name: str
    markdown: str


@st.cache_data(show_spinner="Getting the song…")
def fetch_song(url: str) -> Song:
    host = urlsplit(url).hostname or ""
    if not f".{host}".endswith(".ultimate-guitar.com"):
        raise ValueError("That isn't an Ultimate Guitar address.")
    request = Request(url, headers={"User-Agent": "import-song"})
    with urlopen(request, timeout=20) as response:
        page = response.read().decode()
    store = re.search(r'class="js-store" data-content="([^"]*)"', page)
    if not store:
        raise ValueError("There's no song on that page.")
    data = json.loads(html.unescape(store[1]))["store"]["page"]["data"]
    content = ((data.get("tab_view") or {}).get("wiki_tab") or {}).get("content")
    if not content:
        raise ValueError("That page has no chords as text. Try a Chords version.")

    tab = data["tab"]
    name = f"{tab['song_name']} - {tab['artist_name']}"
    videos = (tab.get("recording") or {}).get("video_urls") or []
    video = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", " ".join(videos))
    meta = data["tab_view"].get("meta") or {}
    capo = meta.get("capo") if isinstance(meta, dict) else None
    parts = [
        f"---\nyouTubeId: {video[1]}\n---" if video else "---\n---",
        f"# {name}",
        *([f"Capo on {capo}"] if capo else []),
        convert(content),
    ]
    return Song(name, "\n\n".join(parts) + "\n")


def convert(content: str) -> str:
    """Converts a song's text, leaving out any notes before it starts."""
    output: list[str] = []
    block: list[str] = []

    def finish_block():
        if block:
            output.append(convert_block(block))
            block.clear()

    for line in re.sub(r"\[/?tab\]", "", content).splitlines():
        line = line.rstrip()
        heading = HEADING.fullmatch(line)
        if heading:
            finish_block()
            title, rest = heading[1] or heading[3], (heading[2] or "").strip()
            has_chords = "[ch]" in rest
            output.append(f"## {title}{'' if has_chords or not rest else ' ' + rest}")
            if has_chords:
                block.append(rest)
        elif not line:
            finish_block()
        elif output or block or is_chords(line):
            block.append(line)
    finish_block()
    return "\n\n".join(output)


def convert_block(lines: list[str]) -> str:
    if any(TAB_STAFF.search(plain(line)) for line in lines):
        return "\n".join(["```", *map(plain, lines), "```"])
    phrases: list[list[str]] = []
    lyrics = 0
    for line in lines:
        if is_chords(line):
            phrases.append([f"c1: {convert_chords(plain(line))}"])
            lyrics = 0
        else:
            if not phrases:
                phrases.append([])
            lyrics += 1
            phrases[-1].append(f"l{lyrics}: {plain(line)}")
    return "\n\n".join("\n".join(phrase) for phrase in phrases)


def is_chords(line: str) -> bool:
    words = re.sub(r"\[ch\].*?\[/ch\]", " ", line).split()
    return line.count("[ch]") > 0 and line.count("[ch]") >= len(words)


def convert_chords(line: str) -> str:
    """Puts whatever isn't a chord in parentheses, keeping chords in place."""
    output = ""
    for token in re.finditer(r"\||[^\s|]+", line):
        text = token[0]
        if text != "|" and not CHORD.fullmatch(text):
            text = f"({text.strip('()') or '-'})"
        output = output.ljust(token.start())
        if output and not output.endswith(" "):
            output += " "
        output += text
    return output


def plain(line: str) -> str:
    return re.sub(r"\[/?ch\]", "", line)


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=REPO, capture_output=True, text=True, check=False
    )
    if result.returncode:
        raise RuntimeError(result.stderr or result.stdout)
    return result.stdout.strip()


def save(path: Path, markdown: str) -> str:
    """Commits and pushes a song. Returns its address in Music Markdown."""
    git("pull", "--quiet", "--rebase", "--autostash")
    path.write_text(markdown)
    git("add", "--", path.name)
    git("commit", "--quiet", "-m", f"Import {path.stem}", "--", path.name)
    git("push", "--quiet")
    repo = re.sub(r"^.*github\.com[:/]|\.git$", "", git("remote", "get-url", "origin"))
    branch = quote(git("branch", "--show-current"), safe="")
    return f"https://musicmd.app/repos/{repo}/viewer/{branch}/{quote(path.name)}"


def main():
    st.set_page_config(page_title="Import a song", page_icon="🎤")
    st.title("Import a song")
    url = st.text_input("Ultimate Guitar address").strip()
    if not url:
        return
    try:
        song = fetch_song(url)
    except (OSError, ValueError) as error:
        st.error(str(error))
        return

    name = re.sub(r'[<>:"/\\|?*]', "", st.text_input("Name", song.name)).strip()
    path = REPO / f"{name}.md"
    exists = path.exists()
    if exists:
        st.warning(f"{name} is already here. Saving replaces it.")
    saving = st.button("Replace" if exists else "Save", type="primary")
    result = st.container()
    markdown = st.text_area("Song", song.markdown, height=600)
    if saving:
        try:
            address = save(path, markdown)
        except RuntimeError as error:
            result.error(str(error))
        else:
            result.link_button("Open in Music Markdown", address)


if __name__ == "__main__":
    main()
