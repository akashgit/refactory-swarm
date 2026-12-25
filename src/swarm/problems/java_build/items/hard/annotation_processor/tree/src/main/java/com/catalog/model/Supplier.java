package com.catalog.model;

import infogen.Describe;

@Describe
public class Supplier {
    private final String name;
    private final String country;

    public Supplier(String name, String country) {
        this.name = name;
        this.country = country;
    }

    public Object[] values() {
        return new Object[] {name, country};
    }
}
