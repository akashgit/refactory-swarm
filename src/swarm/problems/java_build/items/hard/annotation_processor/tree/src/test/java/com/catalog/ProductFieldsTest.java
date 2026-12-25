package com.catalog;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.catalog.model.ProductFields;
import org.junit.jupiter.api.Test;

class ProductFieldsTest {
    @Test
    void listsFieldsInDeclarationOrder() {
        assertEquals("sku", ProductFields.NAMES.get(0));
    }
}
