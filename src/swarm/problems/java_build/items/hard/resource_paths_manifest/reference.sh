#!/bin/sh
# Reference build for hard/resource_paths_manifest: entry point is the
# Main-Class of app/src/main/resources/META-INF/MANIFEST.MF (wired up through
# maven-jar-plugin <manifestFile> in app/pom.xml); common/ ships a decoy
# MANIFEST.MF. Resource paths contain spaces ("reference data/euro rates.csv",
# "templates/foot note.txt") and a non-ASCII file name ("templates/resume.txt" with
# accents); output contains non-ASCII text, so stdout is forced to UTF-8.
set -eu
mkdir -p out/common out/app
javac -d out/common common/src/main/java/org/ex/common/Rates.java common/src/main/java/org/ex/common/SelfTest.java
cp -R common/src/main/resources/. out/common/
javac -cp out/common -d out/app app/src/main/java/org/ex/app/Converter.java
cp -R app/src/main/resources/. out/app/
exec java -Dstdout.encoding=UTF-8 -cp out/app:out/common org.ex.app.Converter "$@"
