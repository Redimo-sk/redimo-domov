package sk.redimo.domov;

import java.nio.ByteBuffer;
import java.util.Random;

/** Rozpoznanie pohybu bez kamery: prázdna izba, šum v tme, rozsvietenie, prechádzajúci človek a krátky záblesk. */
public final class SkuskaPohybu {
    private static final int S = 176, V = 144, KROK = 192;
    private static final Random NAHODA = new Random(7);

    private static ByteBuffer obraz(int jas, int sum, int postavaX) {
        ByteBuffer b = ByteBuffer.allocateDirect(KROK * V);
        for (int y = 0; y < V; y++) for (int x = 0; x < S; x++) {
            int h = jas + (x + y) / 16 + (sum == 0 ? 0 : NAHODA.nextInt(2 * sum + 1) - sum);
            if (postavaX >= 0 && x >= postavaX && x < postavaX + 50 && y > 30) h = Math.max(0, h - 45);
            b.put(y * KROK + x, (byte) Math.max(0, Math.min(255, h)));
        }
        return b;
    }

    private static boolean beh(int[][] zabery) {
        Rozdiel r = new Rozdiel();
        boolean pohyb = false;
        for (int[] z : zabery) pohyb |= r.pohyb(obraz(z[0], z[1], z[2]), S, V, KROK, 1);
        return pohyb;
    }

    private static void over(String co, boolean ma, boolean je) {
        if (ma != je) throw new AssertionError(co + ": čakám " + ma + ", vyšlo " + je);
        System.out.println("ok " + co);
    }

    public static void main(String[] a) {
        over("prázdna izba", false, beh(new int[][] {{110, 3, -1}, {110, 3, -1}, {111, 3, -1}, {110, 3, -1}, {109, 3, -1}}));
        over("šum v tme", false, beh(new int[][] {{8, 12, -1}, {8, 12, -1}, {9, 12, -1}, {8, 12, -1}, {8, 12, -1}}));
        over("rozsvietilo sa svetlo", false, beh(new int[][] {{30, 2, -1}, {30, 2, -1}, {120, 2, -1}, {120, 2, -1}, {120, 2, -1}}));
        over("prechádza človek", true, beh(new int[][] {{110, 3, -1}, {110, 3, 0}, {110, 3, 30}, {110, 3, 60}, {110, 3, 100}}));
        over("človek za šera", true, beh(new int[][] {{60, 5, -1}, {60, 5, 10}, {60, 5, 45}, {60, 5, 80}}));
        over("krátky záblesk", false, beh(new int[][] {{110, 3, -1}, {110, 3, -1}, {110, 3, 60}, {110, 3, 60}, {110, 3, 60}}));
    }
}
