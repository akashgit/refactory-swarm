package com.shop.core;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class MoneyTest {
    @Test
    void formatsCents() {
        assertEquals("$3.05", Money.of(3, 5).toString());
    }

    @Test
    void roundsPercentHalfUp() {
        assertEquals(new Money(13), new Money(250).percent(500));
    }
}
