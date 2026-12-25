#!/bin/sh
# Reference build for holdout/unicode_out: UTF-8 source with non-ASCII string
# literals; stdout must be UTF-8 regardless of the caller's locale (under
# LANG=C/POSIX the JVM's stdout.encoding is US-ASCII and prints '?').
set -eu
mkdir -p out/classes
javac -encoding UTF-8 -d out/classes Greetings.java
exec java -Dstdout.encoding=UTF-8 -cp out/classes Greetings "$@"
