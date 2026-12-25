package io.ktsdemo.core;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.math.BigDecimal;
import org.junit.jupiter.api.Test;

class UnitsTest {
    @Test
    void kilometresToMetres() {
        assertEquals(new BigDecimal("1000"), new Units().convert(BigDecimal.ONE, "km", "m"));
    }
}
