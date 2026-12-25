package com.acme.batch;

import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.List;

public class BatchJob {
    public static void main(String[] args) throws Exception {
        System.out.println("job: " + System.getProperty("app.label", "<no label>"));
        System.out.println("mode: " + System.getProperty("app.mode", "<unset>"));
        System.out.println("region: " + System.getProperty("app.region", "<unset>"));
        System.out.println("args: " + String.join(" | ", args));

        // Pre-sizing check: needs --add-opens java.base/java.util=ALL-UNNAMED.
        List<String> work = new ArrayList<>();
        for (int i = 0; i < 11; i++) {
            work.add("item-" + i);
        }
        System.out.println("queue size=" + work.size() + " capacity=" + capacity(work));
    }

    private static int capacity(List<?> list) throws ReflectiveOperationException {
        Field data = ArrayList.class.getDeclaredField("elementData");
        try {
            data.setAccessible(true);
        } catch (RuntimeException e) {
            return -1;
        }
        return ((Object[]) data.get(list)).length;
    }
}
