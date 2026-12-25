package com.shop.core;

/** Smoke check for the core module; developers run it by hand. Not the shop entry point. */
public class CoreSelfCheck {
    public static void main(String[] args) {
        System.out.println("core self-check: tax(default)=" + new TaxTable().basisPoints("default"));
    }
}
