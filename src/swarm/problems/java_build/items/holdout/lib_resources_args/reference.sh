#!/bin/sh
# Reference build for holdout/lib_resources_args: two vendored jars in libs/
# (fmttable depends on fmtcore and carries its own resource), app resources in
# src/main/resources, and arguments with spaces/'*'/'&'.
set -eu
mkdir -p out/classes
javac -cp libs/fmtcore-2.1.jar:libs/fmttable-2.1.jar -d out/classes src/main/java/com/acme/report/ReportMain.java
cp -R src/main/resources/. out/classes/
exec java -cp out/classes:libs/fmtcore-2.1.jar:libs/fmttable-2.1.jar com.acme.report.ReportMain "$@"
