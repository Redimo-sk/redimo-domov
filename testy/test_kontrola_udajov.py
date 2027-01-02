"""Testy pre nastroje/kontrola_udajov.py.

Všetky citlivé hodnoty sa skladajú za behu, aby ich vlastná kontrola
v tomto súbore nenašla.
"""

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKRIPT = ROOT / "nastroje" / "kontrola_udajov.py"

SPEC = importlib.util.spec_from_file_location("kontrola_udajov", SKRIPT)
ku = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ku)


def druhy(riadok, pravidla=()):
    return [d for d, _ in ku.detektory_na_riadok(riadok, pravidla)]


def spusti(*argumenty, cwd=None):
    return subprocess.run(
        [sys.executable, "-I", str(SKRIPT), *argumenty],
        capture_output=True,
        text=True,
        cwd=cwd,
    )


def ip(*oktety):
    return ".".join(str(o) for o in oktety)


# --- adresa ---------------------------------------------------------------


def test_adresa_zachyti_sukromnu_aj_verejnu():
    for hodnota in (ip(10, 1, 2, 3), ip(172, 16, 5, 4), ip(192, 168, 0, 10), ip(100, 64, 1, 1), ip(169, 254, 9, 9), ip(8, 8, 8, 8)):
        assert "adresa" in druhy("host = " + hodnota)


def test_adresa_nechachyti_povolene_a_verzie():
    povolene = (
        ip(127, 0, 0, 1),
        ip(0, 0, 0, 0),
        ip(255, 255, 255, 255),
        ip(192, 0, 2, 5),
        ip(198, 51, 100, 7),
        ip(203, 0, 113, 9),
    )
    for hodnota in povolene:
        assert "adresa" not in druhy("host = " + hodnota)
    for rozsah in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16"):
        assert "adresa" not in druhy("rozsah = " + rozsah)
    assert "adresa" not in druhy("if version == 1.2.3.4:")
    assert "adresa" not in druhy("verzia >= 2.0.0.1")
    assert "adresa" not in druhy("verzia 1.2.3.4 je stara")


# --- mac ------------------------------------------------------------------


def test_mac_zachyti_a_nezachyti():
    assert "mac" in druhy("mac = " + "AA:BB:" + "CC:DD:EE:FF")
    assert "mac" in druhy("mac = " + "AA-BB-" + "CC-DD-EE-FF")
    assert "mac" not in druhy("mac = 00:00:5E:00:53:" + "01")
    assert "mac" not in druhy("bez adresy")


# --- email ----------------------------------------------------------------


def test_email_zachyti_a_nezachyti():
    assert "email" in druhy("napis na " + "nieco@" + "domena.sk")
    assert "email" not in druhy("napis na meno@" + "example.com")
    assert "email" not in druhy("noreply@" + "redimo.sk")
    assert "email" not in druhy("noreply@" + "anthropic.com")
    assert "email" not in druhy("@pytest.fixture")


# --- telefon --------------------------------------------------------------


def test_telefon_zachyti_a_nezachyti():
    assert "telefon" in druhy("cislo " + "+421" + "999999999")
    assert "telefon" in druhy("cislo " + "+420" + "999 999 999")
    assert "telefon" in druhy("cislo " + "00421" + "999 999 999")
    assert "telefon" in druhy("cislo " + "0999" + " 999 999")
    assert "telefon" in druhy("cislo " + "0999" + "999999")
    assert "telefon" not in druhy("cislo 12345")
    assert "telefon" not in druhy("+421 999 99")  # prilis kratke


# --- tajomstvo ------------------------------------------------------------


def test_tajomstvo_zachyti_vsetky_tvary():
    tvary = [
        "AIza" + "A" * 35,
        "sk-" + "a" * 20,
        "sk-ant-" + "b" * 20,
        "xai-" + "c" * 20,
        "ghp_" + "D" * 36,
        "gho_" + "E" * 36,
        "github_pat_" + "F" * 30,
        "-----BEGIN " + "RSA PRIVATE KEY-----",
        "eyJ" + "hbGciOiJ9.eyJzdWIiOiIxMjM0NTY3ODkwfQ.dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk",
        "https://" + "meno:tajneheslo123@host",
        "heslo = '" + "aA1" * 6 + "x'",
    ]
    for hodnota in tvary:
        assert "tajomstvo" in druhy("kluc: " + hodnota), hodnota[:4]


def test_tajomstvo_nezachyti_jazyk_cierenu_a_cestu():
    assert "tajomstvo" not in druhy("kod = sk-SK" + "-x")
    assert "tajomstvo" not in druhy("heslo = ${" + "MOJE_HESLO}")
    assert "tajomstvo" not in druhy("token = /etc/kardea/" + "token.txt")
    assert "tajomstvo" not in druhy("heslo = '" + "kratke" + "'")
    assert "tajomstvo" not in druhy("heslo = '" + "aaaaaaaaaaaaaaaa" + "'")  # jeden druh znakov


# --- poloha ---------------------------------------------------------------


def test_poloha_zachyti_a_nezachyti():
    assert "poloha" in druhy("latitude: " + "48.1234")
    assert "poloha" in druhy("lon=" + "14.4213")
    assert "poloha" in druhy("gps " + "48.123456")
    assert "poloha" not in druhy("lat " + "48.12")  # menej ako 3 desatinné


# --- osobne číslo ---------------------------------------------------------


def test_rodne_cislo_zachyti_a_nezachyti():
    assert "osobne_cislo" in druhy("rc " + "8503" + "15/1234")
    assert "osobne_cislo" not in druhy("rc " + "8513" + "15/1234")  # mesiac 13
    assert "osobne_cislo" not in druhy("rc " + "8502" + "30/1234")  # 30. február


def test_iban_zachyti_a_nezachyti():
    platny = "GB29" + "NWBK60161331926819"
    neplatny = "GB29" + "NWBK60161331926818"
    assert "osobne_cislo" in druhy("ucet " + platny)
    assert "osobne_cislo" not in druhy("ucet " + neplatny)


# --- zariadenie -----------------------------------------------------------


def test_zariadenie_zachyti_a_nezachyti():
    hex32 = "ab" * 16
    assert "zariadenie" in druhy("device_id = \"" + hex32 + "\"")
    assert "zariadenie" in druhy("unique_id: " + hex32)
    assert "zariadenie" not in druhy("device_id = \"" + "abcd" + "\"")
    assert "zariadenie" not in druhy("ine = \"" + hex32 + "\"")


# --- cesta súboru ---------------------------------------------------------


def test_cesta_suboru_zachyti_a_nezachyti():
    zakazane = [".env", "secrets.yaml", "kluc.pem", "kluc.key", "id_rsa", "id_ed25519.pub", "x/.storage/y", "data.db", "data.sqlite3", "video.mp4", "video.mkv", "foto.jpg", "obraz.jpeg", "foto.heic", "zvuk.wav", "pies.mp3"]
    for cesta in zakazane:
        assert ku.kontroluj_cestu(cesta), cesta
    povolene = ["static/foto.jpg", "zvuky/piesen.mp3", "dokument.pdf", "static/x/zvuk.wav"]
    for cesta in povolene:
        assert ku.kontroluj_cestu(cesta) == [], cesta


# --- interný odkaz --------------------------------------------------------


def test_interny_odkaz_zachyti_a_nezachyti():
    tvary = ["open" + "claw", "X-" + "Hub", "qms " + "123", "memory" + "_entries", "me " + "428123", "C" + "EO", "R" + "7"]
    for hodnota in tvary:
        assert "interny_odkaz" in druhy("pozri " + hodnota), hodnota
    assert "interny_odkaz" not in druhy("bez interneho odkazu")


# --- zakázané výrazy ------------------------------------------------------


def test_zakazane_slovo_presne_re(tmp_path):
    zoznam = tmp_path / "zakazane.txt"
    zoznam.write_text("slovo:heslo\npresne:Ahoj\nre:foo\\d+\n\n# komentar\n", encoding="utf-8")
    pravidla = ku.nacitaj_zakazane(str(zoznam))
    assert "zakazane" in druhy("moje_heslo je tu", pravidla)
    assert "zakazane" in druhy("HESLO123", pravidla)
    assert "zakazane" not in druhy("xxheslo", pravidla)
    assert "zakazane" in druhy("Ahoj", pravidla)
    assert "zakazane" not in druhy("ahoj", pravidla)
    assert "zakazane" in druhy("foo12", pravidla)
    # diakritika
    zoznam.write_text("slovo:cau\n", encoding="utf-8")
    assert "zakazane" in druhy("ČAU svet", ku.nacitaj_zakazane(str(zoznam)))


def test_zakazane_neznamy_tvar_je_chyba(tmp_path):
    zoznam = tmp_path / "z.txt"
    zoznam.write_text("bez dvojbodky\n", encoding="utf-8")
    with pytest.raises(ku.Chyba):
        ku.nacitaj_zakazane(str(zoznam))


# --- kódovanie a binárny súbor -------------------------------------------


def test_kodovanie_neutf8_je_nalez():
    nalezy = ku.kontroluj_obsah("a.txt", b"\xff\xfe obsah", [], [])
    assert [n.druh for n in nalezy] == ["kodovanie"]


def test_binarny_subor_sa_nekontroluje_obsahovo():
    nalezy = ku.kontroluj_obsah(".env", b"\x00\x01" + "+421".encode() + b"999999999", [], [])
    assert [n.druh for n in nalezy] == ["subor", "binarny"]


# --- výnimky --------------------------------------------------------------


def test_vynimka_potlaci_presny_riadok():
    riadok = "ip " + ip(10, 1, 2, 3)
    obsah = (riadok + "\n").encode("utf-8")
    otlacok = hashlib.sha256(riadok.strip().encode("utf-8")).hexdigest()
    assert any(n.druh == "adresa" for n in ku.kontroluj_obsah("a.txt", obsah, [], []))
    vynimky = [("a.txt", "adresa", otlacok)]
    assert ku.kontroluj_obsah("a.txt", obsah, [], vynimky) == []
    assert any(n.druh == "adresa" for n in ku.kontroluj_obsah("a.txt", obsah, [], [("a.txt", "adresa", "0" * 64)]))
    assert any(n.druh == "adresa" for n in ku.kontroluj_obsah("iny.txt", obsah, [], vynimky))


def test_verejny_zoznam_plati_len_pre_presny_subor_a_len_pre_zakazane_slova(tmp_path):
    (tmp_path / "zakazane.txt").write_text("slovo:Hviezdoslava\n", encoding="utf-8")
    pravidla = ku.nacitaj_zakazane(str(tmp_path / "zakazane.txt"))
    obsah = "Adam|Hviezdoslava|Zuzana\n".encode("utf-8")
    zoznam = tmp_path / "v.json"
    zoznam.write_text(json.dumps([{"subor": "meniny.tpl", "druh": "verejny_zoznam", "dovod": "kalendár",
                                   "sha256": hashlib.sha256(obsah).hexdigest()}]), encoding="utf-8")
    vynimky = ku.nacitaj_vynimky(str(zoznam))
    nalezy = lambda subor, o: [n.druh for n in ku.kontroluj_obsah(subor, o, pravidla, vynimky)]  # noqa: E731
    assert nalezy("meniny.tpl", obsah) == [] and "zakazane" in nalezy("iny.tpl", obsah)
    assert "zakazane" in nalezy("meniny.tpl", obsah + b"\n")                # stačí pridať riadok
    s_adresou = obsah + "server 192.168".encode() + b".3.9\n"
    vynimky.add(("meniny.tpl", "verejny_zoznam", hashlib.sha256(s_adresou).hexdigest()))
    assert nalezy("meniny.tpl", s_adresou) == ["adresa"]


def test_vynimka_pre_tajomstvo_nie_je_dovolena(tmp_path):
    subor = tmp_path / "vynimky.json"
    subor.write_text(json.dumps([{"subor": "a", "druh": "tajomstvo", "riadok_sha256": "x", "dovod": "test"}]), encoding="utf-8")
    with pytest.raises(ku.Chyba):
        ku.nacitaj_vynimky(str(subor))


def test_verejny_text_pusti_len_presny_text_v_presnom_subore(tmp_path):
    (tmp_path / "zakazane.txt").write_text("slovo:Hviezdoslava\n", encoding="utf-8")
    pravidla = ku.nacitaj_zakazane(str(tmp_path / "zakazane.txt"))
    zoznam = tmp_path / "v.json"
    zoznam.write_text(json.dumps([{"subor": "povod.json", "druh": "verejny_text", "dovod": "autor",
                                   "casti": ["Vymyslený Autor ", "Hviezdo", "slava"]}]), encoding="utf-8")
    vynimky = ku.nacitaj_vynimky(str(zoznam))
    assert "zakazane" not in [n.druh for n in ku.kontroluj_obsah("v.json", zoznam.read_bytes(), pravidla, vynimky)]

    def nalezy(subor, riadok):
        return [n.druh for n in ku.kontroluj_obsah(subor, (riadok + "\n").encode(), pravidla, vynimky)]
    presny = '  "vyvojar": "Vymyslený Autor ' + 'Hviezdoslava",'
    assert nalezy("povod.json", presny) == []
    assert nalezy("iny.json", presny) == ["zakazane"]                             # iný súbor
    assert nalezy("povod.json", '  "vyvojar": "Hviezdo' + 'slava",') == ["zakazane"]     # iný tvar mena
    assert nalezy("povod.json", presny + " Hviezdo" + "slava") == ["zakazane"]       # meno aj mimo presného textu
    assert nalezy("povod.json", presny + " " + ip(10, 1, 2, 3)) == ["adresa"]        # iný druh výnimka nepustí
    for zle in ({"casti": []}, {"casti": ["", "x"]}, {"casti": "Vymyslený Autor"}, {"casti": ["kratke"]}, {"subor": ""}):
        zoznam.write_text(json.dumps([{"subor": "povod.json", "druh": "verejny_text", "dovod": "autor",
                                       "casti": ["Vymyslený Autor"], **zle}]), encoding="utf-8")
        with pytest.raises(ku.Chyba):
            ku.nacitaj_vynimky(str(zoznam))


def test_meno_autora_prejde_len_v_povode_a_pravnych_suboroch(tmp_path):
    """Brána má meno autora v zozname zakázaných. Strom musí prejsť, ten istý riadok v inom súbore alebo iný tvar mena nie."""
    povod = json.loads((ROOT / "jadro" / "povod.json").read_text(encoding="utf-8"))
    priezvisko = povod["vyvojar"].split(" – ")[0].split()[-1]
    zoznam = tmp_path / "zakazane.txt"
    zoznam.write_text("slovo:%s\n" % priezvisko, encoding="utf-8")
    vysledok = spusti("--strom", "--repo", str(ROOT), "--zakazane", str(zoznam))
    assert vysledok.returncode == 0, vysledok.stdout + vysledok.stderr
    pravidla, vynimky = ku.nacitaj_zakazane(str(zoznam)), ku.nacitaj_vynimky(str(ROOT / "nastroje" / "kontrola_vynimky.json"))
    riadok = ('  "vyvojar": "%s",\n' % povod["vyvojar"]).encode()
    assert ku.kontroluj_obsah("jadro/povod.json", riadok, pravidla, vynimky) == []
    assert [n.druh for n in ku.kontroluj_obsah("jadro/kardea/bin/kardea_povod.py", riadok, pravidla, vynimky)] == ["zakazane"]
    iny_tvar = ('  "vyvojar": "%s",\n' % priezvisko).encode()
    assert [n.druh for n in ku.kontroluj_obsah("jadro/povod.json", iny_tvar, pravidla, vynimky)] == ["zakazane"]


# --- rozhranie príkazového riadka (kritériá prijatia) --------------------


def _git(cesta, *argumenty):
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
    return subprocess.run(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@" + "example.com", *argumenty],
        cwd=cesta, capture_output=True, text=True, env=env, check=True,
    )


def _repo_s_tajomstvom(tmp_path):
    taj = "AIza" + "A" * 35
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    subor = repo / "kluc.txt"
    subor.write_text("kluc = " + taj + "\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "pridany kluc " + "0999" + " 999 999")
    sha = _git(repo, "rev-parse", "HEAD").stdout.strip()
    subor.unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "zmazane")
    return repo, sha, taj


def test_commit_so_zmazanym_tajomstvom_sa_najde(tmp_path):
    repo, sha, _ = _repo_s_tajomstvom(tmp_path)
    for rozsah in (sha, "HEAD --not --tags"):
        vysledok = spusti("--repo", str(repo), "--commity", rozsah)
        assert vysledok.returncode == 1, vysledok.stderr
        assert "tajomstvo" in vysledok.stdout
    # správu commitu (tu s telefónom) kontroluje len rozsah so správou v commit-e
    vysledok = spusti("--repo", str(repo), "--commity", sha)
    assert "telefon" in vysledok.stdout


def test_nalez_neobsahuje_hodnotu(tmp_path):
    repo, sha, taj = _repo_s_tajomstvom(tmp_path)
    for extra in ([], ["--json"]):
        vysledok = spusti("--repo", str(repo), "--commity", sha, *extra)
        assert vysledok.returncode == 1
        assert taj not in vysledok.stdout
        assert taj not in vysledok.stderr
        if extra:
            nalezy = json.loads(vysledok.stdout)
            assert nalezy and all(set(n) == {"subor", "riadok", "druh", "rada"} for n in nalezy)


def test_chybajuci_zoznam_zakazanych_je_2():
    vysledok = spusti("--subory", __file__, "--zakazane", "/neexistuje/zakazane.txt")
    assert vysledok.returncode == 2


def test_vlastny_strom_redimo_domov_je_cisty():
    vysledok = spusti("--strom", "--repo", str(ROOT))
    assert vysledok.returncode == 0, vysledok.stdout + vysledok.stderr
    nove = [str(ROOT / "nastroje" / "kontrola_udajov.py"), str(ROOT / "nastroje" / "pre-receive"), str(ROOT / "testy" / "test_kontrola_udajov.py")]
    nove.extend(str(ROOT / subor) for subor in ("jadro/android/assets/ZXing-LICENSE.txt", "jadro/kardea/bin/kardea_suhlasy.py"))
    vysledok = spusti("--subory", *nove, "--repo", str(ROOT))
    assert vysledok.returncode == 0, vysledok.stdout + vysledok.stderr


# --- diery nájdené pri kontrole -------------------------------------------


def zloz(*casti):
    return "".join(casti)


NAHODNE = zloz("aB3d", "E5fG", "7hJ9", "kL2m", "N4pQ")


@pytest.mark.parametrize("riadok", [
    '{"tok" : 1, "' + zloz("tok", "en") + '": "' + NAHODNE + '"}',
    zloz("MEDIA_TOK", "EN") + ' = "' + NAHODNE + '"',
    zloz("TOK", "EN") + "=" + NAHODNE,
    zloz("local_", "key") + ": '" + zloz("a1b2c3d4", "e5f6a7b8") + "'",
    '"' + zloz("hes", "lo") + '": "' + zloz("Mrkva", "2026!") + '"',
    zloz("rtsp", "://", "ucet", ":", "Mrkva2026", "@", "kamera/1"),
    zloz("Bear", "er: ") + NAHODNE,
])
def test_tajomstvo_v_json_premennej_aj_bez_uvodzoviek(riadok):
    assert "tajomstvo" in druhy(riadok)


@pytest.mark.parametrize("riadok", [
    zloz("tok", "en") + ' = "kardea_portal_nazov"',
    zloz("TOK", "EN_SUBOR") + ' = "/etc/kardea/ha/kluc"',
    '"' + zloz("hes", "lo") + '": "Zadajte heslo do okna"',
    '"' + zloz("hes", "lo") + '": "Nesprávne heslo"',
    '"kluc": "' + zloz("KARDEA_LITELLM", "_KEY_2") + '"',
    zloz("api_", "key") + ': "${MISTRAL_KLUC_2}"',
    zloz("tok", "en") + " = os.environ['X1']",
    "hlas: sk-SK-Chirp3-HD-Sulafat",
    zloz("rtsp", "://{ucet}:{hes", "lo}@{adresa}/stream1"),
])
def test_bezny_kod_nie_je_tajomstvo(riadok):
    assert druhy(riadok) == []


def test_adresa_na_konci_vety_ciastocna_a_ipv6():
    assert "adresa" in druhy("Adresa je " + ip(192, 168, 7, 5) + ".")
    assert "adresa" in druhy('ip.startswith("' + ip(192, 168, 7) + '.")')
    assert "adresa" in druhy("version == " + ip(10, 0, 0, 7))
    assert "adresa" in druhy(zloz("fe", "80::1a2b:3c4d"))
    assert druhy("rozsahy fc00::/7, fe80::/10 a fd00::/8") == []


def test_poloha_a_zariadenie_v_json():
    assert "poloha" in druhy('"latitude": ' + zloz("48.", "71234"))
    assert "poloha" in druhy("mapa " + zloz("48.", "71234", ", ", "17.", "84321"))
    assert "zariadenie" in druhy('"device_id": "' + "0a" * 16 + '"')


def git(repo, *argumenty):
    prostredie = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=Vzor", "-c", "user.email=vzor@example.com",
                           *argumenty], capture_output=True, text=True, check=True, env=prostredie).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    cesta = tmp_path / "repo"
    cesta.mkdir()
    git(cesta, "init", "-q", "-b", "main", ".")
    (cesta / "a.txt").write_text("ahoj\n", encoding="utf-8")
    git(cesta, "add", "-A")
    git(cesta, "commit", "-q", "-m", "Prvý")
    return cesta


def test_subor_s_diakritikou_v_nazve(repo):
    (repo / "poznámky č. 1.txt").write_text("ip " + ip(192, 168, 7, 5) + "\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Druhý")
    assert spusti("--repo", str(repo), "--commity", "HEAD").returncode == 1


def test_zmena_ukryta_v_zluceni_vetiev(repo):
    git(repo, "checkout", "-q", "-b", "bok")
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Bok")
    git(repo, "checkout", "-q", "main")
    (repo / "c.txt").write_text("c\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Hlavná")
    git(repo, "merge", "-q", "--no-commit", "--no-ff", "bok")
    (repo / "c.txt").write_text("ip " + ip(192, 168, 7, 5) + "\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Zlúčenie")
    assert spusti("--repo", str(repo), "--commity", "HEAD~1..HEAD").returncode == 1


def test_autor_a_sprava_commitu(repo):
    git(repo, "-c", "user.email=" + zloz("niekto", "@", "domacnost.sk"), "commit", "-q", "--allow-empty", "-m", "Tretí")
    v = spusti("--repo", str(repo), "--commity", "HEAD", "--json")
    assert v.returncode == 1 and "email" in v.stdout and "domacnost" not in v.stdout


def test_binarny_subor_len_so_schvalenym_odtlackom():
    obrazok = b"\x89PNG\x00\x01"
    schvaleny = {("static/x.png", "binarny", hashlib.sha256(obrazok).hexdigest())}
    assert [n.druh for n in ku.kontroluj_obsah("static/x.png", obrazok, (), ())] == ["binarny"]
    assert ku.kontroluj_obsah("static/x.png", obrazok, (), schvaleny) == []
    assert [n.druh for n in ku.kontroluj_obsah("static/x.png", obrazok + b"\x02", (), schvaleny)] == ["binarny"]
    kluc = zloz("sk-", "ant-") + "a1B2" * 6
    heslo = zloz("hes", "lo=", "ŽltučkéHeslo")
    for text in (kluc, heslo):
        for tvar in (text.encode(), text.encode("utf-16-le"), text.encode("utf-16-be")):
            for zaciatok in (b"\x00\x01 ", b"\x00\x01"):
                v_obrazku = zaciatok + tvar
                schvaleny = {("static/x.png", "binarny", hashlib.sha256(v_obrazku).hexdigest())}
                assert [n.druh for n in ku.kontroluj_obsah("static/x.png", v_obrazku, (), schvaleny)] == ["tajomstvo"]


def test_heslo_len_z_pismen():
    assert "tajomstvo" in druhy(zloz("pass", "word") + ' = "' + zloz("correct", "horse", "battery") + '"')
    assert "tajomstvo" in druhy(zloz("hes", "lo") + ' = "' + zloz("čučo", "riedka") + '"')
    kratke = zloz("hes", "lo=", "Abcdefghijk")
    assert "tajomstvo" in druhy(kratke) and "tajomstvo" in druhy(zloz("hes", 'lo="Abcdefgh"'))
    # V programe je za rovná sa výraz, v nastavení priamo hodnota.
    assert ku.kontroluj_obsah("x.py", kratke.encode(), (), ()) == []
    assert [n.druh for n in ku.kontroluj_obsah("x.env", kratke.encode(), (), ())] == ["tajomstvo"]


def test_udaj_v_nazve_suboru_sa_najde_a_nevypise(tmp_path):
    zoznam = tmp_path / "zoznam.txt"
    zoznam.write_text("slovo:Vymyslenák\n", encoding="utf-8")
    strom = tmp_path / "strom"
    strom.mkdir()
    (strom / "rozvrh_vymyslenaka.txt").write_text("nič\n", encoding="utf-8")
    (strom / (zloz("sk-", "ant-") + "a1B2" * 6 + ".txt")).write_text("nič\n", encoding="utf-8")
    v = spusti("--repo", str(strom), "--zakazane", str(zoznam))
    assert v.returncode == 1 and "zakazane" in v.stdout and "tajomstvo" in v.stdout
    assert "ymyslen" not in v.stdout and "a1B2" not in v.stdout


def test_necitatelny_vstup_je_chyba_nie_cisto(tmp_path, repo):
    assert spusti("--subory", str(tmp_path / "nie-je")).returncode == 2
    assert spusti("--repo", str(repo), "--commity", "neexistuje").returncode == 2
    prazdny = tmp_path / "zoznam.txt"
    prazdny.write_text("# nič\n", encoding="utf-8")
    assert spusti("--repo", str(repo), "--zakazane", str(prazdny)).returncode == 2
    (repo / "a.txt").unlink()                                     # sledovaný súbor chýba v strome
    assert spusti("--repo", str(repo)).returncode == 2


@pytest.mark.skipif(os.name != "posix" or getattr(os, "geteuid", lambda: 0)() == 0, reason="práva priečinkov")
def test_necitatelny_priecinok_je_chyba(tmp_path):
    (tmp_path / "zavrety").mkdir(mode=0)
    try:
        assert spusti("--repo", str(tmp_path)).returncode == 2
    finally:
        (tmp_path / "zavrety").chmod(0o700)


@pytest.mark.skipif(os.name != "posix", reason="hook je pre Linux")
def test_hook_prijme_cisty_a_odmietne_ostatne(tmp_path, repo):
    import shutil
    server, brana = tmp_path / "server.git", tmp_path / "brana"
    brana.mkdir()
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(server)], check=True)
    shutil.copy(ROOT / "nastroje" / "pre-receive", server / "hooks" / "pre-receive")
    os.chmod(server / "hooks" / "pre-receive", 0o755)

    def posli(vetva):
        return subprocess.run(["git", "-C", str(repo), "push", "-q", str(server), vetva], capture_output=True,
                              text=True, env=dict(os.environ, RD_BRANA=str(brana)))

    assert posli("main").returncode != 0                          # bez kontroly neprijme nič
    shutil.copy(SKRIPT, brana)
    (brana / "zakazane.txt").write_text("slovo:Vymyslenák\n", encoding="utf-8")
    (brana / "kontrola_vynimky.json").write_text("[]\n", encoding="utf-8")
    assert posli("main").returncode == 0
    (repo / "d.txt").write_text("Volá sa vymyslenákovi\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "Meno")
    git(repo, "rm", "-q", "d.txt")
    git(repo, "commit", "-q", "-m", "Meno preč")
    v = posli("main")
    assert v.returncode != 0 and "zakazane" in v.stderr and "ymyslen" not in v.stderr
    assert posli("main:refs/heads/ina").returncode != 0
    assert posli(":main").returncode != 0


def test_telefon_s_oddelovacmi_a_nie_v_odtlacku():
    for tvar in (("09", "05/123 456"), ("tel.09", "05-123-456"), ("+42", "1 905 123 456"), ("0042", "1905123456")):
        assert "telefon" in druhy(zloz("cislo ", *tvar)), tvar
    assert druhy("--hash=sha256:ab" + zloz("09", "12345678") + "cd") == []


def test_zakazane_entity_domacnosti(tmp_path):
    zoznam = tmp_path / "zoznam.txt"
    zoznam.write_text("entita:light.vymyslene_svetlo\nentita:climate.vymyslena_hala\n", encoding="utf-8")
    pravidla = ku.nacitaj_zakazane(str(zoznam))
    assert "zakazane" in druhy("zapni(\"light.vymyslene_svetlo\")", pravidla)
    assert "zakazane" not in druhy("light.vymyslene_svetlo_vzor a sensor.kardea_stav", pravidla)


def test_zakerny_text_kontrolu_nezdrzi():
    """Kontrola číta aj zápisy cudzích uzlov. Dva tisíce znakov „tokentoken…“ ju kedysi zastavili na pol minúty."""
    for slovo in ("token", "heslo", "token=", "heslo:", "a", "a.", "x@", "secret:", "lat", "latitude", "://a:", "_", "' ", "09"):
        for koniec in ("", " x", "!"):
            text = slovo * (32_000 // len(slovo)) + koniec
            od = time.process_time()
            ku.detekuj_tajomstvo(text), ku.detekuj_email(text), ku.detekuj_telefon(text)
            assert time.process_time() - od < 1.5, repr(slovo)


def test_priradenie_v_priradeni_a_poznamka_za_hodnotou():
    tajne = "Ab" + "C1" * 9
    for text in (f"heslo: api_token:{tajne}", f"token={tajne}#poznámka k tomu", f"moj_token_{'x' * 90} = {tajne}", f"a.token={tajne};"):
        assert ku.detekuj_tajomstvo(text), text
