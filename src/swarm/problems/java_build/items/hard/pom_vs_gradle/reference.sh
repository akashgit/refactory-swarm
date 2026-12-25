#!/bin/sh
# Reference build for hard/pom_vs_gradle: pom.xml and build.gradle disagree
# (main class, release 11 vs toolchain 21, source dirs). README.md says the
# Gradle build is canonical: main sources are src/main/java + src/generated/java,
# entry point com.acme.cli.QuoteCli; the code needs Java 16+ (records,
# switch expressions), so the pom's --release 11 cannot compile it.
set -eu
mkdir -p out/classes
javac --release 21 -d out/classes \
    src/main/java/com/acme/QuoteMain.java \
    src/main/java/com/acme/core/Quote.java \
    src/main/java/com/acme/cli/QuoteCli.java \
    src/generated/java/com/acme/gen/RateTable.java
exec java -cp out/classes com.acme.cli.QuoteCli "$@"
