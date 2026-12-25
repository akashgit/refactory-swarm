#!/bin/sh
# Reference build for holdout/modern_syntax: records, sealed interfaces,
# pattern-matching switch (record patterns, guards, case null), text blocks.
# Needs --release >= 21 (pom: maven.compiler.release=21); 8/11/17 fail.
set -eu
mkdir -p out/classes
javac --release 21 -d out/classes src/main/java/dev/shapes/Shape.java src/main/java/dev/shapes/ShapesDemo.java
exec java -cp out/classes dev.shapes.ShapesDemo "$@"
