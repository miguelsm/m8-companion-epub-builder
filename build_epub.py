#!/usr/bin/env python3
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urldefrag

from bs4 import BeautifulSoup
from bs4.element import Tag


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source" / "cs.uwaterloo.ca" / "~plragde" / "flane" / "TM8C"
BUILD = ROOT / "build"
BOOK_HTML = BUILD / "book.html"
METADATA = BUILD / "metadata.yaml"
CSS = BUILD / "epub.css"
EPUB = ROOT / "The_M8_Companion.epub"
BASE_URL = "https://cs.uwaterloo.ca/~plragde/flane/TM8C/"
LARGE_PNG_THRESHOLD = 256 * 1024


def soup_for(path: Path) -> BeautifulSoup:
    return BeautifulSoup(path.read_text(encoding="utf-8"), "lxml")


def chapter_files(index_soup: BeautifulSoup) -> list[str]:
    seen: set[str] = set()
    files: list[str] = ["index.html"]
    for link in index_soup.select("a.toptoclink[href]"):
        href = urldefrag(link["href"])[0]
        if href.endswith(".html") and href not in seen:
            seen.add(href)
            files.append(href)
    return files


def first_heading_id(path: Path) -> str:
    soup = soup_for(path)
    main = soup.select_one("div.main")
    if not main:
        raise RuntimeError(f"{path} has no div.main")
    heading = main.find(["h2", "h3", "h4", "h5", "h6"])
    if not isinstance(heading, Tag):
        raise RuntimeError(f"{path} has no heading")
    anchor = heading.find("a", attrs={"name": True})
    if isinstance(anchor, Tag):
        return str(anchor["name"])
    return heading.get_text(" ", strip=True).lower().replace(" ", "-")


def retag_heading(tag: Tag, offset: int) -> None:
    level = int(tag.name[1])
    tag.name = f"h{max(1, min(6, level + offset))}"


def clean_content(
    path: Path,
    file_to_id: dict[str, str],
    source_files: set[str],
    optimized_images: dict[str, str],
) -> str:
    soup = soup_for(path)
    main = soup.select_one("div.main")
    if not main:
        raise RuntimeError(f"{path} has no div.main")

    for selector in [
        ".versionbox",
        ".navsettop",
        ".navsetbottom",
        ".button-group",
        "a.heading-anchor",
        "script",
    ]:
        for node in main.select(selector):
            node.decompose()

    is_index = path.name == "index.html"
    heading_offset = -1 if is_index else -2
    for heading in main.find_all(["h2", "h3", "h4", "h5", "h6"]):
        anchor = heading.find("a", attrs={"name": True})
        if isinstance(anchor, Tag):
            heading["id"] = str(anchor["name"])
            anchor.decompose()
        for tt in heading.find_all("tt"):
            tt.unwrap()
        retag_heading(heading, heading_offset)

    for link in main.find_all("a", href=True):
        href = str(link["href"])
        bare, frag = urldefrag(href)
        bare = unquote(bare)
        frag = unquote(frag)

        if bare in source_files:
            link["href"] = f"#{frag or file_to_id[bare]}"
        elif bare == "":
            link["href"] = f"#{frag}" if frag else href
        elif bare.startswith("audio/") or bare.startswith("bundles/"):
            link["href"] = f"{BASE_URL}{bare}"

    for audio in main.find_all("audio"):
        audio["controls"] = ""
        for source in audio.find_all("source", src=True):
            if str(source["src"]).lower().endswith(".wav"):
                source["type"] = "audio/wav"

    for image in main.find_all("img", src=True):
        src = str(image["src"])
        if src in optimized_images:
            image["src"] = optimized_images[src]

    section = soup.new_tag("section")
    section["data-source"] = path.name
    for child in list(main.contents):
        section.append(child.extract())
    return section.decode(formatter="html")


def write_support_files() -> None:
    METADATA.write_text(
        """---
title: The M8 Companion
author:
  - Prabhakar Ragde
  - Brian Simpson
language: en-US
rights: >-
  Source material copyright Prabhakar Ragde and Brian Simpson.
  Licensed under the Creative Commons Attribution-NonCommercial-ShareAlike
  4.0 International License:
  https://creativecommons.org/licenses/by-nc-sa/4.0/
source: https://cs.uwaterloo.ca/~plragde/flane/TM8C/
description: >-
  EPUB adaptation from the public HTML edition. The build removes web
  navigation chrome, rewrites links for EPUB navigation, and converts large
  PNG images to JPEG for file size.
---
""",
        encoding="utf-8",
    )
    CSS.write_text(
        """body {
  font-family: serif;
  line-height: 1.45;
}

img {
  display: block;
  height: auto;
  margin: 1em auto;
  max-width: 100%;
}

audio {
  display: block;
  margin: 1em 0;
  width: 100%;
}

.stt,
tt {
  font-family: monospace;
}
""",
        encoding="utf-8",
    )


def optimized_image_map(files: list[str]) -> dict[str, str]:
    images: dict[str, str] = {}
    for file in files:
        soup = soup_for(SOURCE / file)
        main = soup.select_one("div.main")
        if not main:
            continue
        for image in main.find_all("img", src=True):
            src = str(image["src"])
            path = SOURCE / src
            if (
                path.suffix.lower() == ".png"
                and path.is_file()
                and path.stat().st_size > LARGE_PNG_THRESHOLD
            ):
                images[src] = f"{path.stem}.jpg"
    return images


def write_optimized_images(images: dict[str, str]) -> None:
    if not images:
        return

    magick = shutil.which("magick")
    if not magick:
        raise RuntimeError("ImageMagick is required to optimize large PNG images")

    for src, dest in images.items():
        subprocess.run(
            [
                magick,
                str(SOURCE / src),
                "-auto-orient",
                "-strip",
                "-colorspace",
                "sRGB",
                "-resize",
                "1800x1800>",
                "-quality",
                "82",
                str(BUILD / dest),
            ],
            check=True,
        )


def build() -> None:
    if not (SOURCE / "index.html").is_file():
        raise RuntimeError("Source files are missing. Run ./fetch_source.sh first.")

    index_soup = soup_for(SOURCE / "index.html")
    files = chapter_files(index_soup)
    source_files = set(files)
    file_to_id = {name: first_heading_id(SOURCE / name) for name in files}
    optimized_images = optimized_image_map(files)

    if BUILD.exists():
        shutil.rmtree(BUILD)
    BUILD.mkdir()
    write_support_files()
    write_optimized_images(optimized_images)

    body = "\n".join(
        clean_content(SOURCE / name, file_to_id, source_files, optimized_images)
        for name in files
    )
    BOOK_HTML.write_text(
        f"""<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>The M8 Companion</title>
</head>
<body>
{body}
</body>
</html>
""",
        encoding="utf-8",
    )

    cmd = [
        "pandoc",
        str(BOOK_HTML),
        "--from=html",
        "--to=epub3",
        "--output",
        str(EPUB),
        "--metadata-file",
        str(METADATA),
        "--css",
        str(CSS),
        "--toc",
        "--toc-depth=3",
        "--split-level=1",
        "--resource-path",
        f"{SOURCE}:{BUILD}",
        "--embed-resources",
    ]
    subprocess.run(cmd, check=True)


if __name__ == "__main__":
    try:
        build()
    except RuntimeError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
