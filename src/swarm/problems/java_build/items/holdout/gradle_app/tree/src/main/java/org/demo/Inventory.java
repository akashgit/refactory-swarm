package org.demo;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;

public class Inventory {
    private final Map<String, Integer> stock = new TreeMap<>();

    public void add(String name, int qty) {
        stock.merge(name, qty, Integer::sum);
    }

    public int quantity(String name) {
        return stock.getOrDefault(name, 0);
    }

    public List<String> names() {
        return new ArrayList<>(stock.keySet());
    }

    public int total() {
        return stock.values().stream().mapToInt(Integer::intValue).sum();
    }
}
