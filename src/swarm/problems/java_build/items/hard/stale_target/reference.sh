#!/bin/sh
# Reference build for hard/stale_target: the tree was handed over with a stale
# Maven target/ from version 0.9.0 (old classes, old greeter.properties, an old
# jar, and a generated GreeterInfo.java that now duplicates a hand-written
# class). A correct build ignores target/ completely.
set -eu
mkdir -p out/classes
javac -d out/classes src/main/java/com/acme/greeter/GreeterApp.java src/main/java/com/acme/greeter/GreeterInfo.java
cp -R src/main/resources/. out/classes/
exec java -cp out/classes com.acme.greeter.GreeterApp "$@"
