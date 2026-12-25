package com.plugins.app;

import com.plugins.api.TextFilter;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.ServiceLoader;

public class PluginHost {
    public static void main(String[] args) {
        String input = "Service Loader Demo";
        List<TextFilter> filters = new ArrayList<>();
        for (TextFilter f : ServiceLoader.load(TextFilter.class)) {
            filters.add(f);
        }
        filters.sort(Comparator.comparing(TextFilter::name));

        System.out.println("input: " + input);
        System.out.println("filters found: " + filters.size());
        String chained = input;
        for (TextFilter f : filters) {
            System.out.println("  " + f.name() + " -> " + f.apply(input));
            chained = f.apply(chained);
        }
        System.out.println("chained: " + chained);
    }
}
