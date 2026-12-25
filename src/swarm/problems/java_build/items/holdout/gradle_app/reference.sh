#!/bin/sh
# Reference build for holdout/gradle_app: Gradle (Groovy DSL) project; entry
# point from build.gradle `application { mainClass = 'org.demo.Main' }`.
# A second class (org.demo.tools.DataSeeder) also has main(); tests are skipped.
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/main/java/org/demo/Main.java \
    src/main/java/org/demo/Inventory.java \
    src/main/java/org/demo/tools/DataSeeder.java
exec java -cp out/classes org.demo.Main "$@"
