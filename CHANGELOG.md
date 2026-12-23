# Changelog

What changed in each release of kaiwa-data, newest first.

## [0.2.0] — 2026-10-14

### English

Names and JLPT word levels join the data package (schema 2).

#### New
- Table `name`: names from JMnedict (EDRDG, CC BY-SA 4.0).
- Table `jlpt`: word levels from the lists of tanos.co.uk (Jonathan Waller, CC BY), taken from fixed Internet Archive snapshots of 2020. They are one person's estimate, not official JLPT lists.

#### Note
- Kaiwa reads only its own schema version: 0.2.0 needs a Kaiwa build with schema 2.
- The tables of version 1 are unchanged.

All changes: https://github.com/shrippen/kaiwa-data/compare/v0.1.0...v0.2.0

### Deutsch

Namen und JLPT-Wortstufen kommen ins Datenpaket (Schema 2).

#### Neu
- Tabelle `name`: Namen aus JMnedict (EDRDG, CC BY-SA 4.0).
- Tabelle `jlpt`: Wortstufen aus den Listen von tanos.co.uk (Jonathan Waller, CC BY), aus festen Snapshots im Internet Archive von 2020. Sie sind die Schätzung einer Person, keine offiziellen JLPT-Listen.

#### Hinweis
- Kaiwa liest nur seine eigene Schemaversion: 0.2.0 braucht einen Kaiwa-Stand mit Schema 2.
- Die Tabellen aus Version 1 bleiben unverändert.

Alle Änderungen: https://github.com/shrippen/kaiwa-data/compare/v0.1.0...v0.2.0

## [0.1.0] — 2026-10-13

### English

The first data package for Kaiwa: dictionary, kanji and pitch accents in one SQLite file (schema 1).

#### New
- JMdict with English and German glosses (as of 2026-10-13).
- Kanji from KANJIDIC2 (as of 2026-10-13).
- Pitch accents from Kanjium.

All changes: https://github.com/shrippen/kaiwa-data/releases/tag/v0.1.0

### Deutsch

Das erste Datenpaket für Kaiwa: Wörterbuch, Kanji und Tonakzente in einer SQLite-Datei (Schema 1).

#### Neu
- JMdict mit englischen und deutschen Bedeutungen (Stand 2026-10-13).
- Kanji aus KANJIDIC2 (Stand 2026-10-13).
- Tonakzente aus Kanjium.

Alle Änderungen: https://github.com/shrippen/kaiwa-data/releases/tag/v0.1.0
