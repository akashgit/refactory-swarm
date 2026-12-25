#!/bin/sh
# Reference build for holdout/jpms_module: src/main/java/module-info.java
# declares module com.example.greet, and its ServiceLoader providers are
# declared only via `provides ... with` in module-info. The program must run
# as a named module on the module path; on the class path module-info is
# ignored, so no providers are found and the module is <unnamed>.
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/main/java/module-info.java \
    src/main/java/com/example/greet/Main.java \
    src/main/java/com/example/greet/spi/Greeting.java \
    src/main/java/com/example/greet/internal/EnglishGreeting.java \
    src/main/java/com/example/greet/internal/SpanishGreeting.java \
    src/main/java/com/example/greet/internal/GermanGreeting.java
exec java --module-path out/classes --module com.example.greet/com.example.greet.Main "$@"
