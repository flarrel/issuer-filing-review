"""Download and index selected pages from public annual filings."""

import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path
from urllib.request import urlopen

from pypdf import PdfReader


HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"
SOURCES = HERE / "sources.json"
UNIT = "IDR billion"
SCHEMA = """
CREATE TABLE filing (
    id TEXT PRIMARY KEY, filed TEXT NOT NULL, url TEXT NOT NULL, sha256 TEXT NOT NULL, accession TEXT NOT NULL
);
CREATE TABLE fact (
    filing_id TEXT REFERENCES filing(id), metric TEXT, year INTEGER, unit TEXT,
    value INTEGER NOT NULL, page INTEGER NOT NULL,
    PRIMARY KEY (filing_id, metric, year, unit)
);
CREATE VIRTUAL TABLE passage USING fts5(
    filing_id UNINDEXED, page UNINDEXED, body, tokenize='unicode61'
);
"""
NUMBER = re.compile(r"(?<!\S)\(?-?(?:\d{1,3}(?:,\d{3})+|\d+)\)?(?!\S)")


def sources():
    return json.loads(SOURCES.read_text())


def download(raw):
    raw.mkdir(parents=True, exist_ok=True)
    for filing in sources():
        destination = raw / f"{filing['id']}.pdf"
        if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() == filing["sha256"]:
            continue
        with urlopen(filing["url"], timeout=30) as response:
            data = response.read(15_000_001)
        if not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest() != filing["sha256"]:
            raise ValueError(f"Unexpected file for {filing['id']}")
        with tempfile.NamedTemporaryFile(dir=raw, delete=False) as staged:
            staged.write(data)
        os.replace(staged.name, destination)


def extract_row(text, label, columns):
    matches = []
    for line in text.splitlines():
        if match := re.match(r"^\s*" + re.escape(label) + r"\s{2,}", line, re.I):
            numbers = NUMBER.findall(line[match.end():])
            if len(numbers) == columns:
                matches.append(tuple(int(n.replace(",", "").replace("(", "-").rstrip(")")) for n in numbers))
    if len(matches) != 1:
        raise ValueError(f"Expected one {label!r} row, found {len(matches)}")
    return matches[0]


def import_filing(connection, source, raw):
    path = raw / f"{source['id']}.pdf"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest != source["sha256"]:
        raise ValueError(f"Checksum differs for {path.name}")
    reader = PdfReader(path)
    connection.execute("INSERT INTO filing VALUES (?, ?, ?, ?, ?)",
                       (source["id"], source["filed"], source["url"], digest, source["accession"]))
    for table in source["tables"]:
        page = table["page"]
        text = reader.pages[page - 1].extract_text(extraction_mode="layout")
        for metric, label in table["rows"].items():
            values = extract_row(text, label, len(table["years"]))
            for year, value in zip(table["years"], values, strict=True):
                if year is not None:
                    connection.execute("INSERT INTO fact VALUES (?, ?, ?, ?, ?, ?)",
                                       (source["id"], metric, year, UNIT, value, page))
    for number in source["passages"]:
        text = reader.pages[number - 1].extract_text()
        # Fixed-size windows preserve nearby wording on dense filing pages.
        words = text.split()
        for start in range(0, len(words), 100):
            connection.execute("INSERT INTO passage VALUES (?, ?, ?)",
                               (source["id"], number, " ".join(words[start:start + 135])))


def build(raw, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        fresh = Path(staging) / target.name
        with closing(sqlite3.connect(fresh)) as connection:
            connection.executescript(SCHEMA)
            connection.execute("PRAGMA foreign_keys = ON")
            with connection:
                for filing in sources():
                    import_filing(connection, filing, raw)
        os.replace(fresh, target)
