package infogen;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

/** Generates a {@code <Name>Fields} companion class listing the fields of the annotated class. */
@Retention(RetentionPolicy.SOURCE)
@Target(ElementType.TYPE)
public @interface Describe {
    /** Label used in the generated summary. */
    String label() default "";
}
