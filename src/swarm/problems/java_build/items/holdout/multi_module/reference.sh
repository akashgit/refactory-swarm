#!/bin/sh
# Reference build for holdout/multi_module: Maven reactor (core, app). core has
# a resource and a decoy main (CoreSelfCheck); the entry point is the
# exec-maven-plugin <mainClass> in app/pom.xml. Test sources are skipped.
set -eu
mkdir -p out/core out/app
javac -d out/core \
    core/src/main/java/com/shop/core/Money.java \
    core/src/main/java/com/shop/core/TaxTable.java \
    core/src/main/java/com/shop/core/Cart.java \
    core/src/main/java/com/shop/core/CoreSelfCheck.java
cp -R core/src/main/resources/. out/core/
javac -cp out/core -d out/app \
    app/src/main/java/com/shop/app/Checkout.java \
    app/src/main/java/com/shop/app/Receipt.java
exec java -cp out/app:out/core com.shop.app.Checkout "$@"
