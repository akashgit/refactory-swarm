package com.shop.app;

import com.shop.core.Cart;
import com.shop.core.Money;
import com.shop.core.TaxTable;

public class Checkout {
    public static void main(String[] args) {
        Cart cart = new Cart(new TaxTable())
                .add("Coffee beans", "food", Money.of(12, 49), 2)
                .add("Java in Depth", "books", Money.of(39, 0), 1)
                .add("USB cable", "electronics", Money.of(7, 99), 3);

        System.out.println(Receipt.render(cart));
    }
}
