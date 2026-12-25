package org.example.echo;

public class EchoArgs {
    public static void main(String[] args) {
        System.out.println("argc=" + args.length);
        for (String arg : args) {
            System.out.println("[" + arg + "]");
        }
    }
}
