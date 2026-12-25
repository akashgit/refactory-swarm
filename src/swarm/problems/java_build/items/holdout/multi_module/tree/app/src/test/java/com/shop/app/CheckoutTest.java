package com.shop.app;

import static org.junit.jupiter.api.Assertions.assertTrue;

import com.shop.core.Cart;
import com.shop.core.Money;
import com.shop.core.TaxTable;
import org.junit.jupiter.api.Test;

class CheckoutTest {
    @Test
    void receiptHasTotal() {
        Cart cart = new Cart(new TaxTable()).add("x", "books", Money.of(1, 0), 1);
        assertTrue(Receipt.render(cart).contains("TOTAL"));
    }
}
