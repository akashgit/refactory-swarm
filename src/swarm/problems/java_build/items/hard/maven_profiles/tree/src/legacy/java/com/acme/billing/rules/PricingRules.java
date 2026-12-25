package com.acme.billing.rules;

/** 2019 pricing: flat 2% off everything. Kept for re-running old invoices. */
public final class PricingRules {
    private PricingRules() {}

    public static final String VERSION = "2019.1";

    public static long lineTotal(int qty, int unitCents) {
        return (long) qty * unitCents * 98 / 100;
    }
}
