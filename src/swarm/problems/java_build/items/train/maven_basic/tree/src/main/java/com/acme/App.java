package com.acme;

public class App {
    static final String VERSION = "1.0.0";

    public static void main(String[] args) {
        Calculator calc = new Calculator();
        System.out.println("Acme App v" + VERSION);
        System.out.println("sum(1..10) = " + calc.sumTo(10));
        System.out.println("factorial(10) = " + calc.factorial(10));
        System.out.println("isPrime(97) = " + calc.isPrime(97));
    }
}
