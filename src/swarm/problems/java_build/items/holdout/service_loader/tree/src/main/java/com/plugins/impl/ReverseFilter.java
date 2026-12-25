package com.plugins.impl;

import com.plugins.api.TextFilter;

public class ReverseFilter implements TextFilter {
    @Override
    public String name() {
        return "reverse";
    }

    @Override
    public String apply(String input) {
        return new StringBuilder(input).reverse().toString();
    }
}
