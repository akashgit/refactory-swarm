/**
 * Greeting application packaged as a named module. Greeting providers are
 * declared here (not in META-INF/services).
 */
module com.example.greet {
    exports com.example.greet.spi;

    uses com.example.greet.spi.Greeting;

    provides com.example.greet.spi.Greeting with
            com.example.greet.internal.EnglishGreeting,
            com.example.greet.internal.SpanishGreeting,
            com.example.greet.internal.GermanGreeting;
}
