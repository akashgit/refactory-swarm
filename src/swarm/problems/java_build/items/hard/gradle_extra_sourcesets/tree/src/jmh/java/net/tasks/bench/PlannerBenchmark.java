package net.tasks.bench;

import java.util.List;
import net.tasks.Planner;
import net.tasks.Task;
import org.openjdk.jmh.annotations.Benchmark;
import org.openjdk.jmh.annotations.Scope;
import org.openjdk.jmh.annotations.State;

@State(Scope.Benchmark)
public class PlannerBenchmark {
    private final List<Task> tasks = List.of(new Task("a", 1, List.of()), new Task("b", 1, List.of("a")));

    @Benchmark
    public List<Task> order() {
        return Planner.order(tasks);
    }
}
