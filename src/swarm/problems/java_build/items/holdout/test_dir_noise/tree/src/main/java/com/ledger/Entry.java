package com.ledger;

public record Entry(String date, String description, long amountCents, String currency) {}
