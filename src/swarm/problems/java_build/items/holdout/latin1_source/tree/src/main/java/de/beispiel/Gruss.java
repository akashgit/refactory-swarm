package de.beispiel;

/**
 * Grußkarten-Generator. Diese Datei ist in ISO-8859-1 (Latin-1) gespeichert.
 */
public class Gruss {
    public static void main(String[] args) {
        String gruss = "Grüße";
        System.out.println(gruss + " aus München!");
        System.out.println("Länge von \"" + gruss + "\": " + gruss.length());
        System.out.println("korrekt dekodiert: " + gruss.equals("Gr\u00fc\u00dfe"));
        for (String zeile : Woerter.ALLE) {
            System.out.println(" - " + zeile + " [" + zeile.length() + "]");
        }
        System.out.println("Temperatur: 21 °C, Anteil: ½, Preis: 3 £");
    }
}
