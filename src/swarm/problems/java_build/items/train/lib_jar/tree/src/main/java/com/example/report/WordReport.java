package com.example.report;

import org.textutil.TextUtil;
import org.textutil.Version;

public class WordReport {
    private static final String[] WORDS = {"classpath", "JAR files", "compiler", "java VIRTUAL machine"};

    public static void main(String[] args) {
        System.out.println("Word report (" + Version.VALUE + ")");
        System.out.println(TextUtil.repeat('=', 44));
        for (String word : WORDS) {
            String title = TextUtil.padRight(TextUtil.titleCase(word), 22, '.');
            System.out.println(title + " vowels=" + TextUtil.countVowels(word)
                    + " reversed=" + TextUtil.reverse(word));
        }
        System.out.println(TextUtil.repeat('=', 44));
    }
}
