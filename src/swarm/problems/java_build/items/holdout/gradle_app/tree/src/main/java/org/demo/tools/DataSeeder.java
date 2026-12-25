package org.demo.tools;

import org.demo.Inventory;

/** Maintenance utility, run manually by developers. Not the application entry point. */
public class DataSeeder {
    public static void main(String[] args) {
        Inventory inv = new Inventory();
        inv.add("seed-item", 1);
        System.out.println("DataSeeder: seeded " + inv.total() + " item(s)");
    }
}
