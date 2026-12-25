package io.github.wc;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.TreeMap;

/** Reads all of standard input and prints word frequencies sorted by word. */
public class WordCount {
    public static void main(String[] args) throws IOException {
        String text = new String(System.in.readAllBytes(), StandardCharsets.UTF_8);
        Map<String, Integer> counts = new TreeMap<>();
        int total = 0;
        for (String word : Tokenizer.words(text)) {
            counts.merge(word, 1, Integer::sum);
            total++;
        }
        int lines = text.isEmpty() ? 0 : text.split("\n", -1).length - (text.endsWith("\n") ? 1 : 0);
        for (Map.Entry<String, Integer> e : counts.entrySet()) {
            System.out.println(e.getKey() + " " + e.getValue());
        }
        System.out.println("--");
        System.out.println("lines=" + lines + " words=" + total + " distinct=" + counts.size());
    }
}
