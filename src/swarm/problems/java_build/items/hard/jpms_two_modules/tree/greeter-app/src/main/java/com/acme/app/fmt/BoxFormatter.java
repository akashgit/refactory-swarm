package com.acme.app.fmt;

import com.acme.api.Formatter;

public class BoxFormatter implements Formatter {
    @Override
    public String id() {
        return "box";
    }

    @Override
    public String format(String text) {
        return "[ " + text + " ]";
    }
}
