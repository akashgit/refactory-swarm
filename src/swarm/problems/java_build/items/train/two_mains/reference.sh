#!/bin/sh
# Reference build for train/two_mains: two classes define main(); the entry
# point is the Main-Class in src/main/resources/META-INF/MANIFEST.MF.
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/main/java/com/example/debug/Main.java \
    src/main/java/com/example/tool/Launcher.java \
    src/main/java/com/example/tool/Inventory.java
jar --create --file out/app.jar --manifest src/main/resources/META-INF/MANIFEST.MF -C out/classes .
exec java -jar out/app.jar "$@"
