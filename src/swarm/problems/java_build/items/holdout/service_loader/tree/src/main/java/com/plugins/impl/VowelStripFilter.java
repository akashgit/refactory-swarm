package com.plugins.impl;

import com.plugins.api.TextFilter;

public class VowelStripFilter implements TextFilter {
    @Override
    public String name() {
        return "strip-vowels";
    }

    @Override
    public String apply(String input) {
        return input.replaceAll("[AEIOUaeiou]", "");
    }
}
