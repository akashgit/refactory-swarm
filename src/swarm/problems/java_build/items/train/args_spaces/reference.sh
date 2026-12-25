#!/bin/sh
# Reference build for train/args_spaces: arguments must reach main() verbatim
# (spaces, '*', '$', quotes), i.e. always forwarded as "$@".
set -eu
mkdir -p out/classes
javac -d out/classes src/main/java/org/example/echo/EchoArgs.java
exec java -cp out/classes org.example.echo.EchoArgs "$@"
