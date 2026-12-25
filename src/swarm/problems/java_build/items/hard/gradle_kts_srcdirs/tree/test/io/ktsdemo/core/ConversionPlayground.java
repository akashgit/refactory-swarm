package io.ktsdemo.core;

import org.junit.jupiter.api.Disabled;

/** Scratch entry point for trying conversions from the IDE. */
@Disabled
public class ConversionPlayground {
    public static void main(String[] args) {
        System.out.println("playground: " + new Units().convert(java.math.BigDecimal.TEN, "m", "ft"));
    }
}
