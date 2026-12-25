module com.acme.app {
    requires com.acme.api;

    provides com.acme.api.Formatter with
            com.acme.app.fmt.BoxFormatter,
            com.acme.app.fmt.ShoutFormatter;
}
