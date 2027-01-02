package sk.redimo.domov;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;
import java.security.PublicKey;
import java.security.cert.CertificateException;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Base64;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/** Kľúč servera inej domácnosti. Jeho certifikátu Android neverí, spojenie sa preto prijme, len keď má server presne ten verejný kľúč, ktorého odtlačok
 *  (SHA-256 zo SPKI v base64url) bol v pozvánke. Kto server je, dokazuje kľúč: meno ani dátum v certifikáte sa neposudzujú a obnovený certifikát s tým istým kľúčom platí.
 *  Trieda nepotrebuje Android, skúša sa obyčajnou Javou. */
final class Odtlacok {
    private static final int LIMIT_MS = 5_000;

    private Odtlacok() { }

    static boolean sedi(PublicKey kluc, String cakany) {
        byte[] spki = kluc == null ? null : kluc.getEncoded();
        if (spki == null || cakany == null) return false;
        try {
            byte[] je = Base64.getUrlEncoder().withoutPadding().encode(MessageDigest.getInstance("SHA-256").digest(spki));
            return MessageDigest.isEqual(je, cakany.getBytes(StandardCharsets.US_ASCII));
        } catch (GeneralSecurityException e) { return false; }
    }

    /** To isté pre certifikát v tvare DER, ako ho vydá WebView. */
    static boolean sediCertifikat(byte[] der, String cakany) {
        if (der == null) return false;
        try { return sedi(CertificateFactory.getInstance("X.509").generateCertificate(new ByteArrayInputStream(der)).getPublicKey(), cakany); }
        catch (CertificateException e) { return false; }
    }

    /** Toto jedno spojenie prijme len server s daným kľúčom. Kontext je vždy nový, aby sa nenadviazalo na spojenie overené inak. */
    static void strazi(HttpsURLConnection s, String cakany) throws IOException {
        X509TrustManager lenTento = new X509TrustManager() {
            @Override public void checkClientTrusted(X509Certificate[] retaz, String druh) throws CertificateException { throw new CertificateException("klienti sa neoverujú"); }
            @Override public void checkServerTrusted(X509Certificate[] retaz, String druh) throws CertificateException {
                if (retaz == null || retaz.length == 0 || !sedi(retaz[0].getPublicKey(), cakany)) throw new CertificateException("kľúč servera nesedí s pozvánkou");
            }
            @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
        };
        try {
            SSLContext k = SSLContext.getInstance("TLS");
            k.init(null, new TrustManager[] {lenTento}, null);
            s.setSSLSocketFactory(k.getSocketFactory());
        } catch (GeneralSecurityException e) { throw new IOException(e); }
        String adresa = s.getURL().getHost();
        s.setHostnameVerifier((meno, relacia) -> adresa.equalsIgnoreCase(meno));
    }

    /** Či na adrese odpovedá server s týmto kľúčom. Inému sa nič nepošle. */
    static boolean odpoveda(String adresa, String cakany) {
        HttpsURLConnection s = null;
        try {
            s = (HttpsURLConnection) new URL("https://" + adresa + "/app/").openConnection();
            strazi(s, cakany);
            s.setConnectTimeout(LIMIT_MS);
            s.setReadTimeout(LIMIT_MS);
            s.setInstanceFollowRedirects(false);
            s.setUseCaches(false);
            return s.getResponseCode() == 200;
        } catch (IOException e) {
            return false;
        } finally { if (s != null) s.disconnect(); }
    }
}
