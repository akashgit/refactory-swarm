package org.fmt.table;

import java.io.IOException;
import java.io.InputStream;
import java.io.UncheckedIOException;
import java.util.ArrayList;
import java.util.List;
import java.util.Properties;
import org.fmt.core.Align;
import org.fmt.core.Padding;

/** Renders plain-text tables (fmttable-2.1, depends on fmtcore-2.1). */
public final class TableBuilder {
    private final List<String> headers = new ArrayList<>();
    private final List<Align> aligns = new ArrayList<>();
    private final List<List<String>> rows = new ArrayList<>();
    private final char corner;
    private final char horizontal;
    private final char vertical;

    public TableBuilder() {
        Properties p = new Properties();
        try (InputStream in = TableBuilder.class.getResourceAsStream("border.properties")) {
            if (in == null) {
                throw new IllegalStateException("fmttable: border.properties missing from jar");
            }
            p.load(in);
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        corner = p.getProperty("corner").charAt(0);
        horizontal = p.getProperty("horizontal").charAt(0);
        vertical = p.getProperty("vertical").charAt(0);
    }

    public TableBuilder column(String header, Align align) {
        headers.add(header);
        aligns.add(align);
        return this;
    }

    public TableBuilder row(String... cells) {
        if (cells.length != headers.size()) {
            throw new IllegalArgumentException("expected " + headers.size() + " cells, got " + cells.length);
        }
        rows.add(List.of(cells));
        return this;
    }

    public String render() {
        int[] widths = new int[headers.size()];
        for (int i = 0; i < widths.length; i++) {
            widths[i] = headers.get(i).length();
            for (List<String> r : rows) {
                widths[i] = Math.max(widths[i], r.get(i).length());
            }
        }
        StringBuilder sep = new StringBuilder().append(corner);
        for (int w : widths) {
            sep.append(String.valueOf(horizontal).repeat(w + 2)).append(corner);
        }
        StringBuilder out = new StringBuilder();
        out.append(sep).append('\n');
        out.append(line(headers, widths, null)).append('\n');
        out.append(sep).append('\n');
        for (List<String> r : rows) {
            out.append(line(r, widths, aligns)).append('\n');
        }
        out.append(sep);
        return out.toString();
    }

    private String line(List<String> cells, int[] widths, List<Align> al) {
        StringBuilder b = new StringBuilder().append(vertical);
        for (int i = 0; i < widths.length; i++) {
            Align a = al == null ? Align.CENTER : al.get(i);
            b.append(' ').append(Padding.pad(cells.get(i), widths[i], a)).append(' ').append(vertical);
        }
        return b.toString();
    }
}
