# quote-engine

Prices insurance quotes.

## Building

**The Gradle build (`build.gradle`) is canonical.** `pom.xml` is only kept for
the old Jenkins job and is out of date: it still points at the 1.x entry point
and does not know about `src/generated/java` (constants generated from the rate
tables, checked in).

Entry point: see `application.mainClass` in `build.gradle`.
