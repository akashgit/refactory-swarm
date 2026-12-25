package com.acme.greeter;

import java.io.IOException;
import java.io.InputStream;
import java.util.Properties;

public class GreeterApp {
    public static void main(String[] args) throws IOException {
        Properties p = new Properties();
        try (InputStream in = GreeterApp.class.getResourceAsStream("/greeter.properties")) {
            if (in == null) {
                throw new IllegalStateException("greeter.properties missing from classpath");
            }
            p.load(in);
        }
        System.out.println(GreeterInfo.describe());
        String who = args.length == 0 ? "world" : String.join(" & ", args);
        System.out.println(p.getProperty("greeting") + ", " + who + p.getProperty("punctuation"));
    }
}
