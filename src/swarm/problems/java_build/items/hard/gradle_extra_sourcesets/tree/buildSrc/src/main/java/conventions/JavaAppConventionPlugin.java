package conventions;

import org.gradle.api.Plugin;
import org.gradle.api.Project;
import org.gradle.api.plugins.JavaPluginExtension;
import org.gradle.jvm.toolchain.JavaLanguageVersion;

/** Shared build conventions: applies java + application, Java 21 toolchain, Maven Central. */
public class JavaAppConventionPlugin implements Plugin<Project> {
    @Override
    public void apply(Project project) {
        project.getPluginManager().apply("java");
        project.getPluginManager().apply("application");
        project.getRepositories().mavenCentral();
        project.getExtensions().getByType(JavaPluginExtension.class)
                .getToolchain().getLanguageVersion().set(JavaLanguageVersion.of(21));
    }
}
