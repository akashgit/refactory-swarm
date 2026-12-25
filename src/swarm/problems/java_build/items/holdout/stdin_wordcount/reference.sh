#!/bin/sh
# Reference build for holdout/stdin_wordcount: the program reads all of stdin,
# so the build must not consume stdin and must hand it to the java process.
# Main class from exec-maven-plugin <mainClass>.
set -eu
mkdir -p out/classes
javac -d out/classes src/main/java/io/github/wc/WordCount.java src/main/java/io/github/wc/Tokenizer.java
exec java -cp out/classes io.github.wc.WordCount "$@"
