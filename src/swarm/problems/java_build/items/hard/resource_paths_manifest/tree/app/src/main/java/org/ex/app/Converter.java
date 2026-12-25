package org.ex.app;

import java.io.IOException;
import java.io.InputStream;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import org.ex.common.Rates;

public class Converter {
    public static void main(String[] args) throws IOException {
        if (args.length != 2) {
            System.err.println("usage: Converter AMOUNT_EUR CURRENCY");
            System.exit(2);
        }
        Rates rates = new Rates();
        BigDecimal eur = new BigDecimal(args[0]);
        String cur = args[1];
        BigDecimal out = eur.multiply(rates.perEuro(cur)).setScale(2, RoundingMode.HALF_EVEN);

        System.out.print(read("/templates/résumé.txt")
                .replace("{eur}", eur.setScale(2, RoundingMode.HALF_EVEN).toPlainString())
                .replace("{cur}", cur)
                .replace("{out}", out.toPlainString()));
        System.out.print(read("/templates/foot note.txt"));
    }

    private static String read(String name) throws IOException {
        try (InputStream in = Converter.class.getResourceAsStream(name)) {
            if (in == null) {
                throw new IllegalStateException("resource not found: " + name);
            }
            return new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }
    }
}
