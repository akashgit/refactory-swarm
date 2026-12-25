package net.tasks;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import org.junit.jupiter.api.Test;

class PlannerTest {
    @Test
    void ordersDependenciesFirst() {
        List<Task> order = Planner.order(List.of(new Task("b", 1, List.of("a")), new Task("a", 1, List.of())));
        assertEquals("a", order.get(0).name());
    }
}
