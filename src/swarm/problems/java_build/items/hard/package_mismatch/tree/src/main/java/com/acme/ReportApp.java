package com.acme.report;

import com.acme.report.text.Formatter;

public class ReportApp {
    public static void main(String[] args) {
        String[] regions = {"North", "South", "East", "West"};
        long[] sales = {1_250_000, 980_500, 1_730_250, 640_000};
        Formatter fmt = new Formatter(12);
        System.out.println("Sales report 0.4.0");
        long total = 0;
        for (int i = 0; i < regions.length; i++) {
            System.out.println(fmt.row(regions[i], sales[i]));
            total += sales[i];
        }
        System.out.println(fmt.row("TOTAL", total));
        System.out.println("legacy format: " + com.acme.legacy.Formatter.format(total));
    }
}
