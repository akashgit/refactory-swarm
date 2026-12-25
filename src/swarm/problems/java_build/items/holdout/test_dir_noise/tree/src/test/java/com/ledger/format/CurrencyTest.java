package com.ledger.format;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

class CurrencyTest {
    @ParameterizedTest
    @CsvSource({"0, 0.00 USD", "123456, '1,234.56 USD'", "-5, -0.05 USD"})
    void formats(long cents, String expected) {
        assertEquals(expected, Currency.format(cents, "USD"));
    }
}
