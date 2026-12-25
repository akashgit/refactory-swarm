package com.example.tool;

public class Launcher {
    public static void main(String[] args) {
        Inventory inventory = new Inventory();
        System.out.println("Inventory tool");
        System.out.println("items: " + inventory.count());
        System.out.println("total units: " + inventory.totalUnits());
        System.out.println("largest: " + inventory.largest());
    }
}
