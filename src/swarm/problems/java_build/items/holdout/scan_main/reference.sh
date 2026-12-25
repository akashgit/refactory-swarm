#!/bin/sh
# Reference build for holdout/scan_main: no build files; sources live under
# code/ in nested packages and the only `public static void main` is in
# net.example.inventory.app.cli.StockReport (found by scanning).
set -eu
mkdir -p out/classes
javac -d out/classes \
    code/net/example/inventory/model/Item.java \
    code/net/example/inventory/model/Warehouse.java \
    code/net/example/inventory/util/Money.java \
    code/net/example/inventory/app/cli/StockReport.java
exec java -cp out/classes net.example.inventory.app.cli.StockReport "$@"
