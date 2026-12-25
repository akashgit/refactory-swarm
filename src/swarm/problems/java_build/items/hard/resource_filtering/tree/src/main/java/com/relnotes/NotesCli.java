package com.relnotes;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Properties;

/** Renders release notes for a customer project using a runtime template. */
public class NotesCli {
    public static void main(String[] args) throws IOException {
        Properties build = new Properties();
        try (InputStream in = NotesCli.class.getResourceAsStream("/build-info.properties")) {
            if (in == null) {
                throw new IllegalStateException("build-info.properties missing from classpath");
            }
            build.load(in);
        }
        System.out.println("generator: " + build.getProperty("app.name")
                + " v" + build.getProperty("app.version")
                + " [" + build.getProperty("app.channel") + "]"
                + " (" + build.getProperty("app.artifact") + ")");
        System.out.println("----");

        String template;
        try (InputStream in = NotesCli.class.getResourceAsStream("/templates/notes.txt")) {
            if (in == null) {
                throw new IllegalStateException("templates/notes.txt missing from classpath");
            }
            template = new String(in.readAllBytes(), StandardCharsets.UTF_8);
        }

        // Runtime model: the customer's project, unrelated to this tool's own Maven project.
        Map<String, String> model = new LinkedHashMap<>();
        model.put("project.name", "Apollo");
        model.put("project.version", "0.9-beta");
        model.put("owner", args.length > 0 ? args[0] : "unknown");
        StringBuilder highlights = new StringBuilder();
        for (String h : List.of("faster sync", "dark mode", "fewer crashes")) {
            highlights.append(highlights.length() == 0 ? "" : "\n").append("  * ").append(h);
        }
        model.put("highlights", highlights.toString());

        System.out.print(render(template, model));
    }

    static String render(String template, Map<String, String> model) {
        String out = template;
        for (Map.Entry<String, String> e : model.entrySet()) {
            out = out.replace("${" + e.getKey() + "}", e.getValue());
        }
        return out;
    }
}
