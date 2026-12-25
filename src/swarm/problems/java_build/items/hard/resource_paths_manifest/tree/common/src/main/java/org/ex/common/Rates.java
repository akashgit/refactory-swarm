package org.ex.common;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.TreeMap;

/** Exchange rates (per 1 EUR) from the bundled "reference data/euro rates.csv". */
public final class Rates {
    public static final String RESOURCE = "/reference data/euro rates.csv";

    private final Map<String, BigDecimal> perEuro = new TreeMap<>();

    public Rates() throws IOException {
        try (InputStream in = Rates.class.getResourceAsStream(RESOURCE)) {
            if (in == null) {
                throw new IllegalStateException("resource not found: " + RESOURCE);
            }
            BufferedReader r = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
            String line;
            while ((line = r.readLine()) != null) {
                if (line.isBlank() || line.startsWith("currency")) {
                    continue;
                }
                String[] f = line.split(",");
                perEuro.put(f[0].trim(), new BigDecimal(f[1].trim()));
            }
        }
    }

    public BigDecimal perEuro(String currency) {
        BigDecimal r = perEuro.get(currency);
        if (r == null) {
            throw new IllegalArgumentException("no rate for " + currency);
        }
        return r;
    }
}
