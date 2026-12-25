package com.acme.greeter;

import java.io.IOException;
import java.io.InputStream;
import java.util.Properties;

public class GreeterApp {
    public static void main(String[] args) throws IOException {
        Properties p = new Properties();
        try (InputStream in = GreeterApp.class.getResourceAsStream("/greeter.properties")) {
            p.load(in);
        }
        System.out.println(GreeterInfo.describe());
        System.out.println(p.getProperty("greeting") + " " + (args.length == 0 ? "world" : args[0]));
    }
}
