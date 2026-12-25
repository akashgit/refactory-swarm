package com.example.messages;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.Properties;

public class MessagesApp {
    public static void main(String[] args) throws IOException {
        new MessagesApp().run();
    }

    private void run() throws IOException {
        Properties messages = new Properties();
        try (InputStream in = getClass().getResourceAsStream("/messages.properties")) {
            if (in == null) {
                System.err.println("messages.properties is not on the classpath");
                System.exit(1);
            }
            messages.load(in);
        }

        ClassLoader loader = Thread.currentThread().getContextClassLoader();
        try (InputStream in = loader.getResourceAsStream("text/banner.txt")) {
            if (in == null) {
                System.err.println("text/banner.txt is not on the classpath");
                System.exit(1);
            }
            BufferedReader reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
            String line;
            while ((line = reader.readLine()) != null) {
                System.out.println(line);
            }
        }

        int repeat = Integer.parseInt(messages.getProperty("greeting.repeat"));
        for (int i = 1; i <= repeat; i++) {
            System.out.println(i + ". " + messages.getProperty("greeting"));
        }
        System.out.println(messages.getProperty("farewell"));
    }
}
