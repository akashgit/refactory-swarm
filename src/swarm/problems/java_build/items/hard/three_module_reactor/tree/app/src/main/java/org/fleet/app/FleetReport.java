package org.fleet.app;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.List;
import org.fleet.model.Vehicle;
import org.fleet.service.MaintenancePlanner;

public class FleetReport {
    public static void main(String[] args) throws IOException {
        try (InputStream in = FleetReport.class.getResourceAsStream("/banner/fleet.txt")) {
            if (in == null) {
                throw new IllegalStateException("app resource banner/fleet.txt missing");
            }
            System.out.print(new String(in.readAllBytes(), StandardCharsets.UTF_8));
        }
        MaintenancePlanner planner = new MaintenancePlanner();
        System.out.println("depot: " + planner.depot());
        List<Vehicle> fleet = List.of(
                new Vehicle("KX-101", "van", 39_400, 60),
                new Vehicle("TR-007", "truck", 61_000, 18),
                new Vehicle("CA-552", "car", 14_100, 80),
                new Vehicle("CA-553", "car", 22_000, 40));
        for (Vehicle v : fleet) {
            List<String> actions = planner.actions(v);
            System.out.println(v.plate() + " (" + v.kind() + "): " + (actions.isEmpty() ? "ok" : String.join(", ", actions)));
        }
    }
}
