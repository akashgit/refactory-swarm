package org.fmt.core;

/** Core padding primitives (fmtcore-2.1). */
public final class Padding {
    private Padding() {}

    public static String pad(String s, int width, Align align) {
        int gap = width - s.length();
        if (gap <= 0) {
            return s;
        }
        switch (align) {
            case LEFT:
                return s + " ".repeat(gap);
            case RIGHT:
                return " ".repeat(gap) + s;
            default:
                int left = gap / 2;
                return " ".repeat(left) + s + " ".repeat(gap - left);
        }
    }
}
