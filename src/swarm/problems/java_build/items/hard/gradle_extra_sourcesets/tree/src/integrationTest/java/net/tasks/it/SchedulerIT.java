package net.tasks.it;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;

import net.tasks.Scheduler;
import org.junit.jupiter.api.Test;

class SchedulerIT {
    @Test
    void runsEndToEnd() {
        assertDoesNotThrow(() -> Scheduler.main(new String[0]));
    }

    /** Lets developers run the scenario without Gradle. */
    public static void main(String[] args) throws Exception {
        System.out.println("integration scenario starting");
        Scheduler.main(args);
    }
}
