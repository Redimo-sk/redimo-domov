package sk.redimo.domov;

import java.io.File;
import java.io.IOException;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.parsers.ParserConfigurationException;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.xml.sax.SAXException;

/** Čerstvé nastavenia, ktoré zapisuje iný proces aplikácie. Do každého súboru píše len jeden proces a druhý ho číta tadiaľto, nikdy nie cez SharedPreferences:
 *  tie pri otvorení uprostred cudzieho zápisu nový súbor zmažú a vrátia zálohu, takže by sa kľúč služby stratil aj obyčajným čítaním. */
final class Nastavenia {
    private static final int POKUSOV = 3;
    private static final long ODKLAD_MS = 20;

    private Nastavenia() { }

    /** Kým zápis trvá, platí záloha `.bak`. Keď sa súbor zmení práve počas čítania, skúsi sa to znova. Bez súboru je výsledok prázdny. */
    static Map<String, String> citaj(File priecinok, String meno) {
        File subor = new File(priecinok, "shared_prefs/" + meno + ".xml"), zaloha = new File(subor.getPath() + ".bak");
        for (int i = 0; i < POKUSOV; i++) {
            try {
                if (i > 0) Thread.sleep(ODKLAD_MS);
                return rozober(zaloha.exists() ? zaloha : subor);
            } catch (IOException | SAXException e) {
                // súbor sa práve vymieňa alebo ešte nie je
            } catch (ParserConfigurationException | InterruptedException e) { break; }
        }
        return Collections.emptyMap();
    }

    private static Map<String, String> rozober(File subor) throws IOException, SAXException, ParserConfigurationException {
        if (!subor.isFile()) throw new IOException("chýba");
        Map<String, String> m = new HashMap<>();
        for (Node n = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(subor).getDocumentElement().getFirstChild(); n != null; n = n.getNextSibling()) {
            if (!(n instanceof Element)) continue;
            Element e = (Element) n;
            m.put(e.getAttribute("name"), e.hasAttribute("value") ? e.getAttribute("value") : e.getTextContent());
        }
        return m;
    }
}
