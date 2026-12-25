#!/bin/sh
# Reference build for holdout/latin1_source: sources are ISO-8859-1
# (pom: project.build.sourceEncoding). javac's default (UTF-8) rejects them
# with "unmappable character"; output must still be UTF-8.
set -eu
mkdir -p out/classes
javac -encoding ISO-8859-1 -d out/classes src/main/java/de/beispiel/Gruss.java src/main/java/de/beispiel/Woerter.java
exec java -Dstdout.encoding=UTF-8 -cp out/classes de.beispiel.Gruss "$@"
