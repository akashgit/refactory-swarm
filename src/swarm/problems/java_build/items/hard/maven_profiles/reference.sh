#!/bin/sh
# Reference build for hard/maven_profiles: the activeByDefault profile adds
# src/main/extra-java (build-helper add-source); the inactive legacy-rules
# profile would add src/legacy/java (duplicate PricingRules) and override
# exec.mainClass -- neither applies to a default build.
set -eu
mkdir -p out/classes
javac -d out/classes \
    src/main/java/com/acme/billing/InvoiceRun.java \
    src/main/extra-java/com/acme/billing/rules/PricingRules.java
exec java -cp out/classes com.acme.billing.InvoiceRun "$@"
