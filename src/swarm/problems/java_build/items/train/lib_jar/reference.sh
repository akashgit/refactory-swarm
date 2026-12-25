#!/bin/sh
# Reference build for train/lib_jar: vendored lib/textutil-1.0.jar must be on
# both the compile and the runtime classpath.
set -eu
mkdir -p out/classes
javac -cp lib/textutil-1.0.jar -d out/classes src/main/java/com/example/report/WordReport.java
exec java -cp out/classes:lib/textutil-1.0.jar com.example.report.WordReport "$@"
