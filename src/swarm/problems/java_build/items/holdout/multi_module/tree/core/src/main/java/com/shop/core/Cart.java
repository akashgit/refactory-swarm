package com.shop.core;

import java.util.ArrayList;
import java.util.List;

public final class Cart {
    public record Line(String name, String category, Money unitPrice, int qty) {
        public Money subtotal() {
            return unitPrice.times(qty);
        }
    }

    private final List<Line> lines = new ArrayList<>();
    private final TaxTable taxes;

    public Cart(TaxTable taxes) {
        this.taxes = taxes;
    }

    public Cart add(String name, String category, Money unitPrice, int qty) {
        lines.add(new Line(name, category, unitPrice, qty));
        return this;
    }

    public List<Line> lines() {
        return List.copyOf(lines);
    }

    public Money subtotal() {
        Money m = new Money(0);
        for (Line l : lines) {
            m = m.plus(l.subtotal());
        }
        return m;
    }

    public Money tax() {
        Money m = new Money(0);
        for (Line l : lines) {
            m = m.plus(l.subtotal().percent(taxes.basisPoints(l.category())));
        }
        return m;
    }
}
