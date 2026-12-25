#!/bin/sh
# Reference build for train/resources: Maven layout; src/main/resources must be
# on the runtime classpath (copied next to the classes here).
set -eu
mkdir -p out/classes
javac -d out/classes src/main/java/com/example/messages/MessagesApp.java
cp -R src/main/resources/. out/classes/
exec java -cp out/classes com.example.messages.MessagesApp "$@"
