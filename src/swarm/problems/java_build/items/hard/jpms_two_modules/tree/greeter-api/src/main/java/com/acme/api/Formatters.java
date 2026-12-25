package com.acme.api;

import com.acme.api.internal.Registry;
import java.util.List;
import java.util.ServiceLoader;

public final class Formatters {
    private Formatters() {}

    /** All Formatter providers visible to this module, sorted by id. */
    public static List<Formatter> all() {
        return Registry.sorted(ServiceLoader.load(Formatter.class).stream()
                .map(ServiceLoader.Provider::get)
                .toList());
    }
}
