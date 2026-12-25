package com.acme.report;

import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.Properties;
import org.fmt.core.Align;
import org.fmt.table.TableBuilder;

/**
 * Usage: ReportMain TITLE ITEM=QTY [ITEM=QTY ...]
 * Labels and the title template come from classpath resources under report/.
 */
public class ReportMain {
    public static void main(String[] args) throws IOException {
        if (args.length < 1) {
            System.err.println("usage: ReportMain TITLE ITEM=QTY...");
            System.exit(2);
        }
        Properties labels = new Properties();
        try (InputStream in = ReportMain.class.getResourceAsStream("/report/labels.properties")) {
            if (in == null) {
                throw new IllegalStateException("report/labels.properties missing from classpath");
            }
            labels.load(in);
        }
        String template;
        try (InputStream in = ReportMain.class.getClassLoader().getResourceAsStream("report/title.txt")) {
            if (in == null) {
                throw new IllegalStateException("report/title.txt missing from classpath");
            }
            template = new String(in.readAllBytes(), StandardCharsets.UTF_8).strip();
        }

        System.out.println(template.replace("${title}", args[0]).replace("${count}", String.valueOf(args.length - 1)));

        TableBuilder table = new TableBuilder()
                .column(labels.getProperty("col.item"), Align.LEFT)
                .column(labels.getProperty("col.qty"), Align.RIGHT)
                .column(labels.getProperty("col.status"), Align.CENTER);
        int threshold = Integer.parseInt(labels.getProperty("low.threshold"));
        int total = 0;
        for (int i = 1; i < args.length; i++) {
            String arg = args[i];
            int eq = arg.lastIndexOf('=');
            String item = arg.substring(0, eq);
            int qty = Integer.parseInt(arg.substring(eq + 1).trim());
            total += qty;
            String status = qty < threshold ? labels.getProperty("status.low") : labels.getProperty("status.ok");
            table.row(item, String.valueOf(qty), status);
        }
        System.out.println(table.render());
        System.out.println(labels.getProperty("label.total") + ": " + total);
    }
}
