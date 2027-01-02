package sk.redimo.domov;

import android.Manifest;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.ImageFormat;
import android.hardware.camera2.CameraAccessException;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCharacteristics;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.CameraManager;
import android.hardware.camera2.CaptureRequest;
import android.hardware.camera2.params.StreamConfigurationMap;
import android.media.Image;
import android.media.ImageReader;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.SystemClock;
import android.util.Range;
import android.util.Size;
import android.view.Surface;
import java.util.ArrayList;
import java.util.List;

/** Predná kamera tabletu. Obrazy dostáva podtrieda po jednom vo vlastnom vlákne a hneď sa zahodia. Nič sa neukladá a nič neopustí tablet.
 *  Bez povolenia alebo bez prednej kamery sa nestane nič. Keď si kameru na chvíľu vezme iná aplikácia, skúsi sa to znova. */
abstract class Kamera {
    private static final long ZNOVA_MS = 30_000;
    private final Context kontext;
    private final int sirka, vyska;
    private final long krokMs;
    private final Surface nahlad;
    private HandlerThread vlakno;
    private Handler praca;
    private CameraDevice kamera;
    private ImageReader citac;
    private volatile long naposledy;

    final boolean snima() {
        long posledny = naposledy;
        return ide && posledny != 0 && SystemClock.elapsedRealtime() - posledny < 2000;
    }
    private volatile boolean ide;

    /** Najmenší obraz, ktorý má aspoň `sirka` × `vyska` bodov, najviac raz za `krokMs`. `nahlad` je plocha, na ktorej sa má kamera ukázať, alebo null. */
    Kamera(Context kontext, int sirka, int vyska, long krokMs, Surface nahlad) {
        this.kontext = kontext; this.sirka = sirka; this.vyska = vyska; this.krokMs = krokMs; this.nahlad = nahlad;
    }

    static boolean smie(Context c) { return c.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED; }

    static boolean je(Context c) { return c.getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_FRONT); }

    /** Šedá zložka jedného obrazu. */
    abstract void obraz(Image.Plane jas, int sirka, int vyska);

    void zaciatok() { }

    final void spusti() {
        if (ide || !smie(kontext)) return;
        ide = true;
        vlakno = new HandlerThread("kamera");
        vlakno.start();
        praca = new Handler(vlakno.getLooper());
        praca.post(this::otvor);
    }

    final void zastav() {
        if (!ide) return;
        ide = false;
        HandlerThread v = vlakno;
        praca.post(() -> { zavri(); v.quitSafely(); });
    }

    private void zavri() {
        naposledy = 0;
        if (kamera != null) { kamera.close(); kamera = null; }
        if (citac != null) { citac.close(); citac = null; }
    }

    private void neskor() {
        zavri();
        if (ide) praca.postDelayed(this::otvor, ZNOVA_MS);
    }

    private void otvor() {
        if (!ide || kamera != null) return;
        CameraManager m = (CameraManager) kontext.getSystemService(Context.CAMERA_SERVICE);
        try {
            for (String id : m.getCameraIdList()) {
                CameraCharacteristics v = m.getCameraCharacteristics(id);
                Integer kam = v.get(CameraCharacteristics.LENS_FACING);
                StreamConfigurationMap mapa = v.get(CameraCharacteristics.SCALER_STREAM_CONFIGURATION_MAP);
                if (kam == null || kam != CameraCharacteristics.LENS_FACING_FRONT || mapa == null) continue;
                Size najmensi = null;
                for (Size s : mapa.getOutputSizes(ImageFormat.YUV_420_888))
                    if (s.getWidth() >= sirka && s.getHeight() >= vyska && (najmensi == null || s.getWidth() * s.getHeight() < najmensi.getWidth() * najmensi.getHeight())) najmensi = s;
                if (najmensi == null) continue;
                Range<Integer> tempo = null;
                Range<Integer>[] ponuka = v.get(CameraCharacteristics.CONTROL_AE_AVAILABLE_TARGET_FPS_RANGES);
                if (ponuka != null && nahlad == null) for (Range<Integer> t : ponuka) if (tempo == null || t.getUpper() < tempo.getUpper()) tempo = t;
                otvorKameru(m, id, najmensi, tempo);
                return;
            }
        } catch (CameraAccessException | SecurityException | IllegalArgumentException e) {
            neskor();
        }
    }

    private void otvorKameru(CameraManager m, String id, Size s, Range<Integer> tempo) throws CameraAccessException {
        zaciatok();
        citac = ImageReader.newInstance(s.getWidth(), s.getHeight(), ImageFormat.YUV_420_888, 2);
        citac.setOnImageAvailableListener(this::prevezmi, praca);
        List<Surface> plochy = new ArrayList<>();
        plochy.add(citac.getSurface());
        if (nahlad != null) plochy.add(nahlad);
        m.openCamera(id, new CameraDevice.StateCallback() {
            @Override public void onOpened(CameraDevice k) {
                if (!ide || citac == null) { k.close(); return; }
                kamera = k;
                try {
                    CaptureRequest.Builder z = k.createCaptureRequest(CameraDevice.TEMPLATE_PREVIEW);
                    for (Surface p : plochy) z.addTarget(p);
                    if (tempo != null) z.set(CaptureRequest.CONTROL_AE_TARGET_FPS_RANGE, tempo);
                    k.createCaptureSession(plochy, new CameraCaptureSession.StateCallback() {
                        @Override public void onConfigured(CameraCaptureSession r) {
                            try { r.setRepeatingRequest(z.build(), null, praca); } catch (CameraAccessException | IllegalStateException e) { neskor(); }
                        }
                        @Override public void onConfigureFailed(CameraCaptureSession r) { neskor(); }
                    }, praca);
                } catch (CameraAccessException | IllegalStateException | IllegalArgumentException e) { neskor(); }
            }
            @Override public void onDisconnected(CameraDevice k) { neskor(); }
            @Override public void onError(CameraDevice k, int chyba) { neskor(); }
        }, praca);
    }

    private void prevezmi(ImageReader r) {
        try (Image o = r.acquireLatestImage()) {
            long ted = SystemClock.elapsedRealtime();
            if (o == null || r != citac || !ide || ted - naposledy < krokMs) return;
            naposledy = ted;
            obraz(o.getPlanes()[0], o.getWidth(), o.getHeight());
        } catch (IllegalStateException e) { /* čítač sa práve zatvára */ }
    }
}
