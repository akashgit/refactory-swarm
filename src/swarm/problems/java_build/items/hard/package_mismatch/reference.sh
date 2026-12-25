#!/bin/sh
# Reference build for hard/package_mismatch: directories do not match package
# declarations (com/acme/ReportApp.java is package com.acme.report;
# com/acme/report/Formatter.java is package com.acme.report.text) and two
# classes are named Formatter. Entry point from exec-maven-plugin <mainClass>;
# com.acme.report.tools.Regenerate is a decoy main.
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/main/java/com/acme/ReportApp.java \
    src/main/java/com/acme/report/Formatter.java \
    src/main/java/com/acme/legacy/Formatter.java \
    src/main/java/com/acme/report/tools/Regenerate.java
exec java -cp out/classes com.acme.report.ReportApp "$@"
