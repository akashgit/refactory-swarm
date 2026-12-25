package net.tasks;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeSet;

/** Deterministic topological ordering (ties broken alphabetically). */
public final class Planner {
    private Planner() {}

    public static List<Task> order(List<Task> tasks) {
        Map<String, Task> byName = new LinkedHashMap<>();
        for (Task t : tasks) {
            byName.put(t.name(), t);
        }
        Map<String, Integer> pending = new LinkedHashMap<>();
        for (Task t : tasks) {
            pending.put(t.name(), t.dependsOn().size());
        }
        TreeSet<String> ready = new TreeSet<>();
        pending.forEach((name, n) -> {
            if (n == 0) {
                ready.add(name);
            }
        });
        List<Task> out = new ArrayList<>();
        while (!ready.isEmpty()) {
            String next = ready.pollFirst();
            out.add(byName.get(next));
            for (Task t : tasks) {
                if (t.dependsOn().contains(next) && pending.merge(t.name(), -1, Integer::sum) == 0) {
                    ready.add(t.name());
                }
            }
        }
        if (out.size() != tasks.size()) {
            throw new IllegalStateException("dependency cycle");
        }
        return out;
    }
}
