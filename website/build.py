"""The documentation as a website, in English and Chinese, made by Zensical from README.md and docs/.

    uv run --no-project website/build.py              # writes website/site; open index.html
    uv run --no-project website/build.py --serve      # shows it at http://localhost:8000
    uv run --no-project website/build.py --stale      # names the Chinese pages that lag behind the English ones
    uv run --no-project website/build.py --current docs/zh/reference.md    # it says what the English page says now

The English pages are the source. docs/zh/ has a page of the same name for each, and its first line says which
state of the English one it translates. A page that is not there yet is shown in English.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS, CHINESE = ROOT / "docs", ROOT / "docs" / "zh"
SITE, WORK = ROOT / "website" / "site", ROOT / ".cache" / "website"
REPOSITORY = "https://github.com/RealtimeAgents/tide"
ZENSICAL = "zensical==0.1.8"
STAMP = re.compile(r"<!-- translated from ([0-9a-f]{12}) -->\n")
LINK = re.compile(r"\]\(([^)\s#]+)(#[^)\s]*)?\)")
IMAGE = re.compile(r'(src|srcset|poster)="[^":]*?images/([^"]+)"')
# GitHub plays no film in a page, so there its cover leads to it. The site plays it.
FILM = re.compile(r'<a href="([^"]+\.mp4)"><img src="([^"]+)" alt="([^"]*)" width="(\d+)"></a>')
# On GitHub a picture goes by the reader's system, on the site by the button for dark and light.
PICTURE = re.compile(
    r'<picture>\s*<source [^>]*srcset="([^"]+)">\s*<img src="([^"]+)"([^>]*)>\s*</picture>'
)
# The front page's way to the other language, which the site has a button for.
OTHER_LANGUAGE = re.compile(r" ·\n  <a href=\"\S+README\.md\">(?:简体中文|English)</a>")


def pages() -> dict[Path, Path]:
    """Each English page, with the place of its Chinese one."""
    found = {ROOT / "README.md": CHINESE / "README.md"}
    for page in sorted(DOCS.rglob("*.md")):
        if CHINESE not in page.parents:
            found[page] = CHINESE / page.relative_to(DOCS)
    return found


def state(page: Path) -> str:
    return hashlib.sha256(page.read_bytes()).hexdigest()[:12]


def stale() -> list[str]:
    """The Chinese pages that are not there, or translate an earlier state of the English one."""
    found = []
    for english, chinese in pages().items():
        name = chinese.relative_to(ROOT).as_posix()
        if not chinese.exists():
            found.append(f"{name}: is missing")
        elif not (stamp := STAMP.match(chinese.read_text())):
            found.append(f"{name}: its first line does not say what it translates")
        elif stamp[1] != state(english):
            found.append(f"{name}: {english.relative_to(ROOT).as_posix()} has changed since")
    return found


def mark_current(chinese: Path) -> None:
    english = next(page for page, its in pages().items() if its == chinese.resolve())
    text = STAMP.sub("", chinese.read_text(), count=1)
    chinese.write_text(f"<!-- translated from {state(english)} -->\n{text}")


def place(page: Path) -> str:
    """Where the site of its language has it. A folder's README is its first page."""
    if page == ROOT / "README.md":
        return "index.md"
    name = page.relative_to(CHINESE if CHINESE in page.parents else DOCS).as_posix()
    return re.sub(r"(^|/)README\.md$", r"\1index.md", name)


def for_the_site(page: Path) -> str:
    """Its text, with the links to what the site does not have leading to GitHub."""
    here = Path(place(page)).parent

    def link(match: re.Match) -> str:
        name, anchor = match[1], match[2] or ""
        if "://" in name or name.startswith("mailto:"):
            return match[0]
        target = (page.parent / name).resolve()
        if target.suffix == ".md" and (target == ROOT / "README.md" or DOCS in target.parents):
            up = "../" * len(here.parts)
            return f"]({up}{place(target)}{anchor})"
        kind = "tree" if target.is_dir() else "blob"
        return f"]({REPOSITORY}/{kind}/main/{target.relative_to(ROOT).as_posix()}{anchor})"

    text = OTHER_LANGUAGE.sub("", STAMP.sub("", page.read_text(), count=1), count=1)
    text = LINK.sub(link, text)
    text = FILM.sub(
        r'<video controls playsinline preload="none" width="\4" poster="\2" src="\1" aria-label="\3"></video>',
        text,
    )
    text = IMAGE.sub(lambda m: f'{m[1]}="{"../" * len(here.parts)}images/{m[2]}"', text)
    return PICTURE.sub(r'<img src="\2#only-light"\3><img src="\1#only-dark"\3>', text)


def build() -> None:
    shutil.rmtree(WORK, ignore_errors=True)
    shutil.rmtree(SITE, ignore_errors=True)
    for english, chinese in pages().items():
        for language, page in (("en", english), ("zh", chinese if chinese.exists() else english)):
            file = WORK / language / place(english)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(for_the_site(page))
    shutil.copytree(ROOT / "website" / "theme", WORK / "theme")
    for language in ("en", "zh"):  # the Chinese site lies in a folder of the English one
        settings = WORK / f"{language}.toml"
        shutil.copy(ROOT / "website" / f"{language}.toml", settings)
        shutil.copytree(DOCS / "images", WORK / language / "images")
        command = ["uvx", ZENSICAL, "build", "--strict", "-f", settings.name]
        subprocess.run(command, cwd=WORK, check=True)
    shutil.copytree(WORK / "site", SITE)
    # The edit button of a folder's first page.
    for folder, source in (("", "README.md"), ("zh", "docs/zh/README.md")):
        for page, name in (("", source), ("benchmarks", f"docs/{folder}/benchmarks/README.md")):
            file = SITE / folder / page / "index.html"
            edit = rf"{REPOSITORY}/edit/main/[\w/]*index\.md"
            file.write_text(
                re.sub(
                    edit, f"{REPOSITORY}/edit/main/{name}".replace("//b", "/b"), file.read_text()
                )
            )


def main() -> None:
    options = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    options.add_argument("--serve", action="store_true")
    options.add_argument("--stale", action="store_true")
    options.add_argument("--current", nargs="+", type=Path, metavar="PAGE")
    asked = options.parse_args()
    if asked.current:
        for page in asked.current:
            mark_current(page)
        return
    if asked.stale:
        found = stale()
        sys.exit("\n".join(found) if found else 0)
    build()
    if asked.serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=SITE)
        print("http://localhost:8000", flush=True)
        http.server.ThreadingHTTPServer(("127.0.0.1", 8000), handler).serve_forever()


if __name__ == "__main__":
    main()
