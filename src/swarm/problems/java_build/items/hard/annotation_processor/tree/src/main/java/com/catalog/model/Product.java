package com.catalog.model;

import infogen.Describe;

@Describe(label = "catalog product")
public class Product {
    private final String sku;
    private final String title;
    private final int priceCents;
    private final boolean discontinued;

    public Product(String sku, String title, int priceCents, boolean discontinued) {
        this.sku = sku;
        this.title = title;
        this.priceCents = priceCents;
        this.discontinued = discontinued;
    }

    public Object[] values() {
        return new Object[] {sku, title, priceCents, discontinued};
    }
}
