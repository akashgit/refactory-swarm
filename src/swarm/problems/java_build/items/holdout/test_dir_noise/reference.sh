#!/bin/sh
# Reference build for holdout/test_dir_noise: entry point only in pom.xml
# <properties><exec.mainClass>; src/test/java needs junit/mockito/assertj
# (absent) and contains a decoy main (support.ManualRunner), so it is skipped.
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/main/java/com/ledger/Main.java \
    src/main/java/com/ledger/Entry.java \
    src/main/java/com/ledger/Rates.java \
    src/main/java/com/ledger/InMemoryRates.java \
    src/main/java/com/ledger/Ledger.java \
    src/main/java/com/ledger/format/Currency.java
exec java -cp out/classes com.ledger.Main "$@"
