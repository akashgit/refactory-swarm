package com.ledger;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

@ExtendWith(MockitoExtension.class)
class LedgerTest {
    @Mock
    Rates rates;

    Ledger ledger;

    @BeforeEach
    void setUp() {
        ledger = new Ledger(rates);
    }

    @Test
    void convertsWithRates() {
        when(rates.toUsdPpm(anyString())).thenReturn(2_000_000L);
        ledger.post(new Entry("2024-01-01", "x", 100, "XYZ"));
        assertEquals(200, ledger.balance());
        verify(rates).toUsdPpm("XYZ");
    }
}
