import java.util.List;

/** Prints non-ASCII text. This file is UTF-8 encoded. */
public class Greetings {
    public static void main(String[] args) {
        String headline = "naïve café — 日本語 ✓";
        System.out.println(headline);
        System.out.println("chars=" + headline.length()
                + " codepoints=" + headline.codePointCount(0, headline.length()));
        System.out.println("café equals caf\\u00e9: " + "café".equals("caf\u00e9"));

        List<String> hellos = List.of(
                "Grüß Gott",
                "Γειά σου κόσμε",
                "Привет, мир",
                "שלום עולם",
                "你好，世界",
                "안녕하세요");
        for (String h : hellos) {
            System.out.println(" * " + h + " (" + h.codePointCount(0, h.length()) + ")");
        }

        String rocket = "🚀";
        System.out.println("rocket " + rocket + " chars=" + rocket.length()
                + " codepoints=" + rocket.codePointCount(0, rocket.length())
                + " U+" + Integer.toHexString(rocket.codePointAt(0)).toUpperCase(java.util.Locale.ROOT));
        System.out.println("π ≈ 3.14159, € 9,99, ½ + ¼ = ¾");
    }
}
