package io.ktsdemo.cli;

import io.ktsdemo.core.Units;
import java.math.BigDecimal;

public class Launcher {
    public static void main(String[] args) {
        Units units = new Units();
        String[][] jobs = {
            {"26.2", "mi", "km"},
            {"100", "ft", "m"},
            {"1", "lb", "g"},
            {"3", "kg", "oz"},
        };
        System.out.println("unit-converter 1.4.0");
        for (String[] job : jobs) {
            BigDecimal result = units.convert(new BigDecimal(job[0]), job[1], job[2]);
            System.out.println(job[0] + " " + job[1] + " = " + result.toPlainString() + " " + job[2]);
        }
    }
}
