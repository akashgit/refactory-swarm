package com.shop.core;

/** Amount of money in cents. */
public record Money(long cents) {
    public static Money of(long units, int cents) {
        return new Money(units * 100 + cents);
    }

    public Money plus(Money other) {
        return new Money(cents + other.cents);
    }

    public Money times(int n) {
        return new Money(cents * n);
    }

    /** Percentage with half-up rounding to whole cents. */
    public Money percent(int basisPoints) {
        return new Money((cents * basisPoints + 5000) / 10000);
    }

    @Override
    public String toString() {
        return String.format(java.util.Locale.ROOT, "$%d.%02d", cents / 100, cents % 100);
    }
}
