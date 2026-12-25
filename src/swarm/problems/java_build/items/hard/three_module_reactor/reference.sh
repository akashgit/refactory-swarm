#!/bin/sh
# Reference build for hard/three_module_reactor: modules app -> service -> model
# listed out of dependency order; each has resources; legacy-ui/ is commented
# out of <modules> (and duplicates org.fleet.service.MaintenancePlanner), so it
# is not built. Entry point: shade ManifestResourceTransformer in app/pom.xml.
set -eu
mkdir -p out/model out/service out/app
javac -d out/model model/src/main/java/org/fleet/model/Vehicle.java model/src/main/java/org/fleet/model/Limits.java
cp -R model/src/main/resources/. out/model/
javac -cp out/model -d out/service service/src/main/java/org/fleet/service/MaintenancePlanner.java
cp -R service/src/main/resources/. out/service/
javac -cp out/service:out/model -d out/app app/src/main/java/org/fleet/app/FleetReport.java
cp -R app/src/main/resources/. out/app/
exec java -cp out/app:out/service:out/model org.fleet.app.FleetReport "$@"
