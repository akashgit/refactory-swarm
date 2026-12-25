package studio.colors;

import java.util.Locale;

public record Rgb(int r, int g, int b) {
    public static Rgb parse(String hex) {
        String h = hex.startsWith("#") ? hex.substring(1) : hex;
        return new Rgb(Integer.parseInt(h.substring(0, 2), 16),
                Integer.parseInt(h.substring(2, 4), 16),
                Integer.parseInt(h.substring(4, 6), 16));
    }

    public Rgb mix(Rgb o, int weightPercent) {
        return new Rgb(blend(r, o.r, weightPercent), blend(g, o.g, weightPercent), blend(b, o.b, weightPercent));
    }

    private static int blend(int a, int c, int w) {
        return (a * (100 - w) + c * w + 50) / 100;
    }

    public String hex() {
        return String.format(Locale.ROOT, "#%02x%02x%02x", r, g, b);
    }
}
