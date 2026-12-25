package com.example.debug;

import com.example.tool.Inventory;

/** Developer scratch entry point; not the application's entry point. */
public class Main {
    public static void main(String[] args) {
        System.out.println("DEBUG MAIN: dumping raw inventory");
        System.out.println(new Inventory().raw());
    }
}
