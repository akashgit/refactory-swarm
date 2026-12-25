package com.example.greet;

import com.example.greet.spi.Greeting;
import java.util.Comparator;
import java.util.List;
import java.util.ServiceLoader;

public class Main {
    public static void main(String[] args) {
        Module module = Main.class.getModule();
        System.out.println("module: " + (module.isNamed() ? module.getName() : "<unnamed>"));

        List<Greeting> greetings = ServiceLoader.load(Greeting.class).stream()
                .map(ServiceLoader.Provider::get)
                .sorted(Comparator.comparing(Greeting::language))
                .toList();
        System.out.println("providers: " + greetings.size());
        String name = args.length > 0 ? String.join(" ", args) : "modules";
        for (Greeting g : greetings) {
            System.out.println(g.language() + ": " + g.greet(name));
        }
    }
}
