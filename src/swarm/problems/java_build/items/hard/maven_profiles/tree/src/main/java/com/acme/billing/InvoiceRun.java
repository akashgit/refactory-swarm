package com.acme.billing;

import com.acme.billing.rules.PricingRules;

public class InvoiceRun {
    public static void main(String[] args) {
        int[][] orders = {{3, 1999}, {12, 450}, {1, 129900}};
        System.out.println("billing 5.2.0 using rules " + PricingRules.VERSION);
        long total = 0;
        for (int[] o : orders) {
            long line = PricingRules.lineTotal(o[0], o[1]);
            total += line;
            System.out.println(String.format(java.util.Locale.ROOT, "%3d x %8.2f -> %9.2f",
                    o[0], o[1] / 100.0, line / 100.0));
        }
        System.out.println(String.format(java.util.Locale.ROOT, "invoice total: %.2f", total / 100.0));
    }
}
