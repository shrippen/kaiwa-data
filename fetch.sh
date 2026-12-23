#!/bin/sh
# Downloads the sources into src/: JMdict with all languages, JMnedict and KANJIDIC2 (current
# versions), the Kanjium accents of a fixed commit and the JLPT word lists of tanos.co.uk from
# fixed snapshots in the Internet Archive (the site's CC BY licence is confirmed there, Kaiwa
# L-09; commit and snapshots keep the build reproducible). Every download is HTTPS, also after a
# redirect; EDRDG serves the files of its FTP host under www.edrdg.org, as ftp.edrdg.org has no
# certificate of its own.
set -eu
cd "$(dirname "$0")"
mkdir -p src/tanos

# HTTPS only, so nobody on the way can change a source.
fetch() {
  curl --proto '=https' -sSfL --retry 3 -o "$1" "$2"
}

edrdg=https://www.edrdg.org/pub/Nihongo
fetch src/JMdict.gz "$edrdg/JMdict.gz"
fetch src/JMnedict.xml.gz "$edrdg/JMnedict.xml.gz"
fetch src/kanjidic2.xml.gz "$edrdg/kanjidic2.xml.gz"

# The last commit that changed accents.txt. A newer one also needs its SHA-256 here and its date
# in KANJIUM_DATE (build.py).
kanjium=https://raw.githubusercontent.com/mifunetoshiro/kanjium/685d4d723d6d20bf9beb169103aeac188eb067ad
kanjium_sha256=8bd0dd127dab32ceec94cb03ab1ba6b68858ea73421dfa1731af2f373deb4f20
fetch src/accents.txt "$kanjium/data/source_files/raw/accents.txt"
echo "$kanjium_sha256  src/accents.txt" | sha256sum -c -

for snap in 5:20200728231522 4:20200629172633 3:20200629172607 2:20200629172602 1:20200218172500; do
  level=${snap%%:*}
  fetch "src/tanos/n$level.html" \
    "https://web.archive.org/web/${snap#*:}id_/http://www.tanos.co.uk:80/jlpt/jlpt$level/vocab/"
done
# KRADFILE (parts of kanji), under the licence of EDRDG; kradfile2 and kradfile-u are not.
curl --proto '=https' -sSfL --retry 3 -o src/kradfile.gz \
  https://www.edrdg.org/pub/Nihongo/kradfile.gz
# Tatoeba: the week's sentences, the Japanese-German links and the index of words in them.
mkdir -p src/tatoeba
for file in jpn_indices.tar.bz2 per_language/jpn/jpn-deu_links.tsv.bz2 \
  per_language/jpn/jpn_sentences_detailed.tsv.bz2 \
  per_language/eng/eng_sentences_detailed.tsv.bz2 \
  per_language/deu/deu_sentences_detailed.tsv.bz2; do
  curl --proto '=https' -sSfL --retry 3 -o "src/tatoeba/${file##*/}" \
    "https://downloads.tatoeba.org/exports/$file"
done
ls -l src src/tanos src/tatoeba
