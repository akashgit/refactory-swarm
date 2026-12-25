package com.acme.batch;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class BatchJobTest {
    @Test
    void runsInTestMode() {
        assertEquals("test", System.getProperty("app.mode"));
    }
}
