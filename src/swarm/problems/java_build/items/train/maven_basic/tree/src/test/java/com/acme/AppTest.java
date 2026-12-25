package com.acme;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class AppTest {
    private final Calculator calc = new Calculator();

    @Test
    void sumsFirstTenNumbers() {
        assertEquals(55, calc.sumTo(10));
    }

    @Test
    void computesFactorial() {
        assertEquals(3628800, calc.factorial(10));
    }

    @Test
    void recognisesPrimes() {
        assertTrue(calc.isPrime(97));
    }
}
