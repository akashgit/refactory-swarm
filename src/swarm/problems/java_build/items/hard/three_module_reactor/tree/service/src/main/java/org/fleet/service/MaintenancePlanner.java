package org.fleet.service;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Properties;
import org.fleet.model.Limits;
import org.fleet.model.Vehicle;

public final class MaintenancePlanner {
    private final Limits limits = new Limits();
    private final String depot;

    public MaintenancePlanner() {
        Properties p = new Properties();
        try (InputStream in = MaintenancePlanner.class.getResourceAsStream("/fleet-service.properties")) {
            if (in == null) {
                throw new IllegalStateException("service resource fleet-service.properties missing");
            }
            p.load(in);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        depot = p.getProperty("depot.name");
    }

    public String depot() {
        return depot;
    }

    public List<String> actions(Vehicle v) {
        List<String> out = new ArrayList<>();
        int interval = limits.serviceIntervalKm(v.kind());
        int sinceService = v.odometerKm() % interval;
        int remaining = interval - sinceService;
        if (remaining < 1000) {
            out.add("service due in " + remaining + " km");
        }
        if (v.fuelPercent() < limits.minFuelPercent()) {
            out.add("refuel (" + v.fuelPercent() + "%)");
        }
        return out;
    }
}
