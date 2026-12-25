#!/bin/sh
# Reference build for train/maven_basic: Maven layout, main class from the
# maven-jar-plugin <mainClass>; src/test/java is NOT compiled (no junit jar).
set -eu
mkdir -p out/classes
javac -d out/classes src/main/java/com/acme/App.java src/main/java/com/acme/Calculator.java
exec java -cp out/classes com.acme.App "$@"
