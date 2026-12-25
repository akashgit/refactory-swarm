package net.example.inventory.app.cli;

import net.example.inventory.model.Item;
import net.example.inventory.model.Warehouse;
import net.example.inventory.util.Money;

public class StockReport {
    public static void main(String[] args) {
        Warehouse w = Warehouse.mainWarehouse();
        System.out.println("Stock report for " + w.code());
        long total = 0;
        int outOfStock = 0;
        for (Item item : w.itemsBySku()) {
            System.out.println(String.format(java.util.Locale.ROOT, "%-6s %-20s %4d @ %7s = %9s",
                    item.sku(), item.name(), item.quantity(),
                    Money.format(item.priceCents()), Money.format(item.valueCents())));
            total += item.valueCents();
            if (item.quantity() == 0) {
                outOfStock++;
            }
        }
        System.out.println("total value: " + Money.format(total));
        System.out.println("out of stock: " + outOfStock);
    }
}
