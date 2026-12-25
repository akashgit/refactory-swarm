package com.catalog.app;

import com.catalog.model.Product;
import com.catalog.model.ProductFields;
import com.catalog.model.Supplier;
import com.catalog.model.SupplierFields;
import java.util.List;

/** Uses the *Fields classes that infogen generates at compile time. */
public class CatalogReport {
    public static void main(String[] args) {
        print(ProductFields.LABEL, ProductFields.NAMES, ProductFields.TYPES,
                new Product("KB-101", "Mechanical keyboard", 8999, false).values());
        print(SupplierFields.LABEL, SupplierFields.NAMES, SupplierFields.TYPES,
                new Supplier("Keys & Co", "NL").values());
    }

    private static void print(String label, List<String> names, List<String> types, Object[] values) {
        System.out.println(label + " (" + names.size() + " fields)");
        for (int i = 0; i < names.size(); i++) {
            System.out.println("  " + names.get(i) + " : " + types.get(i) + " = " + values[i]);
        }
    }
}
