package com.ledger.support;

import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import com.ledger.Rates;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

public final class TestFixtures {
    private TestFixtures() {}

    public static Rates parityRates() {
        Rates rates = mock(Rates.class);
        when(rates.toUsdPpm(org.mockito.ArgumentMatchers.anyString())).thenReturn(1_000_000L);
        return rates;
    }

    public static String sampleCsv() throws IOException {
        try (InputStream in = TestFixtures.class.getResourceAsStream("/fixtures/sample-ledger.csv")) {
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }
}
