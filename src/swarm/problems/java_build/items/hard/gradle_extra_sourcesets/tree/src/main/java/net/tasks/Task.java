package net.tasks;

import java.util.List;

public record Task(String name, int minutes, List<String> dependsOn) {}
