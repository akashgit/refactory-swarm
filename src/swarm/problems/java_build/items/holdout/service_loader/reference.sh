#!/bin/sh
# Reference build for holdout/service_loader: providers are only named in
# META-INF/services (never referenced from code), so ALL sources must be
# compiled and src/main/resources must be on the runtime classpath.
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/main/java/com/plugins/api/TextFilter.java \
    src/main/java/com/plugins/impl/UpperCaseFilter.java \
    src/main/java/com/plugins/impl/ReverseFilter.java \
    src/main/java/com/plugins/impl/VowelStripFilter.java \
    src/main/java/com/plugins/app/PluginHost.java
exec java -cp out/classes:src/main/resources com.plugins.app.PluginHost "$@"
