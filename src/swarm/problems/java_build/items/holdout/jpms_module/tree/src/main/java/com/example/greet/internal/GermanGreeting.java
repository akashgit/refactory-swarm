package com.example.greet.internal;

import com.example.greet.spi.Greeting;

public class GermanGreeting implements Greeting {
    @Override
    public String language() {
        return "de";
    }

    @Override
    public String greet(String name) {
        return "Hallo, " + name + "!";
    }
}
