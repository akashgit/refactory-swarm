package net.example.inventory.util;

public final class Money {
    private Money() {}

    public static String format(long cents) {
        return String.format(java.util.Locale.ROOT, "%d.%02d", cents / 100, cents % 100);
    }
}
