#!/bin/sh
# Downloads the sources into src/: JMdict with all languages, JMnedict, KANJIDIC2, Kanjium accents
# (current versions) and the JLPT word lists of tanos.co.uk from fixed snapshots in the Internet
# Archive (the site's CC BY licence is confirmed there, Kaiwa L-09; the snapshots keep the build
# reproducible). Every download is HTTPS, also after a redirect; EDRDG serves the files of its
# FTP host under www.edrdg.org, as ftp.edrdg.org has no certificate of its own.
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
fetch src/accents.txt \
  https://raw.githubusercontent.com/mifunetoshiro/kanjium/master/data/source_files/raw/accents.txt
for snap in 5:20200728231522 4:20200629172633 3:20200629172607 2:20200629172602 1:20200218172500; do
  level=${snap%%:*}
  fetch "src/tanos/n$level.html" \
    "https://web.archive.org/web/${snap#*:}id_/http://www.tanos.co.uk:80/jlpt/jlpt$level/vocab/"
done
ls -l src src/tanos
