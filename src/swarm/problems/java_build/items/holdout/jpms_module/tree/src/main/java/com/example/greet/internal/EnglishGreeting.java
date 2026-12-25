package com.example.greet.internal;

import com.example.greet.spi.Greeting;

public class EnglishGreeting implements Greeting {
    @Override
    public String language() {
        return "en";
    }

    @Override
    public String greet(String name) {
        return "Hello, " + name + "!";
    }
}
