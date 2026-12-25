#!/bin/sh
# Reference build for hard/jvm_args: the run configuration is the exec:exec
# <arguments> list in pom.xml: JVM options (-D..., one value containing spaces,
# --add-opens) then -classpath <classpath/> and the main class. The surefire
# argLine/systemPropertyVariables are for tests only.
set -eu
mkdir -p out/classes
javac -d out/classes src/main/java/com/acme/batch/BatchJob.java
exec java -Dapp.mode=production -Dapp.region=eu-west-1 '-Dapp.label=Nightly Batch #7' \
    --add-opens java.base/java.util=ALL-UNNAMED \
    -classpath out/classes com.acme.batch.BatchJob "$@"
