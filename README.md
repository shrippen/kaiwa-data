# kaiwa-data

Language data for [Kaiwa](https://git.arianw.de/shrippen/Kaiwa), the Japanese conversation
trainer: dictionary (JMdict), names (JMnedict), kanji (KANJIDIC2, their
parts from KRADFILE), pitch accents (Kanjium), the JLPT word lists of tanos.co.uk and example
sentences (Tatoeba) in one SQLite file, `kaiwa-dict.sqlite`. Kaiwa offers it for download only after the learner asks for it and
checks it against the SHA-256 of the release.

The data is CC BY-SA 4.0 (in it, the tanos lists are CC BY, the Tatoeba sentences CC BY 2.0 FR; see [NOTICE](NOTICE) and [LICENSE-DATA](LICENSE-DATA)); the build
scripts are MIT ([LICENSE](LICENSE)). Code and data are kept apart this way so the share-alike
terms apply to the data package only (Kaiwa ADR-007).

## Build

```sh
./fetch.sh            # sources into src/
./package.sh 0.2.0    # dist/kaiwa-data-0.2.0.tar.bz2 and its .sha256
python3 -m unittest discover -s tests -t .
```

Needs Python 3 (standard library only), curl, GNU tar, coreutils and bzip2. A full build takes about half a minute.
It aborts without output if a source yields fewer rows than `MIN_ROWS` in `build.py` (error page,
partial download).

## Releases

Changes per version: [CHANGELOG.md](CHANGELOG.md). Its section for a version comes before the tag:
without it the release stops.

A tag `v<version>` on Gitea reaches GitHub through the push mirror; GitHub Actions builds the
package and attaches it to the release, with size, SHA-256 and
the date of each source in the notes. JMdict, JMnedict, KANJIDIC2, KRADFILE and
Tatoeba are the versions offered that day, Kanjium and the tanos lists fixed states (`fetch.sh`).

## Schema (version 3)

| Table | Content |
|---|---|
| `meta` | `schema`, `version`, `licence`, `languages` (`en,de`) |
| `source` | each source with URL, licence, attribution and the date of its file |
| `entry` | one JMdict entry (`id` = `ent_seq`), `common` (news1, ichi1, spec1/2, gai1), `nf` frequency band |
| `form` | spellings: `kind` `k` (kanji) or `r` (reading), JMdict order, `common`, `info` (JSON), `restr` (JSON list of kanji spellings a reading belongs to; `[]` for readings without kanji; NULL for all) |
| `sense` | one sense in one language (`en` or `de`): `pos`, `misc`, `field` as JMdict codes (JSON), `stagk`, `stagr`, `info`, `glosses` (JSON). `pos` is inherited from the previous sense of the same language. German senses are separate from the English ones, as in JMdict, and often have no `pos`. |
| `entity` | JMdict codes (`v1`, `n`, `uk` …) with their English description |
| `accent` | `word`, `reading`, `pattern`: downstep positions in morae, comma-separated (`0` = heiban); where the source gives kernels per word class, those of the word's class in JMdict come first, and the line is left out if JMdict does not settle it |
| `name` | JMnedict: `id`, `kanji` (NULL for kana-only names), `reading`, `types` (JSON codes: `surname`, `given`, `place`, `station` …, described in `entity`), `trans` (first romanisation or translation) |
| `jlpt` | tanos: `word`, `reading`, `level` (5 = N5 … 1 = N1); an estimate by one person, a source for Kaiwa's own level, not an official list |
| `kanji` | `literal`, `grade`, `strokes`, `freq`, `jlpt_old` (the pre-2010 four levels), `onyomi`, `kunyomi`, `meanings` (English) |
| `kanji_part` | KRADFILE: `literal`, `ord`, `part`: the visible parts of a kanji (休: ⺅ 木), JIS X 0208 kanji only (6,355); a kanji that is itself an element has itself as a part (食: 食). Some parts are no kanji and not in `kanji`: radicals (⺅), katakana (ノ), `｜` and `丷` |
| `example` | `entry`, `ord`, `sentence`, `sense`: up to five Japanese sentences that show the use of an entry, those with a German translation first, then the shortest. Only pairs of a Japanese and an English sentence that Tatoeba's index marks as checked for that word; the Japanese one has at most 30 characters. `sense` is the `ord` of the English sense shown, as the index counts them, NULL if it does not say; the index can lag behind JMdict. The content is not filtered |
| `sentence` | Tatoeba: `id` (`https://tatoeba.org/sentences/show/<id>`), `lang` (`ja`, `en`, `de`), `text`, `author`. The licence asks to name the author where the sentence is shown; NULL: nobody owns it there, name Tatoeba and the id |
| `sentence_translation` | `sentence` (Japanese), `translation`: one English one each, one German one where Tatoeba links it (not checked) |

Version 2 (0.2.0) added `name` and `jlpt`; the version 1 tables are unchanged.
Version 3 adds `kanji_part`, `example`, `sentence` and `sentence_translation`; the version 2 tables are unchanged.

Lookup: find the entry through `form.text` (index), then its senses in the UI language and,
if there are none, in English (marked as such in the app).
