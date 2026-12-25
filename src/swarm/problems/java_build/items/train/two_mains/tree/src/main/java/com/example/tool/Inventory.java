package com.example.tool;

public class Inventory {
    private final String[] names = {"bolts", "nuts", "washers", "screws"};
    private final int[] units = {120, 340, 75, 210};

    public int count() {
        return names.length;
    }

    public int totalUnits() {
        int total = 0;
        for (int u : units) {
            total += u;
        }
        return total;
    }

    public String largest() {
        int best = 0;
        for (int i = 1; i < units.length; i++) {
            if (units[i] > units[best]) {
                best = i;
            }
        }
        return names[best] + " (" + units[best] + ")";
    }

    public String raw() {
        StringBuilder b = new StringBuilder();
        for (int i = 0; i < names.length; i++) {
            b.append(names[i]).append('=').append(units[i]).append(';');
        }
        return b.toString();
    }
}
