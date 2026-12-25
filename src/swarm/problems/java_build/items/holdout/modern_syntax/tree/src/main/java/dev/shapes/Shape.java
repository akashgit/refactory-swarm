package dev.shapes;

public sealed interface Shape permits Shape.Circle, Shape.Rect, Shape.Triangle {
    record Circle(double radius) implements Shape {}

    record Rect(double width, double height) implements Shape {
        public Rect {
            if (width < 0 || height < 0) {
                throw new IllegalArgumentException("negative side");
            }
        }
    }

    record Triangle(double a, double b, double c) implements Shape {}
}
