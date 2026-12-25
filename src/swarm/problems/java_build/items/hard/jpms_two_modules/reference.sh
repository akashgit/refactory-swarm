#!/bin/sh
# Reference build for hard/jpms_two_modules: Maven modules greeter-api
# (module com.acme.api) and greeter-app (module com.acme.app, requires
# com.acme.api, provides its Formatter implementations). Runs on the module
# path; the app's resource must live inside the com.acme.app module output.
set -eu
mkdir -p out/mods/com.acme.api out/mods/com.acme.app
javac -d out/mods/com.acme.api \
    greeter-api/src/main/java/module-info.java \
    greeter-api/src/main/java/com/acme/api/Formatter.java \
    greeter-api/src/main/java/com/acme/api/Formatters.java \
    greeter-api/src/main/java/com/acme/api/internal/Registry.java
javac --module-path out/mods -d out/mods/com.acme.app \
    greeter-app/src/main/java/module-info.java \
    greeter-app/src/main/java/com/acme/app/Main.java \
    greeter-app/src/main/java/com/acme/app/fmt/BoxFormatter.java \
    greeter-app/src/main/java/com/acme/app/fmt/ShoutFormatter.java
cp -R greeter-app/src/main/resources/. out/mods/com.acme.app/
exec java --module-path out/mods --module com.acme.app/com.acme.app.Main "$@"
