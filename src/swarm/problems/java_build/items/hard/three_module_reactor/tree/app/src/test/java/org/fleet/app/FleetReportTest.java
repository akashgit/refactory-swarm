package org.fleet.app;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;

import org.junit.jupiter.api.Test;

class FleetReportTest {
    @Test
    void runs() {
        assertDoesNotThrow(() -> FleetReport.main(new String[0]));
    }
}
