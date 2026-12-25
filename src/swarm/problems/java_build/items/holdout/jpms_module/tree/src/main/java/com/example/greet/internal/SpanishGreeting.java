package com.example.greet.internal;

import com.example.greet.spi.Greeting;

public class SpanishGreeting implements Greeting {
    @Override
    public String language() {
        return "es";
    }

    @Override
    public String greet(String name) {
        return "Hola, " + name + "!";
    }
}
