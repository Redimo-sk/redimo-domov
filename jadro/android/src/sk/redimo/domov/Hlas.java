package sk.redimo.domov;

/** Komu smie obal požičať mikrofón. Stránke domu, ktorá žiada len zvuk. Žiadosť o obraz, o obraz so zvukom, o čokoľvek ďalšie aj každá cudzia stránka sa zamietne. */
final class Hlas {
    static final String ZVUK = "android.webkit.resource.AUDIO_CAPTURE";  // PermissionRequest.RESOURCE_AUDIO_CAPTURE, tu bez Androidu kvôli skúške

    private Hlas() { }

    /** `nase`: žiada stránka uloženej adresy a na obrazovke je naozaj ona. */
    static boolean smie(boolean nase, String[] co) { return nase && co != null && co.length == 1 && ZVUK.equals(co[0]); }
}
