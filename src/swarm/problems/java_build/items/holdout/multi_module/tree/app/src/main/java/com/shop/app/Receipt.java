package com.shop.app;

import com.shop.core.Cart;
import com.shop.core.Money;

final class Receipt {
    private Receipt() {}

    static String render(Cart cart) {
        StringBuilder b = new StringBuilder("RECEIPT\n");
        for (Cart.Line l : cart.lines()) {
            b.append(String.format(java.util.Locale.ROOT, "%-14s %2d x %8s = %9s%n",
                    l.name(), l.qty(), l.unitPrice(), l.subtotal()));
        }
        Money sub = cart.subtotal();
        Money tax = cart.tax();
        b.append(String.format(java.util.Locale.ROOT, "%-31s %9s%n", "subtotal", sub));
        b.append(String.format(java.util.Locale.ROOT, "%-31s %9s%n", "tax", tax));
        b.append(String.format(java.util.Locale.ROOT, "%-31s %9s", "TOTAL", sub.plus(tax)));
        return b.toString();
    }
}
