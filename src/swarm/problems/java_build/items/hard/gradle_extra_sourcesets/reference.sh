#!/bin/sh
# Reference build for hard/gradle_extra_sourcesets: only the main source set
# (src/main/java + src/main/resources) belongs to the app. buildSrc/ (Gradle
# plugin code, needs gradle-api), src/test, src/integrationTest (decoy main)
# and src/jmh must not be compiled. Entry point: application { mainClass }.
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/main/java/net/tasks/Task.java \
    src/main/java/net/tasks/Planner.java \
    src/main/java/net/tasks/Scheduler.java
exec java -cp out/classes:src/main/resources net.tasks.Scheduler "$@"
