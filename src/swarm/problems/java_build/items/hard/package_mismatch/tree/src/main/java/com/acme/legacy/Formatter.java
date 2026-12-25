package com.acme.legacy;

/** The 0.1 formatter: whole currency units, no grouping. */
public final class Formatter {
    private Formatter() {}

    public static String format(long cents) {
        return (cents / 100) + " EUR";
    }
}
