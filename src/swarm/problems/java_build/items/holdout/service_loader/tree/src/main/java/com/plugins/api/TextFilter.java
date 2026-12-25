package com.plugins.api;

/** Service interface; implementations are discovered with java.util.ServiceLoader. */
public interface TextFilter {
    String name();

    String apply(String input);
}
