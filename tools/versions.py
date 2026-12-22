"""Version policy for the command line and release tooling. No GitHub writes."""

import re
from datetime import datetime
from pathlib import Path

NUMBER = r"(?:0|[1-9][0-9]*)"
VERSION = re.compile(
    rf"(?P<base>{NUMBER}\.{NUMBER}\.{NUMBER})"
    r"(?:-(?P<suffix>(?:alpha|beta|rc)\.[1-9][0-9]*|nightly\.(?P<date>[1-9][0-9]{7})\.[1-9][0-9]*))?"
)


def parse_version(text):
    match = VERSION.fullmatch(text)
    if not match or len(text) > 80:
        raise ValueError("Expected X.Y.Z with optional -alpha.N, -beta.N, -rc.N or -nightly.YYYYMMDD.N")
    if match["date"]:
        datetime.strptime(match["date"], "%Y%m%d")
    return match["base"], match["suffix"] or ""


def source_version(root):
    source = (Path(root) / "CMakeLists.txt").read_text(encoding="utf-8")
    match = re.search(r"^project\(Tifore\s+VERSION\s+(\S+)\s+LANGUAGES CXX\)", source, re.M)
    if not match or parse_version(match[1])[1]:
        raise ValueError("Cannot identify the base version in CMakeLists.txt")
    return match[1]


def verify_version(text, root):
    base, suffix = parse_version(text)
    if base != source_version(root):
        raise ValueError("Version differs from the checked-out project")
    return suffix
