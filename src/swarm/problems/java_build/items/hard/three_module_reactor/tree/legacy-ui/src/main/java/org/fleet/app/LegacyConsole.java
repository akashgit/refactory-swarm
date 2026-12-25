package org.fleet.app;

import org.fleet.service.MaintenancePlanner;

/** Swing-era console from 2.x. Retired. */
public class LegacyConsole {
    public static void main(String[] args) {
        System.out.println("legacy console 2.4 -- depot " + new MaintenancePlanner().depot());
    }
}
