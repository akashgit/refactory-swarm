package com.shop.core;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.Properties;

/** Tax rates (in basis points) loaded from tax-rates.properties next to this class. */
public final class TaxTable {
    private final Properties rates = new Properties();

    public TaxTable() {
        try (InputStream in = TaxTable.class.getResourceAsStream("tax-rates.properties")) {
            if (in == null) {
                throw new IllegalStateException("tax-rates.properties not found on classpath");
            }
            rates.load(in);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public int basisPoints(String category) {
        return Integer.parseInt(rates.getProperty(category, rates.getProperty("default")));
    }
}
