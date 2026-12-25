package com.ledger;

/** Exchange rates to USD, expressed in parts per million. */
public interface Rates {
    long toUsdPpm(String currency);
}
