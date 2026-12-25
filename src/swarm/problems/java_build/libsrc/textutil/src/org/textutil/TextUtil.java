package org.textutil;

/** Small string helpers, packaged as textutil-1.0.jar. */
public final class TextUtil {
    private TextUtil() {}

    public static String reverse(String s) {
        return new StringBuilder(s).reverse().toString();
    }

    public static String titleCase(String s) {
        StringBuilder out = new StringBuilder(s.length());
        boolean startOfWord = true;
        for (char c : s.toCharArray()) {
            if (Character.isWhitespace(c)) {
                startOfWord = true;
                out.append(c);
            } else if (startOfWord) {
                out.append(Character.toUpperCase(c));
                startOfWord = false;
            } else {
                out.append(Character.toLowerCase(c));
            }
        }
        return out.toString();
    }

    public static String padRight(String s, int width, char fill) {
        StringBuilder out = new StringBuilder(s);
        while (out.length() < width) {
            out.append(fill);
        }
        return out.toString();
    }

    public static String repeat(char c, int n) {
        return String.valueOf(c).repeat(Math.max(0, n));
    }

    public static int countVowels(String s) {
        int n = 0;
        for (char c : s.toLowerCase(java.util.Locale.ROOT).toCharArray()) {
            if ("aeiou".indexOf(c) >= 0) {
                n++;
            }
        }
        return n;
    }
}
