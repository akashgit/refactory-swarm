#!/bin/sh
# Reference build for hard/gradle_kts_srcdirs: Gradle Kotlin DSL; sourceSets
# put main code in src/ (package root), resources in resources/, tests in
# test/; entry point is application { mainClass.set("io.ktsdemo.cli.Launcher") }
# (io.ktsdemo.Main is a deprecated decoy).
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/io/ktsdemo/Main.java \
    src/io/ktsdemo/core/Units.java \
    src/io/ktsdemo/cli/Launcher.java
exec java -cp out/classes:resources io.ktsdemo.cli.Launcher "$@"
