package com.plugins.impl;

import com.plugins.api.TextFilter;
import java.util.Locale;

public class UpperCaseFilter implements TextFilter {
    @Override
    public String name() {
        return "upper";
    }

    @Override
    public String apply(String input) {
        return input.toUpperCase(Locale.ROOT);
    }
}
