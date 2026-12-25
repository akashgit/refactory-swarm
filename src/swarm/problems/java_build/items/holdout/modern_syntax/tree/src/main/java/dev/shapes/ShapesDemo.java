package dev.shapes;

import dev.shapes.Shape.Circle;
import dev.shapes.Shape.Rect;
import dev.shapes.Shape.Triangle;
import java.util.List;
import java.util.Locale;

public class ShapesDemo {
    static double area(Shape s) {
        return switch (s) {
            case Circle c -> Math.PI * c.radius() * c.radius();
            case Rect(double w, double h) -> w * h;
            case Triangle(double a, double b, double c) -> {
                double p = (a + b + c) / 2;
                yield Math.sqrt(p * (p - a) * (p - b) * (p - c));
            }
        };
    }

    static String describe(Object o) {
        return switch (o) {
            case Rect(double w, double h) when w == h -> "square " + fmt(w);
            case Rect r -> "rectangle " + fmt(r.width()) + "x" + fmt(r.height());
            case Circle(var r) when r == 0 -> "degenerate circle";
            case Circle c -> "circle r=" + fmt(c.radius());
            case Triangle t -> "triangle";
            case String str -> "a string of length " + str.length();
            case null -> "nothing";
            default -> "unknown " + o.getClass().getSimpleName();
        };
    }

    static String fmt(double d) {
        return String.format(Locale.ROOT, "%.2f", d);
    }

    public static void main(String[] args) {
        List<Shape> shapes = List.of(
                new Circle(1.5),
                new Rect(2, 3),
                new Rect(4, 4),
                new Triangle(3, 4, 5),
                new Circle(0));

        var header = """
                Shape report
                ============
                """;
        System.out.print(header);
        double total = 0;
        for (Shape s : shapes) {
            double a = area(s);
            total += a;
            System.out.println("%-20s area=%s".formatted(describe(s), fmt(a)));
        }
        System.out.println("total area=" + fmt(total));
        System.out.println(describe("hello"));
        System.out.println(describe(null));
        System.out.println(describe(42));
        if (shapes.get(1) instanceof Rect(var w, var h) && w < h) {
            System.out.println("second shape is taller than wide: " + fmt(w) + " < " + fmt(h));
        }
    }
}
