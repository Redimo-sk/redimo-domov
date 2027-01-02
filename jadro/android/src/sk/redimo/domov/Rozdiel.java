package sk.redimo.domov;

/** Pohyb z dvoch po sebe idúcich šedých obrazov. Pamätá si len priemerný jas 192 políčok, z ktorého sa obraz nedá zložiť. */
final class Rozdiel {
    static final int STLPCE = 16, RIADKY = 12, POLI = STLPCE * RIADKY;
    private static final int PRAH = 9, PRAH_V_TME = 14, TMA = 24, POLI_POHYBU = 4;
    private final int[] minule = new int[POLI], teraz = new int[POLI];
    private boolean mam;
    private int zaSebou;

    /** True, keď sa pred tabletom niekto hýbe. Jas je pole bajtov Y, riadok má `krok` bajtov a bod `skok` bajtov. */
    boolean pohyb(java.nio.ByteBuffer jas, int sirka, int vyska, int krok, int skok) {
        long sucet = 0;
        for (int r = 0; r < RIADKY; r++) {
            for (int s = 0; s < STLPCE; s++) {
                int x0 = s * sirka / STLPCE, x1 = (s + 1) * sirka / STLPCE, y0 = r * vyska / RIADKY, y1 = (r + 1) * vyska / RIADKY, n = 0;
                long spolu = 0;
                for (int y = y0; y < y1; y += 2) for (int x = x0; x < x1; x += 2) { spolu += jas.get(y * krok + x * skok) & 0xff; n++; }
                teraz[r * STLPCE + s] = n == 0 ? 0 : (int) (spolu / n);
                sucet += teraz[r * STLPCE + s];
            }
        }
        if (!mam) { System.arraycopy(teraz, 0, minule, 0, POLI); mam = true; return false; }
        // Rozsvietené svetlo zmení všetky políčka rovnako. Pohyb je len to, čo sa od spoločnej zmeny líši.
        int priemer = (int) (sucet / POLI), posun = 0;
        for (int i = 0; i < POLI; i++) posun += teraz[i] - minule[i];
        posun /= POLI;
        int prah = priemer < TMA ? PRAH_V_TME : PRAH, ine = 0;
        for (int i = 0; i < POLI; i++) if (Math.abs(teraz[i] - minule[i] - posun) > prah) ine++;
        System.arraycopy(teraz, 0, minule, 0, POLI);
        zaSebou = ine >= POLI_POHYBU ? zaSebou + 1 : 0;
        return zaSebou >= 2;  // jeden záblesk nestačí
    }
}
