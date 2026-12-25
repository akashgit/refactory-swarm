package com.acme.report.text;

import java.util.Locale;

public final class Formatter {
    private final int width;

    public Formatter(int width) {
        this.width = width;
    }

    public String row(String label, long cents) {
        String amount = String.format(Locale.ROOT, "%,.2f", cents / 100.0);
        return String.format(Locale.ROOT, "%-" + width + "s%14s", label, amount);
    }
}
