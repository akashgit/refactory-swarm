package com.ledger;

import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;

public final class Ledger {
    private final List<Entry> entries = new ArrayList<>();
    private final Rates rates;

    public Ledger(Rates rates) {
        this.rates = rates;
    }

    public void post(Entry e) {
        entries.add(e);
    }

    public List<Entry> entries() {
        return List.copyOf(entries);
    }

    public long inBase(Entry e) {
        long ppm = rates.toUsdPpm(e.currency());
        long scaled = e.amountCents() * ppm;
        return scaled >= 0 ? (scaled + 500_000) / 1_000_000 : -((-scaled + 500_000) / 1_000_000);
    }

    public long balance() {
        return entries.stream().mapToLong(this::inBase).sum();
    }

    public Entry largestExpense() {
        return entries.stream().filter(e -> e.amountCents() < 0)
                .min(Comparator.comparingLong(this::inBase))
                .orElseThrow();
    }
}
