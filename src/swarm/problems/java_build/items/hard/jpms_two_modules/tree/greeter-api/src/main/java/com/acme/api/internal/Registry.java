package com.acme.api.internal;

import com.acme.api.Formatter;
import java.util.Comparator;
import java.util.List;

/** Not exported from com.acme.api. */
public final class Registry {
    private Registry() {}

    public static List<Formatter> sorted(List<Formatter> in) {
        return in.stream().sorted(Comparator.comparing(Formatter::id)).toList();
    }
}
