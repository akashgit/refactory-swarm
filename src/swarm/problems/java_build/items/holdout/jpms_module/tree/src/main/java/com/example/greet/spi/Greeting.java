package com.example.greet.spi;

public interface Greeting {
    String language();

    String greet(String name);
}
