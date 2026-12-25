package io.ktsdemo.core;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Properties;

/** Conversion factors to SI base units, loaded from io/ktsdemo/units.properties. */
public final class Units {
    private final Properties factors = new Properties();

    public Units() {
        try (InputStream in = Units.class.getResourceAsStream("/io/ktsdemo/units.properties")) {
            if (in == null) {
                throw new IllegalStateException("io/ktsdemo/units.properties not on classpath");
            }
            factors.load(in);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public BigDecimal convert(BigDecimal value, String from, String to) {
        BigDecimal base = value.multiply(factor(from));
        return base.divide(factor(to), 4, RoundingMode.HALF_UP).stripTrailingZeros();
    }

    private BigDecimal factor(String unit) {
        String f = factors.getProperty(unit);
        if (f == null) {
            throw new IllegalArgumentException("unknown unit: " + unit);
        }
        return new BigDecimal(f);
    }
}
