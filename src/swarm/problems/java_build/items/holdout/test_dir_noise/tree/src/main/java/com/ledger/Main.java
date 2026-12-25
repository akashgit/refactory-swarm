package com.ledger;

import com.ledger.format.Currency;

public class Main {
    public static void main(String[] args) {
        Ledger ledger = new Ledger(new InMemoryRates());
        ledger.post(new Entry("2024-01-03", "Opening balance", 250_000, "USD"));
        ledger.post(new Entry("2024-01-05", "Office rent", -120_000, "USD"));
        ledger.post(new Entry("2024-01-09", "Consulting (EU client)", 80_000, "EUR"));
        ledger.post(new Entry("2024-01-15", "Software licences", -15_999, "USD"));
        ledger.post(new Entry("2024-01-20", "Conference refund", 12_500, "GBP"));

        System.out.println("Ledger (base currency USD)");
        for (Entry e : ledger.entries()) {
            System.out.println(String.format(java.util.Locale.ROOT, "%s  %-24s %14s  -> %14s",
                    e.date(), e.description(), Currency.format(e.amountCents(), e.currency()),
                    Currency.format(ledger.inBase(e), "USD")));
        }
        System.out.println("balance: " + Currency.format(ledger.balance(), "USD"));
        System.out.println("largest expense: " + ledger.largestExpense().description());
    }
}
