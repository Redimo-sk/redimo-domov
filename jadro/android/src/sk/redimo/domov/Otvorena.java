package sk.redimo.domov;

/** Rozhodovanie údržby bez Androidu, aby sa dalo vyskúšať aj mimo telefónu.
 *  Či je aplikácia otvorená, hovorí systém, nie ona sama: verzia, ktorá padá, by o sebe pravdu povedať nestihla. */
final class Otvorena {
    /** ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND: proces má obrazovku pred človekom. Samotná služba na pozadí má 125. */
    private static final int VPREDU = 100;

    private Otvorena() { }

    static boolean vidno(String proces, int dolezitost, String hlavny) { return hlavny.equals(proces) && dolezitost == VPREDU; }

    /** Dva pohľady s odstupom, nula znamená, že obrazovku nevidno. Padajúca verzia sa medzi nimi spustí odznova s iným číslom procesu alebo zmizne. */
    static boolean otvorena(int prvy, int druhy) { return prvy != 0 && prvy == druhy; }

    /** Uplynul od posledného pokusu odstup? Hodiny posunuté dozadu ďalší pokus nezdržia. */
    static boolean uzMoze(long naposledy, long teraz, long odstup) { return teraz < naposledy || teraz - naposledy >= odstup; }
}
