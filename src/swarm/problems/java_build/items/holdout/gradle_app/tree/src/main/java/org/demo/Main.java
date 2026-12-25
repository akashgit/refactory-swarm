package org.demo;

import java.util.List;

public class Main {
    public static void main(String[] args) {
        Inventory inv = new Inventory();
        inv.add("apples", 12);
        inv.add("pears", 5);
        inv.add("plums", 30);
        inv.add("apples", 3);

        System.out.println("gradle-app 0.3.1");
        List<String> names = inv.names();
        for (String name : names) {
            System.out.println(name + ": " + inv.quantity(name));
        }
        System.out.println("total: " + inv.total());
    }
}
