package com.ledger;

import java.util.Map;

public final class InMemoryRates implements Rates {
    private static final Map<String, Long> PPM = Map.of(
            "USD", 1_000_000L,
            "EUR", 1_085_000L,
            "GBP", 1_270_000L);

    @Override
    public long toUsdPpm(String currency) {
        Long ppm = PPM.get(currency);
        if (ppm == null) {
            throw new IllegalArgumentException("unknown currency " + currency);
        }
        return ppm;
    }
}
