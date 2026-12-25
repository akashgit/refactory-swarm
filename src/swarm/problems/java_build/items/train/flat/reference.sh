#!/bin/sh
# Reference build for train/flat: one default-package file in the tree root.
# Run from inside a copy of tree/; "$@" are the program arguments.
set -eu
mkdir -p out/classes
javac -d out/classes Hello.java
exec java -cp out/classes Hello "$@"
