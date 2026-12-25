package com.acme.app.fmt;

import com.acme.api.Formatter;
import java.util.Locale;

public class ShoutFormatter implements Formatter {
    @Override
    public String id() {
        return "shout";
    }

    @Override
    public String format(String text) {
        return text.toUpperCase(Locale.ROOT) + "!!";
    }
}
