#!/bin/sh
# Reference build for hard/annotation_processor: lib/infogen-1.2.jar holds the
# @Describe annotation and a processor registered in META-INF/services; it
# generates com.catalog.model.*Fields, which the main code uses. JDK 23+ javac
# ignores class-path processors unless -proc:full (pom <proc>full</proc>) or
# -processorpath is given.
set -eu
mkdir -p out/classes out/generated
javac -proc:full -cp lib/infogen-1.2.jar -s out/generated -d out/classes \
    src/main/java/com/catalog/model/Product.java \
    src/main/java/com/catalog/model/Supplier.java \
    src/main/java/com/catalog/app/CatalogReport.java
exec java -cp out/classes:lib/infogen-1.2.jar com.catalog.app.CatalogReport "$@"
