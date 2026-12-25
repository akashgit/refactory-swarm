plugins {
    java
    application
}

group = "io.ktsdemo"
version = "1.4.0"

java {
    toolchain {
        languageVersion.set(JavaLanguageVersion.of(21))
    }
}

repositories {
    mavenCentral()
}

dependencies {
    testImplementation("org.junit.jupiter:junit-jupiter:5.10.2")
    testRuntimeOnly("org.junit.platform:junit-platform-launcher")
}

// Legacy Eclipse-style layout: no src/main/java here.
sourceSets {
    main {
        java.setSrcDirs(listOf("src"))
        resources.setSrcDirs(listOf("resources"))
    }
    test {
        java.setSrcDirs(listOf("test"))
        resources.setSrcDirs(emptyList<String>())
    }
}

application {
    // io.ktsdemo.Main is the old entry point, kept only for backwards compatibility.
    mainClass.set("io.ktsdemo.cli.Launcher")
}

tasks.test {
    useJUnitPlatform()
}
