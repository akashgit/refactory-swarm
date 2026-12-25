package com.ledger.format;

import java.util.Locale;

public final class Currency {
    private Currency() {}

    public static String format(long cents, String code) {
        String sign = cents < 0 ? "-" : "";
        long abs = Math.abs(cents);
        String units = String.format(Locale.ROOT, "%,d", abs / 100);
        return String.format(Locale.ROOT, "%s%s.%02d %s", sign, units, abs % 100, code);
    }
}
