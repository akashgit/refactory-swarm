package com.acme.billing.rules;

/** Current pricing: 10% off for 10+ units, 5% off lines above 1000.00. */
public final class PricingRules {
    private PricingRules() {}

    public static final String VERSION = "2024.2";

    public static long lineTotal(int qty, int unitCents) {
        long gross = (long) qty * unitCents;
        if (qty >= 10) {
            return gross * 90 / 100;
        }
        if (gross > 100_000) {
            return gross * 95 / 100;
        }
        return gross;
    }
}
