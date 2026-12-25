package com.acme.app;

import com.acme.api.Formatter;
import com.acme.api.Formatters;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;

public class Main {
    public static void main(String[] args) throws IOException {
        Module app = Main.class.getModule();
        Module api = Formatter.class.getModule();
        System.out.println("app module: " + (app.isNamed() ? app.getName() : "<unnamed>"));
        System.out.println("api module: " + (api.isNamed() ? api.getName() : "<unnamed>"));
        System.out.println("api exports internal package: " + api.isExported("com.acme.api.internal"));

        String message;
        try (InputStream in = Main.class.getResourceAsStream("message.txt")) {
            if (in == null) {
                System.out.println("message.txt not found in module " + app.getName());
                return;
            }
            message = new String(in.readAllBytes(), StandardCharsets.UTF_8).strip();
        }
        for (Formatter f : Formatters.all()) {
            System.out.println(f.id() + ": " + f.format(message));
        }
    }
}
