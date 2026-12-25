package studio.colors;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

/** Loads the named colors from the classpath resource palette.txt (one "name #rrggbb" per line). */
final class Palette {
    private Palette() {}

    static Map<String, Rgb> load() throws IOException {
        Map<String, Rgb> colors = new LinkedHashMap<>();
        try (InputStream in = Palette.class.getResourceAsStream("/palette.txt")) {
            if (in == null) {
                throw new IllegalStateException("palette.txt not found on classpath");
            }
            BufferedReader reader = new BufferedReader(new InputStreamReader(in, StandardCharsets.UTF_8));
            String line;
            while ((line = reader.readLine()) != null) {
                line = line.strip();
                if (line.isEmpty() || line.startsWith("#")) {
                    continue;
                }
                String[] parts = line.split("\\s+");
                colors.put(parts[0], Rgb.parse(parts[1]));
            }
        }
        return colors;
    }
}
