package com.acme.cli;

import com.acme.core.Quote;
import com.acme.gen.RateTable;
import java.util.List;
import java.util.Locale;

public class QuoteCli {
    public static void main(String[] args) {
        System.out.println("quote-engine 2.0 (rate table " + RateTable.VERSION + ")");
        List<Quote> quotes = List.of(
                new Quote("R. Alvarez", 22, "basic"),
                new Quote("M. Chen", 41, "plus"),
                new Quote("J. Okafor", 67, "premium"));
        for (Quote q : quotes) {
            long c = q.premiumCents();
            System.out.println(String.format(Locale.ROOT, "%-12s age %2d %-8s %8d.%02d",
                    q.customer(), q.age(), q.plan(), c / 100, c % 100));
        }
    }
}
