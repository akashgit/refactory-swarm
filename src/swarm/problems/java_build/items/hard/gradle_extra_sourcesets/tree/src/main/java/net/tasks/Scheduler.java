package net.tasks;

import java.io.IOException;
import java.io.InputStream;
import java.util.List;
import java.util.Properties;

public class Scheduler {
    public static void main(String[] args) throws IOException {
        Properties cfg = new Properties();
        try (InputStream in = Scheduler.class.getResourceAsStream("/scheduler.properties")) {
            if (in == null) {
                throw new IllegalStateException("scheduler.properties missing from classpath");
            }
            cfg.load(in);
        }
        int startMinute = Integer.parseInt(cfg.getProperty("start.minute"));
        List<Task> tasks = List.of(
                new Task("deploy", 10, List.of("test", "package")),
                new Task("compile", 4, List.of()),
                new Task("package", 3, List.of("compile")),
                new Task("lint", 2, List.of()),
                new Task("test", 7, List.of("compile", "lint")));
        System.out.println(cfg.getProperty("title"));
        int clock = startMinute;
        for (Task t : Planner.order(tasks)) {
            System.out.println(String.format(java.util.Locale.ROOT, "%02d:%02d %-8s (%d min)",
                    clock / 60, clock % 60, t.name(), t.minutes()));
            clock += t.minutes();
        }
        System.out.println(String.format(java.util.Locale.ROOT, "done at %02d:%02d", clock / 60, clock % 60));
    }
}
