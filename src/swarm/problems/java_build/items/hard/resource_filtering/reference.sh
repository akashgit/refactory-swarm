#!/bin/sh
# Reference build for hard/resource_filtering: pom filters only **/*.properties
# (maven-resources-plugin default delimiters ${...} and @...@); everything else
# under src/main/resources is copied verbatim (templates/notes.txt contains
# ${project.name} placeholders that the program itself fills at runtime).
set -eu
mkdir -p out/classes/templates
javac -d out/classes src/main/java/com/relnotes/NotesCli.java
sed -e 's/${project.name}/Release Notes Generator/g' \
    -e 's/${project.version}/2.7.1/g' \
    -e 's/${release.channel}/stable/g' \
    -e 's/@project.artifactId@/relnotes-cli/g' \
    src/main/resources/build-info.properties > out/classes/build-info.properties
cp src/main/resources/templates/notes.txt out/classes/templates/notes.txt
exec java -cp out/classes com.relnotes.NotesCli "$@"
