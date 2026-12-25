package org.fleet.model;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.Properties;

/** Service thresholds per vehicle kind, from org/fleet/model/limits.properties. */
public final class Limits {
    private final Properties p = new Properties();

    public Limits() {
        try (InputStream in = Limits.class.getResourceAsStream("limits.properties")) {
            if (in == null) {
                throw new IllegalStateException("model resource limits.properties missing");
            }
            p.load(in);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
    }

    public int serviceIntervalKm(String kind) {
        return Integer.parseInt(p.getProperty(kind + ".serviceKm"));
    }

    public int minFuelPercent() {
        return Integer.parseInt(p.getProperty("fuel.minPercent"));
    }
}
