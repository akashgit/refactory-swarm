package studio.colors;

import java.io.IOException;
import java.io.InputStream;
import java.util.Map;
import java.util.Properties;

public class ColorMixer {
    public static void main(String[] args) throws IOException {
        Properties settings = new Properties();
        try (InputStream in = ColorMixer.class.getResourceAsStream("mixer.properties")) {
            if (in == null) {
                throw new IllegalStateException("studio/colors/mixer.properties not found on classpath");
            }
            settings.load(in);
        }
        int weight = Integer.parseInt(settings.getProperty("weight.percent"));
        String base = settings.getProperty("base");

        Map<String, Rgb> palette = Palette.load();
        Rgb baseColor = palette.get(base);
        System.out.println(settings.getProperty("title"));
        System.out.println("base " + base + " " + baseColor.hex() + ", weight " + weight + "%");
        for (Map.Entry<String, Rgb> e : palette.entrySet()) {
            if (e.getKey().equals(base)) {
                continue;
            }
            Rgb mixed = baseColor.mix(e.getValue(), weight);
            System.out.println(String.format(java.util.Locale.ROOT, "%-8s %s -> %s",
                    e.getKey(), e.getValue().hex(), mixed.hex()));
        }
    }
}
