package com.acme.core;

import com.acme.gen.RateTable;

public record Quote(String customer, int age, String plan) {
    public long premiumCents() {
        long base = RateTable.baseCents(plan);
        int factor = switch (Integer.signum(age - 25) + Integer.signum(age - 60)) {
            case -2 -> RateTable.YOUNG_DRIVER_PERCENT;
            case 2 -> RateTable.SENIOR_PERCENT;
            default -> 100;
        };
        return base * factor / 100;
    }
}
