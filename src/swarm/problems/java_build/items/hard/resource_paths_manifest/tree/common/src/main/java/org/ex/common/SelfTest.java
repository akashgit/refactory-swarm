package org.ex.common;

/** Library self-test; was the jar's entry point before the app module existed. */
public class SelfTest {
    public static void main(String[] args) throws Exception {
        System.out.println("fx-common self-test: USD rate " + new Rates().perEuro("USD"));
    }
}
