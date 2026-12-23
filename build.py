#!/usr/bin/env python3
"""Build Kaiwa's language data package (kaiwa-data, ADR-007 in Kaiwa).

Reads JMdict (all languages), JMnedict (names), KANJIDIC2, the Kanjium accent list, the JLPT
word lists of tanos.co.uk (archived pages), KRADFILE (parts of kanji) and Tatoeba (example
sentences) and writes one SQLite file that the app opens read-only. Only the standard library is used, so the build runs anywhere.

    python3 build.py --jmdict JMdict.gz --jmnedict JMnedict.xml.gz --kanjidic kanjidic2.xml.gz \
        --accents accents.txt --tanos src/tanos --kradfile kradfile.gz \
        --tatoeba src/tatoeba --out kaiwa-dict.sqlite --version 0.2.0

The schema is described in README.md; `SCHEMA_VERSION` changes whenever a reader has to change.
"""

from __future__ import annotations

import argparse
import bz2
import datetime
import gzip
import json
import re
import sqlite3
import sys
import tarfile
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

SCHEMA_VERSION = 3

# Gloss languages kept: the UI languages of Kaiwa (JMdict codes, ISO 639-2).
LANGS = {"eng": "en", "ger": "de"}

# JMdict priority codes that mark a word as common (as in the EDRDG documentation: news1,
# ichi1, spec1/2, gai1; nf01–nf24 are the halves of news1).
COMMON = {"news1", "ichi1", "spec1", "spec2", "gai1"}

# Date of the Kanjium commit pinned in fetch.sh; accents.txt itself holds no date.
KANJIUM_DATE = "2024-06-16"

SOURCES = [
    {
        "id": "jmdict",
        "name": "JMdict",
        "url": "https://www.edrdg.org/wiki/index.php/JMdict-EDICT_Dictionary_Project",
        "licence": "CC BY-SA 4.0",
        "attribution": "Electronic Dictionary Research and Development Group (EDRDG)",
    },
    {
        "id": "kanjidic2",
        "name": "KANJIDIC2",
        "url": "https://www.edrdg.org/wiki/index.php/KANJIDIC_Project",
        "licence": "CC BY-SA 4.0",
        "attribution": "Electronic Dictionary Research and Development Group (EDRDG)",
    },
    {
        "id": "jmnedict",
        "name": "JMnedict",
        "url": "https://www.edrdg.org/enamdict/enamdict_doc.html",
        "licence": "CC BY-SA 4.0",
        "attribution": "Electronic Dictionary Research and Development Group (EDRDG)",
    },
    {
        "id": "tanos",
        "name": "JLPT word lists (tanos.co.uk)",
        "url": "https://www.tanos.co.uk/jlpt/sharing/",
        "licence": "CC BY",
        "attribution": "Jonathan Waller, tanos.co.uk",
    },
    {
        "id": "kanjium",
        "name": "Kanjium pitch accents",
        "url": "https://github.com/mifunetoshiro/kanjium",
        "licence": "CC BY-SA 4.0",
        "attribution": "Uros Ozvatic (Kanjium); partly derived from EDRDG data",
    },
    {
        "id": "kradfile",
        "name": "KRADFILE",
        "url": "https://www.edrdg.org/krad/kradinf.html",
        "licence": "CC BY-SA 4.0",
        "attribution": "Michael Raine, James Breen and the Electronic Dictionary Research and "
                       "Development Group (EDRDG)",
    },
    {
        "id": "tatoeba",
        "name": "Tatoeba example sentences",
        "url": "https://tatoeba.org",
        "licence": "CC BY 2.0 FR",
        "attribution": "Tatoeba contributors, named per sentence in the table sentence; "
                       "word index by the EDRDG",
    },
]

# Longest example sentence in characters, and how many a word gets at most.
MAX_SENTENCE = 30
MAX_EXAMPLES = 5

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE source (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, url TEXT NOT NULL,
    licence TEXT NOT NULL, attribution TEXT NOT NULL, created TEXT
);
-- One JMdict entry; id is its ent_seq.
CREATE TABLE entry (id INTEGER PRIMARY KEY, common INTEGER NOT NULL, nf INTEGER);
-- Kanji and kana spellings of an entry, in JMdict order (ord). kind: 'k' kanji, 'r' reading.
-- restr: for readings, the kanji spellings it belongs to (JSON array) or NULL for all.
CREATE TABLE form (
    entry INTEGER NOT NULL REFERENCES entry(id), kind TEXT NOT NULL, ord INTEGER NOT NULL,
    text TEXT NOT NULL, common INTEGER NOT NULL, info TEXT, restr TEXT
);
CREATE INDEX form_text ON form(text);
CREATE INDEX form_entry ON form(entry);
-- A sense in one language; pos/misc/field are JMdict entity codes (JSON arrays), pos inherited
-- from the previous sense of the same language as JMdict documents it.
CREATE TABLE sense (
    entry INTEGER NOT NULL REFERENCES entry(id), lang TEXT NOT NULL, ord INTEGER NOT NULL,
    pos TEXT NOT NULL, misc TEXT NOT NULL, field TEXT NOT NULL,
    stagk TEXT, stagr TEXT, info TEXT, glosses TEXT NOT NULL
);
CREATE INDEX sense_entry ON sense(entry);
-- JMdict entity codes and their English description.
CREATE TABLE entity (code TEXT PRIMARY KEY, description TEXT NOT NULL);
-- Accent kernels per word and reading (Kanjium): pattern is the comma-separated list of
-- downstep positions in morae (0 = heiban).
CREATE TABLE accent (word TEXT NOT NULL, reading TEXT NOT NULL, pattern TEXT NOT NULL);
CREATE INDEX accent_word ON accent(word);
CREATE INDEX accent_reading ON accent(reading);
-- Names (JMnedict): one row per spelling and reading. kanji is NULL for names written in kana
-- only; types are JMnedict codes (JSON: surname, given, place, station …); trans the first
-- romanisation or translation.
CREATE TABLE name (
    id INTEGER NOT NULL, kanji TEXT, reading TEXT NOT NULL, types TEXT NOT NULL, trans TEXT
);
CREATE INDEX name_kanji ON name(kanji);
CREATE INDEX name_reading ON name(reading);
-- The JLPT level a word has in the tanos lists (5 = N5 … 1 = N1); an estimate by one person,
-- one source among others for Kaiwa's own level (INHALT-ENTWURF 4.2 in Kaiwa).
CREATE TABLE jlpt (word TEXT NOT NULL, reading TEXT NOT NULL, level INTEGER NOT NULL);
CREATE INDEX jlpt_word ON jlpt(word);
CREATE INDEX jlpt_reading ON jlpt(reading);
CREATE TABLE kanji (
    literal TEXT PRIMARY KEY, grade INTEGER, strokes INTEGER, freq INTEGER, jlpt_old INTEGER,
    onyomi TEXT NOT NULL, kunyomi TEXT NOT NULL, meanings TEXT NOT NULL
);
-- The visible parts of a kanji (KRADFILE, JIS X 0208 only), in its order: 休 → ⺅ 木. A kanji that
-- is itself such an element has itself as a part (食 → 食).
CREATE TABLE kanji_part (
    literal TEXT NOT NULL REFERENCES kanji(literal), ord INTEGER NOT NULL, part TEXT NOT NULL,
    PRIMARY KEY (literal, ord)
);
-- Sentences of Tatoeba; id is the one there (https://tatoeba.org/sentences/show/<id>). lang: 'ja',
-- 'en' or 'de'. author: the member who owns the sentence, to be named with it; NULL if none does.
CREATE TABLE sentence (
    id INTEGER PRIMARY KEY, lang TEXT NOT NULL, text TEXT NOT NULL, author TEXT
);
CREATE TABLE sentence_translation (
    sentence INTEGER NOT NULL REFERENCES sentence(id),
    translation INTEGER NOT NULL REFERENCES sentence(id), PRIMARY KEY (sentence, translation)
);
-- Japanese sentences that show the use of an entry, best first. sense: the ord of the English sense
-- it shows, as Tatoeba's index counts them; NULL if the index does not say.
CREATE TABLE example (
    entry INTEGER NOT NULL REFERENCES entry(id), ord INTEGER NOT NULL,
    sentence INTEGER NOT NULL REFERENCES sentence(id), sense INTEGER,
    PRIMARY KEY (entry, ord)
);
"""

# Smallest package still taken for complete: name -> (row count, minimum). An error page or a
# part of a download otherwise yields a smaller package without any error.
# Minimums are about 90 % of the full build (e.g. 219549 entries; N5 687 words in 0.2.0).
MIN_ROWS = {
    "entry": ("SELECT count(*) FROM entry", 197_000),
    "form": ("SELECT count(*) FROM form", 450_000),
    "sense en": ("SELECT count(*) FROM sense WHERE lang = 'en'", 230_000),
    "example": ("SELECT count(*) FROM example", 34_000),
    "sentence ja": ("SELECT count(*) FROM sentence WHERE lang = 'ja'", 29_000),
    "sentence en": ("SELECT count(*) FROM sentence WHERE lang = 'en'", 28_600),
    "sentence de": ("SELECT count(*) FROM sentence WHERE lang = 'de'", 5_200),
    "sense de": ("SELECT count(*) FROM sense WHERE lang = 'de'", 150_000),
    "name": ("SELECT count(*) FROM name", 670_000),
    "accent": ("SELECT count(*) FROM accent", 111_000),
    "kanji": ("SELECT count(*) FROM kanji", 11_800),
    "entity": ("SELECT count(*) FROM entity", 240),
    "kanji_part": ("SELECT count(*) FROM kanji_part", 23_000),
    "jlpt N5": ("SELECT count(*) FROM jlpt WHERE level = 5", 610),
    "jlpt N4": ("SELECT count(*) FROM jlpt WHERE level = 4", 530),
    "jlpt N3": ("SELECT count(*) FROM jlpt WHERE level = 3", 1_650),
    "jlpt N2": ("SELECT count(*) FROM jlpt WHERE level = 2", 1_640),
    "jlpt N1": ("SELECT count(*) FROM jlpt WHERE level = 1", 3_120),
}

ENTITY_DECL = re.compile(r'<!ENTITY\s+(\S+)\s+"([^"]*)">')
CREATED = re.compile(r"<!--\s*(?:JMdict|JMnedict|Kanjidic2?|kanjidic2?)\s+created:\s*([0-9-]+)\s*-->", re.I)
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"


def open_text(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, encoding="utf-8")


def keep_entity_codes(lines, entities: dict, created: list):
    """Rewrite the DTD so that each entity expands to its own code (&n; → "n") and remember
    the descriptions; JMdict's entities otherwise expand to English prose."""
    for line in lines:
        m = ENTITY_DECL.search(line)
        if m and line.lstrip().startswith("<!ENTITY"):
            entities[m.group(1)] = m.group(2)
            line = f'<!ENTITY {m.group(1)} "{m.group(1)}">\n'
        c = CREATED.search(line)
        if c:
            created.append(c.group(1))
        yield line


def iter_elements(path: Path, tag: str, entities: dict, created: list):
    parser = ET.XMLPullParser(events=("end",))
    with open_text(path) as f:
        for line in keep_entity_codes(f, entities, created):
            parser.feed(line)
            for _, el in parser.read_events():
                if el.tag == tag:
                    yield el
                    el.clear()
    parser.close()


def texts(el, tag):
    return [c.text or "" for c in el.findall(tag)]


def nf_rank(pri: list[str]):
    for p in pri:
        if p.startswith("nf"):
            return int(p[2:])
    return None


def load_jmdict(db: sqlite3.Connection, path: Path) -> str | None:
    entities: dict = {}
    created: list = []
    entries = forms = senses = 0
    for e in iter_elements(path, "entry", entities, created):
        seq = int(e.findtext("ent_seq"))
        pri_all: list[str] = []
        rows = []
        for ord_, k in enumerate(e.findall("k_ele")):
            pri = texts(k, "ke_pri")
            pri_all += pri
            info = texts(k, "ke_inf")
            rows.append(("k", ord_, k.findtext("keb"), bool(COMMON & set(pri)),
                         json.dumps(info, ensure_ascii=False) if info else None, None))
        for ord_, r in enumerate(e.findall("r_ele")):
            pri = texts(r, "re_pri")
            pri_all += pri
            info = texts(r, "re_inf")
            restr = texts(r, "re_restr")
            if r.find("re_nokanji") is not None:
                restr = []
            rows.append(("r", ord_, r.findtext("reb"), bool(COMMON & set(pri)),
                         json.dumps(info, ensure_ascii=False) if info else None,
                         json.dumps(restr, ensure_ascii=False) if r.find("re_restr") is not None
                         or r.find("re_nokanji") is not None else None))
        sense_rows = []
        last_pos: dict[str, list[str]] = {}
        ords: dict[str, int] = {}
        for s in e.findall("sense"):
            glosses = s.findall("gloss")
            if not glosses:
                continue
            lang = LANGS.get(glosses[0].get(XML_LANG, "eng"))
            if lang is None:
                continue
            pos = texts(s, "pos") or last_pos.get(lang, [])
            last_pos[lang] = pos
            ord_ = ords.get(lang, 0)
            ords[lang] = ord_ + 1
            stagk = texts(s, "stagk")
            stagr = texts(s, "stagr")
            info = texts(s, "s_inf")
            sense_rows.append((
                lang, ord_, json.dumps(pos), json.dumps(texts(s, "misc")),
                json.dumps(texts(s, "field")),
                json.dumps(stagk, ensure_ascii=False) if stagk else None,
                json.dumps(stagr, ensure_ascii=False) if stagr else None,
                "; ".join(info) if info else None,
                json.dumps([g.text or "" for g in glosses
                            if LANGS.get(g.get(XML_LANG, "eng")) == lang], ensure_ascii=False),
            ))
        if not sense_rows:
            continue
        db.execute("INSERT INTO entry VALUES (?,?,?)",
                   (seq, int(bool(COMMON & set(pri_all))), nf_rank(pri_all)))
        db.executemany("INSERT INTO form VALUES (?,?,?,?,?,?,?)",
                       [(seq, k, o, t, int(c), i, rs) for k, o, t, c, i, rs in rows])
        db.executemany("INSERT INTO sense VALUES (?,?,?,?,?,?,?,?,?,?)",
                       [(seq, *r) for r in sense_rows])
        entries += 1
        forms += len(rows)
        senses += len(sense_rows)
    db.executemany("INSERT OR REPLACE INTO entity VALUES (?,?)", entities.items())
    print(f"JMdict: {entries} entries, {forms} forms, {senses} senses", file=sys.stderr)
    return created[0] if created else None


def load_jmnedict(db: sqlite3.Connection, path: Path) -> str | None:
    entities: dict = {}
    created: list = []
    rows = []
    for e in iter_elements(path, "entry", entities, created):
        seq = int(e.findtext("ent_seq"))
        kanji = [k.findtext("keb") for k in e.findall("k_ele")]
        types: list[str] = []
        trans = None
        for t in e.findall("trans"):
            types += [x for x in texts(t, "name_type") if x not in types]
            if trans is None:
                trans = t.findtext("trans_det")
        for r in e.findall("r_ele"):
            reading = r.findtext("reb")
            restr = texts(r, "re_restr")
            for k in (restr or kanji or [None]):
                rows.append((seq, k, reading, json.dumps(types), trans))
    db.executemany("INSERT INTO name VALUES (?,?,?,?,?)", rows)
    db.executemany("INSERT OR IGNORE INTO entity VALUES (?,?)", entities.items())
    print(f"JMnedict: {len(rows)} names", file=sys.stderr)
    return created[0] if created else None


TANOS_ROW = re.compile(r"<tr>(.*?)</tr>", re.S)
TANOS_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
KANA = re.compile(r"^[\u3040-\u30ffー]+$")


def tanos_rows(page: str):
    """(word, reading) from a tanos vocabulary page: the cells kanji/kana, reading, English.
    Both cells may hold variants (、 ・ / or spaces: なん/なに, 見る  観る); 〜 is dropped."""
    import html
    for tr in TANOS_ROW.findall(page):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in TANOS_CELL.findall(tr)]
        if len(cells) != 3:
            continue
        word, readings = cells[0].strip("〜～ "), cells[1]
        for reading in re.split(r"[、・,/／\s]+", readings):
            reading = reading.strip("〜～ ")
            if not KANA.match(reading):
                continue
            for w in (re.split(r"[、・,/／\s]+", word) if word else [reading]):
                w = w.strip("〜～ ")
                if w:
                    yield w, reading


def load_tanos(db: sqlite3.Connection, folder: Path):
    """The pages n5.html … n1.html in `folder` (fetch.sh takes them from the web archive)."""
    n = 0
    for level in (5, 4, 3, 2, 1):
        page = (folder / f"n{level}.html").read_text(encoding="utf-8", errors="replace")
        rows = sorted(set(tanos_rows(page)))
        db.executemany("INSERT INTO jlpt VALUES (?,?,?)", [(w, r, level) for w, r in rows])
        n += len(rows)
    print(f"tanos: {n} words", file=sys.stderr)


def kana_key(s: str) -> str:
    """Fullwidth digits and letters in Kanjium's words to their usual form (NFKC)."""
    return unicodedata.normalize("NFKC", s)


KERNELS = re.compile(r"[0-9]+(,[0-9]+)*")
# Kanjium's word class tags and the JMdict codes they cover: (副)0,(名;形動)3
TAG_POS = {
    "名": {"n", "n-pref", "n-suf", "num", "ctr"},
    "代": {"pn"},
    "副": {"adv", "adv-to"},
    "形動": {"adj-na", "adj-t"},
    "感": {"int"},
}
TAGGED_KERNELS = re.compile(r"(?:\(([^)]*)\))?([0-9]+(?:,[0-9]+)*),?")


def first_pos(db: sqlite3.Connection, word: str, reading: str) -> list[list[str]]:
    """JMdict's word classes of the first English sense, one list per entry spelled this way."""
    return [json.loads(pos) for (pos,) in db.execute(
        "SELECT pos FROM sense WHERE lang = 'en' AND ord = 0 AND entry IN ("
        "SELECT w.entry FROM form w JOIN form r ON r.entry = w.entry AND r.kind = 'r' "
        "WHERE w.text = ? AND r.text = ?)", (word, reading))]


def lead_group(groups: list, pos: list[str]):
    """The kernels whose tags fit the classes `pos` best, the first class counting most, None if
    no tag fits: for noun and adjective (名;形動) fits both and wins over (名)."""
    fits = [[any(code in TAG_POS.get(tag, ()) for tag in tags.split(";")) for code in pos]
            for tags, _ in groups]
    best = max(fits, default=[])
    return groups[fits.index(best)][1] if any(best) else None


def untag_kernels(pattern: str, entries: list[list[str]]) -> str | None:
    """Plain kernels of a pattern with word class tags, those of the word's own class first, as
    the reader shows the first: 多分 is an adverb, so (名;形動)0,(副)1 → 1,0. None if JMdict does
    not say which class leads."""
    if TAGGED_KERNELS.sub("", pattern):
        return None

    groups = TAGGED_KERNELS.findall(pattern)
    leads = {lead_group(groups, pos) for pos in entries}
    if len(leads) != 1 or None in leads:
        return None

    kernels = [*leads, *(k for _, k in groups)]
    return ",".join(dict.fromkeys(",".join(kernels).split(",")))


def load_accents(db: sqlite3.Connection, path: Path):
    """Needs JMdict in `db`: it decides the order of kernels that differ by word class."""
    rows = []
    dropped = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            parts = line.rstrip("\n").split("\t")
            if len(parts) != 3:
                dropped += 1
                continue

            word, reading, pattern = parts
            if not KERNELS.fullmatch(pattern):
                pattern = untag_kernels(pattern, first_pos(db, word, reading or word))
            if pattern is None:
                dropped += 1
                continue
            rows.append((kana_key(word), reading or kana_key(word), pattern))
    db.executemany("INSERT INTO accent VALUES (?,?,?)", rows)
    print(f"Kanjium: {len(rows)} accents, {dropped} lines dropped", file=sys.stderr)


def load_kanjidic(db: sqlite3.Connection, path: Path) -> str | None:
    created: list = []
    n = 0
    for c in iter_elements(path, "character", {}, created):
        misc = c.find("misc")

        def num(tag):
            v = misc.findtext(tag) if misc is not None else None
            return int(v) if v else None

        on, kun, meanings = [], [], []
        for g in c.iterfind("reading_meaning/rmgroup"):
            for r in g.findall("reading"):
                if r.get("r_type") == "ja_on":
                    on.append(r.text)
                elif r.get("r_type") == "ja_kun":
                    kun.append(r.text)
            meanings += [m.text for m in g.findall("meaning") if m.get("m_lang") is None]
        db.execute("INSERT INTO kanji VALUES (?,?,?,?,?,?,?,?)", (
            c.findtext("literal"), num("grade"), num("stroke_count"), num("freq"), num("jlpt"),
            json.dumps(on, ensure_ascii=False), json.dumps(kun, ensure_ascii=False),
            json.dumps(meanings, ensure_ascii=False)))
        n += 1
    print(f"KANJIDIC2: {n} kanji", file=sys.stderr)
    if created:
        return created[0]
    return None


# KRADFILE's header: "# 化 U+2E85", the parts of 休 are listed as 化 木 and mean ⺅ 木.
KRAD_STAND_IN = re.compile(r"^# (\S) U\+([0-9A-F]+)\s*$")
KRAD_STAND_INS = 22


def load_kradfile(db: sqlite3.Connection, path: Path) -> str:
    """The parts of each kanji; returns the date of the gzip file, as the text holds none."""
    with gzip.open(path) as f:
        text = f.read().decode("euc_jp")
        created = datetime.datetime.fromtimestamp(f.mtime, datetime.timezone.utc)

    # Some elements are not in JIS X 0208, so the file writes a kanji that contains them.
    meant: dict[str, str] = {}
    rows = []
    for line in text.splitlines():
        m = KRAD_STAND_IN.match(line)
        if m:
            meant[m.group(1)] = chr(int(m.group(2), 16))
        if line.startswith("#") or " : " not in line:
            continue
        literal, parts = line.split(" : ")
        rows += [(literal, i, meant.get(p, p)) for i, p in enumerate(parts.split())]

    # Without them, e.g. after a change of the header's format, 休 would silently become 化 木.
    if len(meant) < KRAD_STAND_INS:
        raise ValueError(f"KRADFILE: {len(meant)} stand-ins in the header, "
                         f"expected at least {KRAD_STAND_INS}")

    db.executemany("INSERT INTO kanji_part VALUES (?,?,?)", rows)
    print(f"KRADFILE: {len(rows)} parts", file=sys.stderr)
    return created.date().isoformat()


# A word of a sentence in Tatoeba's Japanese index that is marked (~) as a good and checked example:
# 家(いえ)[01]{家}~ → 家, いえ; the reading may be a JMdict number instead: 解ける(#1198910)~
CHECKED_WORD = re.compile(
    r"([^(\[{~|]+)(?:\|\d+)?(?:\(([^)]*)\))?(?:\[(\d+)\])?(?:\{[^}]*\})?~")


def indexed_entry(db: sqlite3.Connection, word: str, hint: str) -> int | None:
    """The one entry a word of the index means, None if there is none or several."""
    if hint.startswith("#"):
        found = db.execute("SELECT id FROM entry WHERE id = ?", (int(hint[1:]),)).fetchall()
    elif hint:
        found = db.execute(
            "SELECT DISTINCT w.entry FROM form w JOIN form r ON r.entry = w.entry "
            "WHERE w.text = ? AND r.kind = 'r' AND r.text = ?", (word, hint)).fetchall()
    else:
        found = db.execute("SELECT DISTINCT entry FROM form WHERE text = ?", (word,)).fetchall()
    return found[0][0] if len(found) == 1 else None


def read_index(db: sqlite3.Connection, path: Path):
    """{entry: {Japanese sentence: (English sentence, sense)}} of the checked words, and the
    file's date."""
    uses: dict[int, dict[int, tuple]] = {}
    with tarfile.open(path) as tar:
        member = tar.next()
        created = datetime.datetime.fromtimestamp(member.mtime, datetime.timezone.utc)
        for line in tar.extractfile(member).read().decode("utf-8").splitlines():
            sentence, english, words = line.split("\t")
            # A sentence can have more lines without an English one (0 or -1): no checked pair.
            if int(english) <= 0:
                continue

            for word in words.split():
                m = CHECKED_WORD.fullmatch(word)
                entry = indexed_entry(db, m.group(1), m.group(2) or "") if m else None
                if entry is not None:
                    sense = int(m.group(3)) - 1 if m.group(3) else None
                    uses.setdefault(entry, {})[int(sentence)] = (int(english), sense)
    return uses, created.date().isoformat()


def read_sentences(path: Path, wanted) -> dict[int, tuple[str, str | None]]:
    """{id: (text, author)} for the wanted sentences of one language."""
    found = {}
    with bz2.open(path, "rt", encoding="utf-8", newline="\n") as f:
        for line in f:
            id_, _, text, author = line.rstrip("\n").split("\t")[:4]
            if int(id_) in wanted:
                found[int(id_)] = (text, None if author == "\\N" else author)
    return found


def german_translations(folder: Path, japanese: dict) -> dict[int, tuple]:
    """{Japanese sentence: (id, text, author)}, the oldest one where several are linked."""
    links: dict[int, list[int]] = {}
    with bz2.open(folder / "jpn-deu_links.tsv.bz2", "rt") as f:
        for line in f:
            sentence, german = map(int, line.split())
            if sentence in japanese:
                links.setdefault(sentence, []).append(german)

    texts = read_sentences(folder / "deu_sentences_detailed.tsv.bz2",
                           {g for ids in links.values() for g in ids})
    return {s: (min(known), *texts[min(known)])
            for s, ids in links.items() if (known := texts.keys() & set(ids))}


def load_tatoeba(db: sqlite3.Connection, folder: Path) -> str:
    """Short sentences for the entries of JMdict, which has to be in `db`: only those marked as
    checked, with their English and, where linked, a German translation."""
    uses, created = read_index(db, folder / "jpn_indices.tar.bz2")
    pairs = {s: e for sentences in uses.values() for s, (e, _) in sentences.items()}
    texts = read_sentences(folder / "eng_sentences_detailed.tsv.bz2", set(pairs.values()))
    english = {s: (e, *texts[e]) for s, e in pairs.items() if e in texts}
    japanese = {s: (s, text, author) for s, (text, author) in read_sentences(
        folder / "jpn_sentences_detailed.tsv.bz2", english.keys()).items()
        if len(text) <= MAX_SENTENCE}
    german = german_translations(folder, japanese)

    examples = []
    for entry, sentences in uses.items():
        # Those with a German translation first, then the shortest.
        best = sorted(japanese.keys() & sentences.keys(),
                      key=lambda s: (s not in german, len(japanese[s][1]), s))
        examples += [(entry, i, s, sentences[s][1]) for i, s in enumerate(best[:MAX_EXAMPLES])]
    db.executemany("INSERT INTO example VALUES (?,?,?,?)", examples)

    used = {s for _, _, s, _ in examples}
    for lang, known in (("ja", japanese), ("en", english), ("de", german)):
        # One translation can belong to several Japanese sentences.
        rows = {known[s] for s in used & known.keys()}
        db.executemany("INSERT INTO sentence VALUES (?,?,?,?)",
                       [(id_, lang, text, author) for id_, text, author in sorted(rows)])
    for known in (english, german):
        db.executemany("INSERT INTO sentence_translation VALUES (?,?)",
                       [(s, known[s][0]) for s in sorted(used & known.keys())])
    print(f"Tatoeba: {len(used)} sentences, {len(used & german.keys())} with German",
          file=sys.stderr)
    return created


def kanjidic_date(path: Path) -> str | None:
    with open_text(path) as f:
        for _ in range(2000):
            line = f.readline()
            m = re.search(r"<date_of_creation>([0-9-]+)</date_of_creation>", line)
            if m:
                return m.group(1)
    return None


def check_rows(db: sqlite3.Connection, min_rows: dict):
    """Raise with every count below its minimum, e.g. "jlpt N3: 0 rows, expected at least 300"."""
    short = []
    for name, (sql, minimum) in min_rows.items():
        [(rows,)] = db.execute(sql)
        if rows < minimum:
            short.append(f"{name}: {rows} rows, expected at least {minimum}")
    if short:
        raise ValueError("incomplete sources\n" + "\n".join(short))


def fill(db: sqlite3.Connection, jmdict: Path, kanjidic: Path, accents: Path, version: str,
         jmnedict: Path, tanos: Path, kradfile: Path, tatoeba: Path, min_rows: dict):
    db.executescript(SCHEMA)
    created = {
        "jmdict": load_jmdict(db, jmdict),
        "kanjidic2": (load_kanjidic(db, kanjidic) or kanjidic_date(kanjidic)),
        "kanjium": KANJIUM_DATE,
        "jmnedict": load_jmnedict(db, jmnedict),
        "tanos": "2020",
        "kradfile": load_kradfile(db, kradfile),
        "tatoeba": load_tatoeba(db, tatoeba),
    }
    load_accents(db, accents)
    load_tanos(db, tanos)
    check_rows(db, min_rows)
    db.executemany("INSERT INTO source VALUES (?,?,?,?,?,?)", [
        (s["id"], s["name"], s["url"], s["licence"], s["attribution"], created[s["id"]])
        for s in SOURCES])
    db.executemany("INSERT INTO meta VALUES (?,?)", [
        ("schema", str(SCHEMA_VERSION)),
        ("version", version),
        ("licence", "CC BY-SA 4.0"),
        ("languages", ",".join(LANGS.values())),
    ])
    db.commit()
    db.execute("VACUUM")


def build(jmdict: Path, kanjidic: Path, accents: Path, out: Path, version: str,
          jmnedict: Path, tanos: Path, kradfile: Path, tatoeba: Path, min_rows: dict = MIN_ROWS):
    if out.exists():
        out.unlink()
    db = sqlite3.connect(out)
    try:
        fill(db, jmdict, kanjidic, accents, version, jmnedict, tanos, kradfile, tatoeba,
             min_rows)
    except BaseException:
        # No half package may stay behind, whatever stopped the build.
        db.close()
        out.unlink()
        raise
    db.close()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--jmdict", type=Path, required=True)
    p.add_argument("--jmnedict", type=Path, required=True)
    p.add_argument("--kanjidic", type=Path, required=True)
    p.add_argument("--accents", type=Path, required=True)
    p.add_argument("--tanos", type=Path, required=True, help="folder with n5.html … n1.html")
    p.add_argument("--kradfile", type=Path, required=True)
    p.add_argument("--tatoeba", type=Path, required=True, help="folder with the Tatoeba exports")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--version", required=True)
    a = p.parse_args(argv)
    build(a.jmdict, a.kanjidic, a.accents, a.out, a.version, a.jmnedict, a.tanos,
          a.kradfile, a.tatoeba)


if __name__ == "__main__":
    main()
