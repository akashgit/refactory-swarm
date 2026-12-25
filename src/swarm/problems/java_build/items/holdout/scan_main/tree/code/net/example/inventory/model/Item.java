package net.example.inventory.model;

public final class Item {
    private final String sku;
    private final String name;
    private final int quantity;
    private final int priceCents;

    public Item(String sku, String name, int quantity, int priceCents) {
        this.sku = sku;
        this.name = name;
        this.quantity = quantity;
        this.priceCents = priceCents;
    }

    public String sku() {
        return sku;
    }

    public String name() {
        return name;
    }

    public int quantity() {
        return quantity;
    }

    public int priceCents() {
        return priceCents;
    }

    public long valueCents() {
        return (long) quantity * priceCents;
    }
}
