Sources for the prebuilt jars and stale build outputs that ship inside the Java items
(e.g. `items/hard/annotation_processor/tree/lib/infogen-1.2.jar`, the stale 0.9.0 build in
`items/hard/stale_target`). Kept so the items can be rebuilt; the grader never reads this
directory. Compiled classes and jars are omitted (they are build outputs).
