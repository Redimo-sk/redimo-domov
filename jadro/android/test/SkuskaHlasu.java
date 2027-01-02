package sk.redimo.domov;

/** Mikrofón dostane len stránka domu a len samotný zvuk. */
public final class SkuskaHlasu {
    private static void over(String co, boolean ma, boolean je) {
        if (ma != je) throw new AssertionError(co + ": čakám " + ma + ", vyšlo " + je);
        System.out.println("ok " + co);
    }

    public static void main(String[] a) {
        String zvuk = "android.webkit.resource.AUDIO_CAPTURE", obraz = "android.webkit.resource.VIDEO_CAPTURE";
        over("naša stránka, len zvuk", true, Hlas.smie(true, new String[] {zvuk}));
        over("cudzia stránka", false, Hlas.smie(false, new String[] {zvuk}));
        for (String[] co : new String[][] {null, {}, {null}, {obraz}, {zvuk, obraz}, {obraz, zvuk}, {zvuk, zvuk}, {"android.webkit.resource.PROTECTED_MEDIA_ID"}, {"android.webkit.resource.MIDI_SYSEX"}, {"audio"}})
            over("zamietnuté " + java.util.Arrays.toString(co), false, Hlas.smie(true, co));
    }
}
