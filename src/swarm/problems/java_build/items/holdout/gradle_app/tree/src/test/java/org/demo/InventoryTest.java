package org.demo;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

class InventoryTest {
    @Test
    void mergesQuantities() {
        Inventory inv = new Inventory();
        inv.add("a", 1);
        inv.add("a", 2);
        assertEquals(3, inv.quantity("a"));
    }
}
