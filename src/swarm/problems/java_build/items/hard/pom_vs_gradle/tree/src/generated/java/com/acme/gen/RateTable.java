// GENERATED from rates/2024-q3.csv by tools/gen-rates.py -- DO NOT EDIT.
package com.acme.gen;

public final class RateTable {
    private RateTable() {}

    public static final String VERSION = "2024-Q3";
    public static final int YOUNG_DRIVER_PERCENT = 135;
    public static final int SENIOR_PERCENT = 115;

    public static long baseCents(String plan) {
        return switch (plan) {
            case "basic" -> 42_000L;
            case "plus" -> 61_500L;
            case "premium" -> 88_000L;
            default -> throw new IllegalArgumentException(plan);
        };
    }
}
