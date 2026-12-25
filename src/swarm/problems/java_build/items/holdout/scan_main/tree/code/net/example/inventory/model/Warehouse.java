package net.example.inventory.model;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;

public final class Warehouse {
    private final String code;
    private final List<Item> items = new ArrayList<>();

    public Warehouse(String code) {
        this.code = code;
    }

    /** The main warehouse, pre-stocked with demo data. */
    public static Warehouse mainWarehouse() {
        Warehouse w = new Warehouse("MAIN-01");
        w.add(new Item("B-200", "Bracket", 40, 325));
        w.add(new Item("A-100", "Anchor bolt", 250, 45));
        w.add(new Item("C-300", "Cable tie (100 pk)", 12, 899));
        w.add(new Item("D-400", "Drill bit set", 0, 2499));
        return w;
    }

    public void add(Item item) {
        items.add(item);
    }

    public String code() {
        return code;
    }

    public List<Item> itemsBySku() {
        List<Item> sorted = new ArrayList<>(items);
        sorted.sort(Comparator.comparing(Item::sku));
        return Collections.unmodifiableList(sorted);
    }
}
