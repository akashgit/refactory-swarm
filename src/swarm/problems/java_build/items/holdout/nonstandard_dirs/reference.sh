#!/bin/sh
# Reference build for holdout/nonstandard_dirs: sources in java/, resources in
# res/ (README.md and pom.xml <sourceDirectory>/<resources>).
set -eu
mkdir -p out/classes
javac -d out/classes java/studio/colors/Rgb.java java/studio/colors/Palette.java java/studio/colors/ColorMixer.java
exec java -cp out/classes:res studio.colors.ColorMixer "$@"
