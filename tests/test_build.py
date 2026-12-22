"""Tests for build.py on small excerpts of the real sources (tests/fixtures)."""

import io
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

import build

FIX = Path(__file__).parent / "fixtures"

# What the excerpts in tests/fixtures yield; build.MIN_ROWS is meant for the full sources.
FIXTURE_ROWS = {
    "entry": 4, "form": 13, "sense en": 8, "sense de": 6, "name": 5, "accent": 6, "kanji": 2,
    "entity": 267, "jlpt N1": 11, "jlpt N2": 12, "jlpt N3": 11, "jlpt N4": 11, "jlpt N5": 11,
}


def fixture_min_rows():
    return {name: (sql, FIXTURE_ROWS[name]) for name, (sql, _) in build.MIN_ROWS.items()}


def build_fixtures(out, accents=FIX / "accents.txt", tanos=FIX / "tanos"):
    build.build(FIX / "JMdict.xml", FIX / "kanjidic2.xml", accents, out, "9.9.9",
                FIX / "JMnedict.xml", tanos, min_rows=fixture_min_rows())


class BuildTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = Path(cls.tmp.name) / "kaiwa-dict.sqlite"
        build_fixtures(out)
        cls.db = sqlite3.connect(out)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.tmp.cleanup()

    def q(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def test_meta_names_schema_version_and_licence(self):
        meta = dict(self.q("SELECT key, value FROM meta"))
        self.assertEqual(meta["schema"], str(build.SCHEMA_VERSION))
        self.assertEqual(meta["version"], "9.9.9")
        self.assertEqual(meta["licence"], "CC BY-SA 4.0")
        self.assertEqual(meta["languages"], "en,de")

    def test_every_source_has_licence_and_attribution(self):
        rows = self.q("SELECT id, licence, attribution FROM source ORDER BY id")
        self.assertEqual([r[0] for r in rows],
                         ["jmdict", "jmnedict", "kanjidic2", "kanjium", "tanos"])
        for id_, licence, attribution in rows:
            # tanos is CC BY (confirmed in the web archive, Kaiwa L-09), the rest CC BY-SA.
            self.assertEqual(licence, "CC BY" if id_ == "tanos" else "CC BY-SA 4.0")
            self.assertTrue(attribution)
        created = dict(self.q("SELECT id, created FROM source"))
        self.assertRegex(created["jmdict"], r"^\d{4}-\d{2}-\d{2}$")

    def test_pos_keeps_entity_codes(self):
        [(pos,)] = self.q(
            "SELECT s.pos FROM sense s JOIN form f ON f.entry = s.entry "
            "WHERE f.text = '食べる' AND s.lang = 'en' AND s.ord = 0")
        self.assertEqual(json.loads(pos), ["v1", "vt"])
        [(desc,)] = self.q("SELECT description FROM entity WHERE code = 'v1'")
        self.assertIn("Ichidan", desc)

    def test_german_glosses_kept_other_languages_dropped(self):
        langs = {r[0] for r in self.q("SELECT DISTINCT lang FROM sense")}
        self.assertEqual(langs, {"en", "de"})
        de = self.q("SELECT s.glosses FROM sense s JOIN form f ON f.entry = s.entry "
                    "WHERE f.text = '食べる' AND s.lang = 'de' ORDER BY s.ord")
        self.assertIn("essen", json.loads(de[0][0]))

    def test_pos_is_inherited_by_later_senses(self):
        for (pos,) in self.q("SELECT pos FROM sense WHERE lang = 'en'"):
            self.assertNotEqual(json.loads(pos), [])

    def test_common_flag_and_reading_restriction(self):
        [(common,)] = self.q("SELECT e.common FROM entry e JOIN form f ON f.entry = e.id "
                             "WHERE f.text = 'そよ風'")
        self.assertEqual(common, 1)
        [(restr,)] = self.q("SELECT restr FROM form WHERE text = 'びふう'")
        self.assertEqual(json.loads(restr), ["微風"])
        [(restr,)] = self.q("SELECT restr FROM form WHERE text = 'そよかぜ'")
        self.assertIsNone(restr)

    def test_reading_without_kanji_has_empty_restriction(self):
        rows = self.q("SELECT f.text, f.restr FROM form f WHERE f.entry = 1003430 AND kind = 'r'")
        restrs = {t: r for t, r in rows}
        self.assertIn("[]", restrs.values())

    def test_accents_skip_bad_lines_and_normalise_digits(self):
        self.assertEqual(self.q("SELECT pattern FROM accent WHERE word = '食べる'"), [("2",)])
        self.assertEqual(self.q("SELECT pattern FROM accent WHERE word = '10月'"), [("4,0",)])
        self.assertEqual(self.q("SELECT count(*) FROM accent WHERE word = 'bad'"), [(0,)])
        self.assertEqual(sorted(self.q("SELECT reading, pattern FROM accent WHERE word = '明白'")),
                         [("あからさま", "0,3"), ("めいはく", "0")])

    def test_accents_drop_word_class_tags(self):
        rows = self.q("SELECT word, reading, pattern FROM accent "
                      "WHERE word IN ('2つ', '9日', 'お手前', 'かすかす', 'かちかち')")
        self.assertEqual(sorted(rows), [
            ("2つ", "ふたつ", "0,3"), ("9日", "ここぬか", "4"), ("9日", "ここのか", "0,4"),
            ("お手前", "おてまえ", "2,0"),
            ("かすかす", "かすかす", "1,0"), ("かちかち", "かちかち", "0,1")])

    def test_accents_report_dropped_lines(self):
        db = sqlite3.connect(":memory:")
        db.executescript(build.SCHEMA)
        with redirect_stderr(io.StringIO()) as err:
            build.load_accents(db, FIX / "accents.txt")
        db.close()
        self.assertEqual(err.getvalue(), "Kanjium: 12 accents, 1 lines dropped\n")

    def test_accents_count_unusable_patterns(self):
        path = Path(self.tmp.name) / "unusable.txt"
        path.write_text("一\tいち\t\n二\tに\t(名)\n三\tさん\t0,x\n", encoding="utf-8")
        db = sqlite3.connect(":memory:")
        db.executescript(build.SCHEMA)
        with redirect_stderr(io.StringIO()) as err:
            build.load_accents(db, path)
        db.close()
        self.assertEqual(err.getvalue(), "Kanjium: 0 accents, 3 lines dropped\n")

    def test_kanji_readings_and_english_meanings(self):
        [(grade, strokes, on, kun, meanings)] = self.q(
            "SELECT grade, strokes, onyomi, kunyomi, meanings FROM kanji WHERE literal = '食'")
        self.assertEqual((grade, strokes), (2, 9))
        self.assertIn("ショク", json.loads(on))
        self.assertIn("た.べる", json.loads(kun))
        self.assertEqual(json.loads(meanings), ["eat", "food"])


    # Names (JMnedict) and JLPT levels (tanos), schema 2.
    def test_names_have_kind_and_reading(self):
        rows = self.q("SELECT reading, types, trans FROM name WHERE kanji = '田中'")
        self.assertIn("たなか", [r[0] for r in rows])
        types = json.loads(rows[0][1])
        self.assertIn("surname", types)
        self.assertEqual(rows[0][2], "Tanaka")
        [(desc,)] = self.q("SELECT description FROM entity WHERE code = 'surname'")
        self.assertIn("surname", desc)

    def test_kana_only_names_have_no_kanji(self):
        self.assertTrue(self.q("SELECT 1 FROM name WHERE kanji IS NULL"))

    def test_tanos_levels_come_from_the_pages(self):
        levels = {r[0] for r in self.q("SELECT DISTINCT level FROM jlpt")}
        self.assertEqual(levels, {1, 2, 3, 4, 5})
        self.assertEqual(self.q("SELECT level FROM jlpt WHERE word = '会う'"), [(5,)])
        for (reading,) in self.q("SELECT reading FROM jlpt"):
            self.assertRegex(reading, "^[\u3040-\u30ffー]+$")

    def test_reading_variants_are_split(self):
        rows = list(build.tanos_rows(
            "<tr><td>〜方</td><td>かた、がた</td><td>way</td></tr>"
            "<tr><td></td><td>ああ</td><td>ah</td></tr>"
            "<tr><td>何</td><td>なん/なに</td><td>what</td></tr>"
            "<tr><td>見る  観る</td><td>みる</td><td>to see</td></tr>"))
        self.assertEqual(rows, [("方", "かた"), ("方", "がた"), ("ああ", "ああ"),
                                ("何", "なん"), ("何", "なに"), ("見る", "みる"), ("観る", "みる")])


class IncompleteSourceTest(unittest.TestCase):
    """An error page or a part of a source must not become a package."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / "kaiwa-dict.sqlite"

    def tanos_with(self, level, page):
        folder = shutil.copytree(FIX / "tanos", self.dir / "tanos")
        (folder / f"n{level}.html").write_text(page, encoding="utf-8")
        return folder

    def test_page_without_table_aborts_and_is_named(self):
        tanos = self.tanos_with(3, "<html><body>503 Service Unavailable</body></html>")
        with self.assertRaisesRegex(ValueError, "jlpt N3: 0 rows, expected at least 11"):
            build_fixtures(self.out, tanos=tanos)
        self.assertFalse(self.out.exists())

    def test_truncated_accents_abort(self):
        accents = self.dir / "accents.txt"
        lines = (FIX / "accents.txt").read_text(encoding="utf-8").splitlines(keepends=True)
        accents.write_text("".join(lines[:3]), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "accent: 3 rows, expected at least 6"):
            build_fixtures(self.out, accents=accents)
        self.assertFalse(self.out.exists())

    def test_every_short_table_is_reported(self):
        accents = self.dir / "accents.txt"
        accents.write_text("", encoding="utf-8")
        tanos = self.tanos_with(1, "")
        with self.assertRaisesRegex(ValueError, "(?s)accent: 0 rows.*jlpt N1: 0 rows"):
            build_fixtures(self.out, accents=accents, tanos=tanos)

    def test_failing_loader_leaves_no_file(self):
        with self.assertRaises(FileNotFoundError):
            build_fixtures(self.out, tanos=self.dir / "missing")
        self.assertFalse(self.out.exists())

    def test_main_requires_the_full_amounts(self):
        args = ["--jmdict", str(FIX / "JMdict.xml"), "--jmnedict", str(FIX / "JMnedict.xml"),
                "--kanjidic", str(FIX / "kanjidic2.xml"), "--accents", str(FIX / "accents.txt"),
                "--tanos", str(FIX / "tanos"), "--out", str(self.out), "--version", "9.9.9"]
        with self.assertRaisesRegex(ValueError, "entry: 4 rows"):
            build.main(args)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
