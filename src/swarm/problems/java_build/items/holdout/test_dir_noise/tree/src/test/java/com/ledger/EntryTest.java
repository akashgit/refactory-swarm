package com.ledger;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

class EntryTest {
    @Test
    @DisplayName("records expose their components")
    void components() {
        Entry e = new Entry("2024-02-02", "Coffee", -450, "USD");
        assertEquals(-450, e.amountCents());
        assertEquals("USD", e.currency());
    }
}
