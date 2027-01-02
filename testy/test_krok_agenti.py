"""Krok 10-agenti, bin/domov agent a skusobna, schvaľovanie návrhov. Stroje sú falošné, Git a programy na nich skutočné."""
import contextlib
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace

import pytest

from testy.test_kroky import zamok_kroku  # noqa: F401

from rd import aktualizacia as A
from rd import kroky as K
from rd import navrhy as N
from rd import skusobna as SK
from rd.kroky import Zistenie
from rd.kroky import k10_agenti as k10
from rd.stroj import ChybaPrikazu, Stroj, Vystup, len_cita
from testy.test_navrhy import SUBORY, dom, kn, ko  # noqa: F401  dom je fixture
from testy.test_skusobna import SHA, ks

DOBRE = json.dumps([{"id": "zelania", "ok": True, "co": "Zoznam želaní je.", "rada": ""}])
VEREJNY = "ssh-ed25519 " + "A" * 68
SERVER = "ssh-ed25519 " + "B" * 68
KLAUDE = k10.nastroje()["claude"]


class Falosny(Stroj):
    """Spoločné: súbory v pamäti, balíky, používatelia a služby. Neznámy príkaz je chyba testu."""

    def __init__(self, meno, baliky, **subory):
        self.meno, self.subory, self.volania = meno, dict(subory), []
        self.baliky, self.ucty, self.sluzby, self.priecinky = set(baliky), {}, {}, {"/etc"}

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        p = [str(x) for x in prikaz]
        assert not cita or len_cita(p), p
        self.volania.append(p)
        kod, text = self.vykonaj(p, vstup)
        if over and kod:
            raise ChybaPrikazu(f"Stroj {self.meno}: príkaz '{p[0]}' skončil kódom {kod}")
        return Vystup(kod, text, "")

    def vykonaj(self, p, vstup):
        if p in (["dpkg", "--audit"], ["lslocks", "-rn", "-o", "PATH"]):
            return 0, ""
        if p[0] == "dpkg-query":
            return 0, "".join(f"installed {b}\n" for b in p[3:] if b in self.baliky)
        if p[:3] == ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get"]:
            self.baliky |= set(p[6:]) if p[3] == "install" else set()
        elif p[0] == "id":
            return (0, "990\n" if p[1] == "-u" else self.ucty[p[-1]]) if p[-1] in self.ucty else (1, "")
        elif p[0] == "useradd":
            self.ucty[p[-1]] = p[-1]
        elif p[0] == "test":
            return (0 if p[2] in self.subory or p[2] in self.priecinky else 1), ""
        elif p[0] == "systemctl":
            return self.systemctl(p[1], p[-1], "--now" in p)
        elif p[0] == "ip":
            return 0, "2: eth0 inet 192.0.2.20/24 scope global eth0\n"
        elif p[0] == "rm":
            for c in p[2:]:
                self.subory = {k: v for k, v in self.subory.items() if k != c and not k.startswith(c + "/")}
                self.priecinky.discard(c)
        elif p[0] == "mv" and p[-2] in self.subory:
            self.subory[p[-1]] = self.subory.pop(p[-2])
        elif p[0] == "stat":                                          # všetko, čo tu je, zapísal správca
            je = [c for c in p[3:] if c in self.subory or c in self.priecinky]
            return (0 if len(je) == len(p[3:]) else 1), "root\n" * len(je)
        elif p[0] in ("install", "tar", "mv", "chmod", "mkdir", "ln", "env", "pkill", "sync"):
            pass
        else:
            raise AssertionError(p)
        return 0, ""

    def systemctl(self, co, jednotka, hned):
        stav = self.sluzby.setdefault(jednotka, set())
        if co in ("is-active", "is-enabled"):
            ano = co[3:] in stav
            return (0, "active" if co == "is-active" else "enabled") if ano else (3, "inactive")
        if co in ("enable", "restart"):
            stav.update({"enabled"} if co == "enable" else {"active"}, {"active"} if hned else ())
        elif co == "disable":
            stav.clear()
        return 0, ""

    def citaj(self, cesta):
        if cesta not in self.subory:
            raise ChybaPrikazu(f"cat: {cesta}")
        return self.subory[cesta]

    def zapis(self, cesta, obsah, *, prava=0o600, vlastnik="root:root"):
        self.volania.append(["zapis", cesta, oct(prava)])
        self.subory[cesta] = obsah if isinstance(obsah, bytes) else obsah.encode()

    def zmeny(self):
        return [v for v in self.volania if v[0] == "zapis" or not len_cita(v)]


class Mozog(Falosny):
    def __init__(self):
        super().__init__("mozog", (), **{k10.KLUC_SERVERA: f"{SERVER} root@mozog\n".encode()})
        self.modul(True)
        self.zelania, self.navrhy, self.pokoj = False, [], [[]]      # čo ruší pokoj; posledné platí ďalej

    def modul(self, zapnuty):
        self.subory[f"{k10.PROFIL}/domacnost.json"] = json.dumps({"moduly": {"agenti": zapnuty}}).encode()

    def vykonaj(self, p, vstup):
        if p[0] == k10.ZOZNAMY:
            self.zelania = self.zelania or p[1] == "nastav"
            return 0, DOBRE if self.zelania else DOBRE.replace("true", "false")
        if p[:3] == ["python3", "-I", N.PROGRAM]:
            assert p[3:] == ["zaloz"]
            return 0, '{"ok": true, "vety": []}'
        if p[:4] == [A.NA_STROJI + A.POKOJ, "--ha", "192.0.2.10", "--prisne"]:
            time.sleep(0.05 if p[-1] != "0" else 0)
            rusi = self.pokoj.pop(0) if len(self.pokoj) > 1 else self.pokoj[0]
            return (3, "") if rusi is None else (int(bool(rusi)), json.dumps({"pokoj": not rusi, "dovody": rusi}))
        return super().vykonaj(p, vstup)


class Agenti(Falosny):
    """Pozná aj cestu na stroj mozog: odovzdávka odpovie, len keď sedí kľúč aj zásuvka. Priečinok skúšobne je v ks.PRIECINOK."""

    def __init__(self, mozog):
        super().__init__("agenti", ("git", "python3"))
        self.mozog, self.odtlacok_sedi, self.podklady, self.verejny = mozog, True, 0, f"{VEREJNY} redimo-domov-agenti\n"

    def vykonaj(self, p, vstup):
        if p[:4] == ["runuser", "-u", "agent", "--"]:
            return self.ako_agent(p[4:])
        if p[0] == "curl":
            self.subory[p[p.index("-o") + 1]] = b"program"
            return 0, ""
        if p[0] == "sha256sum":
            assert vstup.split()[0] in (KLAUDE["sha256"], k10.nastroje()["codex"]["sha256"])
            return (0 if self.odtlacok_sedi else 1), ""
        if p[0] == "mv" and p[-1].endswith("/vydanie"):
            self.priecinky |= {k10.PRACA, p[-1]}
        if p[:3] == SK.PROGRAM:
            with contextlib.redirect_stdout(io.StringIO()) as von:
                kod = ks.main(p[3:])
            return kod, von.getvalue()
        if p[0] in ("test", "touch", "rm") and p[-1].startswith(f"{SK.PRIECINOK}/"):
            cesta = ks.PRIECINOK / p[-1].rpartition("/")[2]
            if p[0] != "test":
                cesta.touch() if p[0] == "touch" else cesta.unlink(missing_ok=True)
            return int(p[0] == "test" and not cesta.exists()), ""
        if p[:3] == ["python3", "-m", "venv"] or p[0] == f"{SK.KNIZNICE}/bin/pip":
            return 0, ""
        return super().vykonaj(p, vstup)

    def ako_agent(self, p):
        if p[:2] == ["sh", "-c"] and "; ssh-keygen " in p[2] and p[2].endswith(k10.KLUC):
            self.subory.update({k10.KLUC: b"sukromny", f"{k10.KLUC}.pub": self.verejny.encode()})
        elif p[0] == "ssh":
            m, kluc = self.mozog, self.subory.get(f"{k10.KLUC}.pub", b"").decode().split(" redimo")[0]
            plati = kluc in m.subory.get(k10.AUTORIZOVANE, b"").decode() and "active" in m.sluzby.get(k10.ZASUVKA, ())
            return (0, json.dumps({"ok": True, "navrhy": m.navrhy})) if plati and kluc else (255, "")
        elif p == [k10.POMOCNIK, "podklady"]:
            self.priecinky.add(f"{k10.PRACA}/doplnky/.git")
            return self.podklady, ""
        elif p[0] == "install" and p[-1].startswith(f"{k10.DOM}/.local"):
            self.subory[p[-1]] = b"program"
        elif p[0] == "ln":
            self.subory[p[-1]] = b"odkaz"
        return 0, ""


@pytest.fixture
def k(monkeypatch, tmp_path, zamok_kroku):
    monkeypatch.setattr(k10, "subory_vydania", lambda: {"VERZIA": b"1\n", "docs/MODULY.md": b"x"})
    for meno, hodnota in (("PRIECINOK", tmp_path), ("_systemctl", lambda *prikaz: ""), ("os", SimpleNamespace(geteuid=lambda: 0)),
                          *([] if os.name == "posix" else [("_sam", lambda cakaj=0: contextlib.nullcontext())])):
        monkeypatch.setattr(ks, meno, hodnota)
    monkeypatch.setattr(A, "jediny_beh", contextlib.nullcontext)
    hlasenia, mozog = [], Mozog()
    ha = SimpleNamespace(meno="ha", adresa=lambda: "192.0.2.10")
    kontext = K.Kontext({"hostitel": Falosny("hostitel", ()), "ha": ha, "mozog": mozog, "agenti": Agenti(mozog)}, {}, None,
                        hlasenia.append)
    kontext.hlasenia = hlasenia
    return kontext


def zle(k):
    return [z.co for z in K.over_krok(k10.KROK, k) if not z.ok]


# --- krok ------------------------------------------------------------------------------------------------------------

def test_vypnuty_modul_nic_nerobi_a_krok_je_hotovy(k):
    k.stroje["mozog"].modul(False)
    k.stroje["agenti"] = None                                        # na stroj agenti sa ani nepozrie
    assert K.nacitaj_kroky()["10-agenti"].zavisi == ("09-moduly",)
    assert [(z.ok, z.co) for z in K.over_krok(k10.KROK, k)] == [(True, k10.VYPNUTY)]
    k10.KROK.sprav(k)
    assert k.stroje["mozog"].zmeny() == k.stroje["hostitel"].zmeny() == [] and k.hlasenia == [k10.VYPNUTY]


def test_zapnuty_pripravi_pracovisko_a_druhy_beh_nic_nemeni(k):
    s, a, h = k.stroje["mozog"], k.stroje["agenti"], k.stroje["hostitel"]
    assert zle(k) == ["Pracovisko agenta na stroji agenti ešte nie je."]
    k10.KROK.sprav(k)
    assert zle(k) == [] and "openssh-server" in s.baliky and {"ripgrep", "python3-pytest"} <= a.baliky
    assert s.subory[k10.AUTORIZOVANE].decode() == (
        f'restrict,command="/usr/bin/python3 -I /opt/kardea/navrhy/kardea_odovzdavka.py" {VEREJNY} redimo-domov-agenti\n')
    assert a.subory[k10.ZNAME].decode() == f"mozog {SERVER}\n"
    assert all("\nTasksMax=" in s.subory[c].decode() for c in (k10.STROP_SSH, k10.STROP_RELACIE.format(990)))
    assert not [c for c in s.subory if "/limits.d/" in c]             # v kontajneri by taký strop odmietol samotný sshd
    assert "HostName 192.0.2.20\n" in a.subory[k10.SSH_NASTAVENIE].decode()
    assert a.subory[f"{k10.PRACA}/AGENTS.md"] == a.subory[f"{k10.PRACA}/CLAUDE.md"] == (k10.PRE_AGENTA / "AGENTS.md").read_bytes()
    assert not [v for v in a.volania if v[0] == "cat" and v[-1] == k10.KLUC]             # súkromný kľúč sa nikdy nečíta
    assert any(v[0] == "useradd" and v[-3:] == ["--password", "*", "odovzdavka"] for v in s.volania)
    for stroj in (s, a, h):
        stroj.volania.clear()
    k10.KROK.sprav(k)
    dovolene = ("install", "mkdir", "runuser", "python3", k10.ZOZNAMY)
    assert h.zmeny() == [] and not [v for v in s.zmeny() + a.zmeny() if v[0] not in dovolene]


def test_kazdy_stav_nastroja_sa_povie_zvlast_a_krok_nezdrzi(k):
    a = k.stroje["agenti"]
    k10.KROK.sprav(k)
    assert "Agent ešte nie je nainštalovaný. Vyberte si ho" in K.over_krok(k10.KROK, k)[-1].co
    assert k10.KROK.nainstaluj(k, "claude") == 3
    assert "Claude Code čaká na vaše prihlásenie" in K.over_krok(k10.KROK, k)[-1].co and "domov-agent" in k.hlasenia[-1]
    a.subory[f"{k10.DOM}/{KLAUDE['prihlaseny']}"] = b"tajne"
    a.volania.clear()
    assert "Claude Code je pripravený" in K.over_krok(k10.KROK, k)[-1].co and zle(k) == []
    assert k10.KROK.nainstaluj(k, "claude") == 0 and not [v for v in a.volania if v[0] == "curl"]
    assert not [v for v in a.volania if KLAUDE["prihlaseny"] in v[-1] and v[0] != "test"]        # prihlásenie sa nikdy nečíta


def test_podstrceny_kluc_ani_prava_navyse_neprejdu(k):
    s, a = k.stroje["mozog"], k.stroje["agenti"]
    k10.KROK.sprav(k)
    a.verejny = f"{VEREJNY}\n{VEREJNY} druhy\n"
    a.subory[f"{k10.KLUC}.pub"] = a.verejny.encode()
    assert zle(k) == ["Kľúč na odovzdanie zmeny chýba alebo nesedí."]
    with pytest.raises(ChybaPrikazu, match="sa nepodarilo pripraviť"):
        k10.KROK.sprav(k)
    assert s.subory[k10.AUTORIZOVANE].decode().count("\n") == 1
    a.ucty["agent"] = "agent sudo"
    assert "práva navyše (sudo)" in zle(k)[0]


def test_co_si_agent_zmaze_krok_vrati(k):
    """Pravidlá, vydanie aj kľúč sú v domove agenta, preto ich vie zmazať alebo presunúť."""
    a = k.stroje["agenti"]
    k10.KROK.sprav(k)
    for co, veta in ((f"{k10.PRACA}/AGENTS.md", "Agentovi chýbajú pravidlá alebo súbory vydania."),
                     (f"{k10.PRACA}/vydanie", "Agentovi chýbajú pravidlá alebo súbory vydania."),
                     (f"{k10.KLUC}.pub", "Kľúč na odovzdanie zmeny chýba alebo nesedí.")):
        a.vykonaj(["rm", "-f", co], None)
        assert zle(k) == [veta], co
        k10.KROK.sprav(k)
        assert zle(k) == [], co


def test_poruchy_cesty_povie_kontrola_a_krok_ich_opravi(k, monkeypatch):
    s, a = k.stroje["mozog"], k.stroje["agenti"]
    k10.KROK.sprav(k)
    s.sluzby[k10.ZASUVKA].discard("active")
    assert zle(k) == ["Agent zmenu odovzdať nevie, stroj mozog mu neodpovedá."]
    k10.KROK.sprav(k)
    a.subory[k10.SSH_NASTAVENIE] = b"stara adresa"
    assert zle(k) == ["Stroj mozog má inú adresu, než pozná agent."]
    k10.KROK.sprav(k)
    monkeypatch.setattr(k10, "subory_vydania", lambda: {"VERZIA": b"2\n"})
    assert zle(k) == ["Agent má pravidlá a súbory zo staršej verzie Redimo Domov."]
    k10.KROK.sprav(k)
    s.navrhy = [{"cislo": 3, "stav": "nasadzuje"}, {"cislo": 4, "stav": "caka"}]
    z = K.over_krok(k10.KROK, k)
    assert [x.co for x in z if not x.ok] == [N.NEDOKONCENE.format(3)] and any("čakajú návrhy: 4" in x.co for x in z)
    s.navrhy, a.podklady = [], 1
    with pytest.raises(ChybaPrikazu, match="Agent nedostal podklady"):
        k10.KROK.sprav(k)


def test_vypnutie_zavrie_cestu_a_pracu_necha(k):
    s, a = k.stroje["mozog"], k.stroje["agenti"]
    k10.KROK.sprav(k)
    s.modul(False)
    assert zle(k) == ["Agent má ešte prístup na odovzdanie zmeny, hoci modul agenti je vypnutý.",
                      "Skúšobňa cudzích riešení sa dá ešte spustiť, hoci modul agenti je vypnutý."]
    a.volania.clear()
    k10.KROK.sprav(k)
    assert zle(k) == [] and k10.AUTORIZOVANE not in s.subory and not s.sluzby[k10.ZASUVKA]
    assert a.volania == [[*SK.PROGRAM, "vypni"]] and k.hlasenia[-1] == k10.VYPNUTY           # pracoviska sa nedotkne
    assert ["pkill", "-KILL", "-u", "odovzdavka"] in s.volania       # aj spojenie, ktoré má agent práve otvorené


def test_nasucho_nic_nezmeni_a_nespadne(k):
    zaznam = K.nasucho(k)
    k10.KROK.sprav(zaznam)
    assert [z for m in ("mozog", "agenti", "hostitel") for z in k.stroje[m].zmeny()] == [] and zaznam.stroje["agenti"].zaznam


# --- nástroj od výrobcu ----------------------------------------------------------------------------------------------

def test_neoveren_a_zly_odtlacok_sa_nenainstaluju(k):
    a = k.stroje["agenti"]
    assert k10.KROK.nainstaluj(k, "claude") == 1 and "ešte nie je pripravené" in k.hlasenia[-1]
    k10.KROK.sprav(k)
    a.volania.clear()
    assert k10.KROK.nainstaluj(k, "mistral") == 1 and "nainštalovať neviem" in k.hlasenia[-1] and a.volania == []
    a.odtlacok_sedi = False
    with pytest.raises(ChybaPrikazu, match="Odtlačok stiahnutého súboru nesedí"):
        k10.KROK.nainstaluj(k, "codex")
    assert k10.NASTROJ not in a.subory and not [c for c in a.subory if ".local" in c or "stiahnute" in c]
    a.odtlacok_sedi = True
    assert k10.KROK.nainstaluj(k, "codex") == 3
    assert json.loads(a.subory[k10.NASTROJ])["prihlasenie"] == ["codex", "login", "--device-auth"]


def test_zoznam_nastrojov_ma_zdroj_a_odtlacok_alebo_priznanie():
    for meno, n in k10.nastroje().items():
        assert n["url"].startswith("https://") and n["prihlaseny"] and n["prihlasenie"][0] == n["program"], meno
        assert n.get("overit") or (len(n["sha256"]) == 64 and n["verzia"] in n["url"] and n["verzia"] in n["subor"]), meno


def test_vydanie_pre_agenta_nema_pokyny_pre_vyvojarov():
    subory = k10.subory_vydania()
    assert {"docs/MODULY.md", "testy/pomoc_moduly.py", "nastroje/kontrola_udajov.py", "VERZIA"} <= set(subory)
    assert not {"AGENTS.md", "PROMPT.md"} & set(subory) and not [c for c in subory if ".git/" in c or c.endswith(".pyc")]


# --- programy na stroji mozog ----------------------------------------------------------------------------------------

def test_prenesene_programy_stacia_samy(tmp_path):
    """Programy bežia zo svojho priečinka, preto v ňom nesmie chýbať nič, čo čítajú."""
    kam = tmp_path / "opt" / "navrhy"
    for nazov, zdroj in N.subory_programu().items():
        (kam / nazov).parent.mkdir(parents=True, exist_ok=True)
        (kam / nazov).write_bytes(zdroj.read_bytes())

    def spusti(*prikaz, **env):
        zaklad = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP")}
        return subprocess.run([sys.executable, "-I", *prikaz], capture_output=True, env={**zaklad, **env}, timeout=60,
                              stdin=subprocess.DEVNULL)
    assert spusti(kam / "kardea_odovzdavka.py", SSH_ORIGINAL_COMMAND="bash").returncode == 2
    v = spusti(kam / "kardea_odovzdavka.py", SSH_ORIGINAL_COMMAND="stav")             # služba tu nebeží
    assert v.returncode == 1 and json.loads(v.stdout)["ok"] is False, v.stderr
    assert json.loads(spusti(kam / "kardea_navrhy.py", "zoznam").stdout) == {"ok": True, "navrhy": []}
    assert spusti("-c", "import sys; sys.path.insert(0, sys.argv[1]); import kardea_podklady", kam).returncode == 0


@pytest.mark.skipif(os.name != "posix", reason="zásuvka systemd")
def test_zasuvka_spoji_odovzdavku_so_sluzbou():
    """systemd dá službe spojenie ako vstup aj výstup, tu ho zastúpi vlákno."""
    with tempfile.TemporaryDirectory() as d, socket.socket(socket.AF_UNIX) as server:
        server.bind(f"{d}/z")
        server.listen(1)

        def sluzba():
            spojenie, _ = server.accept()
            with spojenie:
                subprocess.run([sys.executable, "-I", kn.__file__, "sluzba"], stdin=spojenie, stdout=spojenie, timeout=60)
        vlakno = threading.Thread(target=sluzba)
        vlakno.start()
        assert ko.vybav("stav", None, spytaj=lambda otazka: ko.spytaj_sa(otazka, f"{d}/z")) == {"ok": True, "navrhy": []}
        vlakno.join(60)


def test_pomocnik_agenta_ide_tou_istou_cestou_ako_kontrola(dom):  # noqa: F811
    assert [*dom.agent.SSH, "stav"] == k10.OTAZKA_STAVU[len(k10.AKO_AGENT):]
    assert (str(dom.agent.DOMOV.as_posix()), str(dom.agent.NASTROJE.as_posix())) == (k10.PRACA, k10.NASTROJ)


@pytest.mark.skipif(not Path("/usr/sbin/sshd").is_file(), reason="skutočný sshd")
def test_kluc_agenta_na_skutocnom_ssh_spusti_len_odovzdavku(tmp_path):
    import pwd
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    for meno in ("server", "agent"):
        subprocess.run(["sh", "-c", f"ssh-keygen -q -t ed25519 -N '' -C vzor -f {tmp_path / meno}"], check=True)
    server, kluc = (k10.RE_KLUC.fullmatch((tmp_path / f"{m}.pub").read_text())[1] for m in ("server", "agent"))
    (tmp_path / "pristup").write_text(k10.Agenti._pristup(kluc).replace("/usr/bin/python3", sys.executable)
                                      .replace(N.KAM, str(k10.REPO / "jadro" / "kardea" / "bin")))
    (tmp_path / "zname").write_text(f"mozog {server}\n")
    ucet = pwd.getpwuid(os.getuid()).pw_name
    (tmp_path / "nastavenie").write_text(
        k10.nastavenie_ssh("127.0.0.1").replace(f"User {k10.ODOVZDAVKA}", f"User {ucet}\n    Port {port}")
        .replace(k10.KLUC, str(tmp_path / "agent")).replace(k10.ZNAME, str(tmp_path / "zname")))
    (tmp_path / "sshd").write_text(
        f"Port {port}\nListenAddress 127.0.0.1\nHostKey {tmp_path / 'server'}\nPidFile none\nUsePAM no\n"
        f"AuthorizedKeysFile {tmp_path / 'pristup'}\nStrictModes no\nPasswordAuthentication no\n")
    with open(tmp_path / "zaznam", "wb") as zaznam:
        sshd = subprocess.Popen(["/usr/sbin/sshd", "-D", "-e", "-f", tmp_path / "sshd"], stderr=zaznam)
    try:
        for _ in range(50):
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(0.2)

        def spusti(*prikaz, **kw):
            return subprocess.run(["ssh", "-F", tmp_path / "nastavenie", *prikaz], stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=60, **kw)
        v = spusti("mozog", "stav")
        assert v.returncode == 1 and "neodpovedá" in json.loads(v.stdout)["vety"][0], (v, (tmp_path / "zaznam").read_text())
        for iny in (["mozog"], ["mozog", "id"], ["mozog", "stav; id"]):
            v = spusti(*iny)
            assert v.returncode == 2 and "pozná len príkazy" in v.stderr.decode() and v.stdout == b"", (iny, v)
        v = spusti("-tt", "mozog", "id")                             # terminál nedostane a spojenie sa skončí
        assert v.returncode != 0 and b"uid=" not in v.stdout, v
        (tmp_path / "zname").write_text(f"mozog {kluc}\n")           # iný stroj na tej istej adrese
        assert spusti("mozog", "stav").returncode == 255
    finally:
        sshd.terminate()
        sshd.wait(10)


def test_jednotky_pustia_len_odovzdavku():
    jednotky = k10.REPO / "instalacia" / "mozog" / "systemd"
    zasuvka, sluzba = ((jednotky / j).read_text(encoding="utf-8").splitlines() for j in (k10.ZASUVKA, k10.SLUZBA))
    assert f"ListenStream={ko.ZASUVKA}" in zasuvka and {"SocketMode=0660", "SocketGroup=odovzdavka", "Accept=yes"} <= set(zasuvka)
    assert f"ExecStart=/usr/bin/python3 -I {N.PROGRAM} sluzba" in sluzba and "StandardInput=socket" in sluzba
    pisu = next(r for r in sluzba if r.startswith("ReadWritePaths=")).partition("=")[2].split()
    assert pisu == ["/var/lib/kardea", "/opt/kardea/doplnky", str(kn.KDE.as_posix()), "/run"] and "ProtectSystem=strict" in sluzba


# --- bin/domov schval, vrat a ostatné --------------------------------------------------------------------------------

class SkutocnyMozog(Falosny):
    """Program návrhov beží naozaj, len bez pct."""

    def __init__(self, dom):  # noqa: F811
        super().__init__("mozog", ())
        self.dom, self.ha, self.odstavene, self.subory[N.PROGRAM] = dom, 0, [], b""

    def vykonaj(self, p, vstup):
        if p[:2] == [N.MODULY, "odstav"]:
            self.odstavene.append(p[2:])
            self.ha = 0
            return 0, "[]"
        if p[0] == N.MODULY:
            return self.ha, json.dumps([{"id": "spojenie", "ok": not self.ha, "co": "Home Assistant neodpovedá.", "rada": ""}])
        if p[:3] != ["python3", "-I", N.PROGRAM]:
            return super().vykonaj(p, vstup)
        with contextlib.redirect_stdout(io.StringIO()) as von:
            kod = kn.main(p[3:], self.dom.n, io.StringIO(vstup or ""))
        return kod, von.getvalue()


class Krok09:
    """Nasadenie: problém má, keď je v doplnkoch slovo, ktoré Home Assistant odmietne, a chvíľu po každom načítaní."""

    def __init__(self, dom):  # noqa: F811
        self.dom, self.nasadene, self.nabieha = dom, 0, False

    def ma(self, slovo):
        return any(slovo in (self.dom.n.sklad / c).read_bytes() for c in self.dom.v_dome())

    def sprav(self, k):
        self.nasadene, self.nabieha = self.nasadene + 1, True
        if self.ma(b"zahlti"):
            k.stroje["mozog"].ha = 3                                 # odvtedy neodpovedá, ani keď súbory zmiznú
        chyba = ChybaPrikazu("Jednotka 7 je odpojená.")              # to hlásil krok už predtým
        chyba.zistenia = [Zistenie(False, "Jednotka 7 je odpojená.", "Zapojte ju.")]
        if self.ma(b"odmietni"):
            chyba.zistenia.append(Zistenie(False, "Vrátil sa doterajší stav. Dôvod: zlý čas 25:99.", "Stiahnite vydanie."))
        raise chyba

    def over(self, k):
        if self.stroj.ha:
            return [Zistenie(False, "Moduly sa nedajú nasadiť (TimeoutError).")]
        zly = self.ma(b"odmietni")
        nabieha, self.nabieha = self.nabieha, False
        return [Zistenie(False, "Jednotka 8 je odpojená.", "Zapojte ju."), Zistenie(not nabieha, "Jednotka v kuchyni nabieha."),
                Zistenie(not zly, "Home Assistant balík neprijal." if zly else "Moduly bežia.", "Opravte ho.")]


def nacitaj_domov(monkeypatch, kontext):
    """bin/domov ako funkcia. `terminal` je človek pri klávesnici, `vstup` je to, čo napíše."""
    cesta = str(k10.REPO / "bin" / "domov")
    m = module_from_spec(spec_from_loader("domov_navrhy", SourceFileLoader("domov_navrhy", cesta)))
    m.__loader__.exec_module(m)
    monkeypatch.setattr(m, "vytvor_kontext", kontext)

    def spusti(*argv, terminal=True, vstup="áno"):
        monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: terminal, readline=lambda: vstup + "\n"))
        monkeypatch.setattr("builtins.input", lambda otazka="": vstup() if callable(vstup) else vstup)
        monkeypatch.setattr(sys.stdout, "isatty", lambda: terminal, raising=False)
        return m.main(list(argv))
    return m, spusti


@pytest.fixture
def domov(dom, monkeypatch, zamok_kroku):  # noqa: F811
    stroj, krok = SkutocnyMozog(dom), Krok09(dom)
    krok.stroj = stroj
    m, spusti = nacitaj_domov(monkeypatch, lambda: K.Kontext({"mozog": stroj}, {}, None, print))
    monkeypatch.setattr(m.K, "nacitaj_kroky", lambda *a: {"09-moduly": krok})
    monkeypatch.setattr(m.A, "jediny_beh", contextlib.nullcontext)
    monkeypatch.setattr(N, "PAUZA", 0)
    spusti.stroj, spusti.krok, spusti.aktualizacie = stroj, krok, m.A
    return spusti


def test_clovek_schvali_a_vrati(dom, domov, capsys):  # noqa: F811
    assert domov("navrhy") == 0 and "zatiaľ nič nenavrhol" in capsys.readouterr().out
    dom.pis()
    dom.odovzdaj()
    assert domov("navrhy") == 0 and "č. 1" in capsys.readouterr().out
    assert domov("ukaz", "1") == 0
    text = capsys.readouterr().out
    poradie = [text.index(t) for t in ("Čo sa zmení:", "Pribudne doplnok Chodba", "Rozdiel súborov:", "+Zhasne svetlo.")]
    assert poradie == sorted(poradie)
    assert domov("schval", "1", terminal=False) == 3 and "len človek" in capsys.readouterr().err       # agent to schváliť nevie
    assert domov("schval", "1", vstup="a") == 1 and dom.n.caka() == 1 and domov.krok.nasadene == 0
    domov.stroj.ha = 3
    assert domov("schval", "1") == 1 and "čaká ďalej" in capsys.readouterr().err and dom.n.caka() == 1
    domov.stroj.ha = 0
    assert domov("schval", "1", vstup="Ano ") == 0 and domov.krok.nasadene == 1
    assert "bin/domov vrat 1" in capsys.readouterr().out
    assert dom.n.nacitaj()[0]["stav"] == "schvaleny" and "chodba/modul.json" in dom.v_dome()
    assert domov("schval", "1") == 1 and "Schváliť sa už nedá" in capsys.readouterr().err
    assert domov("vrat", "1") == 0 and dom.v_dome() == set() and domov.krok.nasadene == 2
    assert domov("vrat", "1") == 1 and domov("ukaz", "7") == 1 and "Návrh č. 7 nie je" in capsys.readouterr().err


def test_kym_sa_clovek_rozhoduje_aktualizacia_smie_bezat(dom, domov, monkeypatch, capsys):  # noqa: F811
    drzi, dom_pod_zamkom = [], []

    @contextlib.contextmanager
    def zamok():
        drzi.append(1)
        yield
        drzi.pop()

    def odpoved():
        assert not drzi and K.ZAMOK_KROKU_FD.get() is None
        raise KeyboardInterrupt                                        # Ctrl+C nie je súhlas ani pád programu
    monkeypatch.setattr(domov.aktualizacie, "jediny_beh", zamok)
    monkeypatch.setattr(domov.krok, "sprav", lambda k: dom_pod_zamkom.append(bool(drzi) and K.ZAMOK_KROKU_FD.get() is not None))
    dom.pis()
    dom.odovzdaj()
    assert domov("schval", "1", vstup=odpoved) == 1 and "návrh čaká ďalej" in capsys.readouterr().err
    assert domov("schval", "1") == 0 and dom_pod_zamkom == [True]


def test_po_neuspesnom_nasadeni_sa_vrati_sam(dom, domov, capsys):  # noqa: F811
    dom.pis({**SUBORY, "NAVOD.md": "# Chodba\nodmietni\n"})
    dom.odovzdaj()
    assert domov("schval", "1") == 1 and domov.krok.nasadene == 2
    chyba = capsys.readouterr().err
    assert "Home Assistant balík neprijal. Opravte ho." in chyba and "Dom je v stave, v akom bol pred návrhom." in chyba
    assert dom.v_dome() == set() and "doplnok_chodba" not in dom.profil().moduly
    n = dom.mozog("stav")["navrhy"][0]
    # Agent vie, čo opraviť: skutočný dôvod je prvý, chyba, ktorá bola aj predtým, v ňom nie je.
    assert n["stav"] == "neuspesny" and n["dovod"].startswith("Vrátil sa doterajší stav. Dôvod: zlý čas 25:99.")
    assert "balík neprijal" in n["dovod"] and "Jednotka" not in n["dovod"] and "vydanie" not in n["dovod"]


def test_navrh_ktory_zahlti_home_assistant_sa_vrati(dom, domov, capsys):  # noqa: F811
    """Šablóna vie zamestnať Home Assistant navždy. Neprijme potom ani návrat, preto musí naštartovať bez súborov návrhu."""
    dom.pis({**SUBORY, "NAVOD.md": "# Chodba\nzahlti\n"})
    dom.odovzdaj()
    assert domov("schval", "1") == 1 and domov.stroj.odstavene == [["doplnok_chodba"]]
    assert "Dom je v stave, v akom bol pred návrhom." in capsys.readouterr().err and dom.v_dome() == set()
    dom.pis()
    dom.odovzdaj()
    assert domov("schval", "2") == 0
    domov.stroj.ha = 3                                               # nedostupný z inej príčiny, štart bez doplnku nepomôže
    domov.stroj.vykonaj, povodne = lambda p, vstup: (3, "[]") if p[1:2] == ["odstav"] else povodne(p, vstup), domov.stroj.vykonaj
    assert domov("vrat", "2") == 1
    assert "Súbory sú späť, ale moduly ešte nie sú v poriadku" in capsys.readouterr().err


def test_zamietnutie_a_json(dom, domov, capsys):  # noqa: F811
    dom.pis()
    dom.odovzdaj()
    capsys.readouterr()
    assert domov("navrhy", "--json") == 0 and json.loads(capsys.readouterr().out)["navrhy"][0]["cislo"] == 1
    assert domov("zamietni", "1", "Tri", "minúty", "sú", "v", "poriadku.", "--json") == 0
    assert json.loads(capsys.readouterr().out)["zamietni"] == 0
    assert dom.mozog("stav")["navrhy"][0]["dovod"] == "Tri minúty sú v poriadku."
    del domov.stroj.subory[N.PROGRAM]
    assert domov("navrhy") == 1 and "modul zapni agenti" in capsys.readouterr().err


# --- skúšobňa cudzích riešení ----------------------------------------------------------------------------------------

@pytest.fixture
def sk(k, monkeypatch):
    """Príkaz bin/domov v dome, kde krok 10 práve dobehol."""
    k10.KROK.sprav(k)
    return nacitaj_domov(monkeypatch, lambda: k)[1]


def bezi_casovac(k) -> bool:
    return {"enabled", "active"} <= k.stroje["hostitel"].sluzby.get(SK.CASOVAC, set())


def test_krok_pripravi_skusobnu_vypnutu(k):
    a, h = k.stroje["agenti"], k.stroje["hostitel"]
    k10.KROK.sprav(k)
    assert not (ks.PRIECINOK / "zapnuta").exists() and not bezi_casovac(k)
    assert "Skúšobňa cudzích riešení je vypnutá." in [z.co for z in K.over_krok(k10.KROK, k)]
    sluzba = h.subory[f"/etc/systemd/system/{SK.SLUZBA}"].decode().splitlines()
    assert "ExecStart=/usr/bin/python3 -I -B /opt/redimo-domov/bin/domov skusobna --samo" in sluzba
    assert ks.PLATNOST == 3 * SK.STRAZ
    assert ["install", "-d", "-m", "700", SK.KAM, SK.PRIECINOK] in a.volania                 # agent ju ani neprečíta
    assert {"python3-pytest", "python3-cryptography", "openssl"} <= a.baliky and set(SK.JEDNOTKY) <= set(h.subory)
    assert a.subory[f"{SK.KAM}/{SK.PROGRAMY[0]}"] == Path(ks.__file__).read_bytes()
    a.volania.clear()
    a.subory.update({SK.ZAMOK: b"stare verzie", SK.ZNACKA: b"stare vydanie"})
    assert zle(k) == ["Skúšobňa cudzích riešení ešte nie je pripravená."]
    k10.KROK.sprav(k)
    assert zle(k) == [] and [v[1:4] for v in a.volania if v[0].endswith("/pip")] == [["install", "--no-deps", "--require-hashes"]]
    cesta = f"/etc/systemd/system/{SK.SLUZBA}"                # staršia jednotka by závisela od práva súboru na spustenie
    nova, h.subory[cesta] = h.subory[cesta], b"[Service]\nExecStart=/opt/redimo-domov/bin/domov skusobna --samo\n"
    assert zle(k) == ["Skúšobňa cudzích riešení ešte nie je pripravená."]
    k10.KROK.sprav(k)
    assert zle(k) == [] and h.subory[cesta] == nova
    k.stroje["hostitel"].sluzby[SK.CASOVAC] = {"enabled", "active"}
    assert zle(k) == ["Skúšobňa cudzích riešení je vypnutá, ale jej časovač beží."]
    k10.KROK.sprav(k)
    assert zle(k) == [] and not bezi_casovac(k)


def test_programy_skusobne_stacia_samy(tmp_path):
    for p in SK.PROGRAMY:
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_bytes((k10.REPO / p).read_bytes())
    kod = "import sys; sys.path.insert(0, sys.argv[1]); import kardea_skusobna as ks; print(ks.VNUTRI.is_file())"
    v = subprocess.run([sys.executable, "-I", "-c", kod, tmp_path / "jadro/kardea/bin"], capture_output=True, timeout=60)
    assert v.stdout.split() == [b"True"], v.stderr


def test_skusobnu_zapne_len_clovek_a_vie_co_zapina(k, sk, capsys):
    assert sk("skusobna", "zapni", terminal=False) == 3 and "len človek" in capsys.readouterr().err
    assert sk("skusobna", "zapni", vstup="nie") == 1 and not (ks.PRIECINOK / "zapnuta").exists() and not bezi_casovac(k)
    text = capsys.readouterr().out
    for veta in ("Nevidí internet, domácu sieť", "Úplnú istotu nedá žiadna ochrana", "0,6 kWh za mesiac", "asi 12 centov",
                 f"{ks.DENNE // 60} minút denne jedno jadro procesora a 1 GB pamäte", "bin/domov skusobna vypni"):
        assert veta in text, veta
    assert "CPUQuota=100%" in ks._ODDELENIE and ks.PAMAT == "1G"                             # toľko, koľko sľubuje text
    assert sk("skusobna", "stav", terminal=False) == 0 and "je vypnutá. Zapnúť ju smie len človek" in capsys.readouterr().out
    assert sk("skusobna", "zapni") == 0 and (ks.PRIECINOK / "zapnuta").exists() and bezi_casovac(k) and zle(k) == []
    k10.KROK.sprav(k)
    assert (ks.PRIECINOK / "zapnuta").exists() and bezi_casovac(k)                           # čo si človek zvolil, ostane
    capsys.readouterr()
    assert sk("skusobna", "stav", "--json") == 0
    assert "Dnes skúšala 0 z najviac 60 minút." in json.loads(capsys.readouterr().out)["vety"][0]
    assert sk("skusobna", "vypni", terminal=False) == 0 and not (ks.PRIECINOK / "zapnuta").exists() and not bezi_casovac(k)
    assert "nič po skúškach neostalo" in capsys.readouterr().out
    assert sk("skusobna") == sk("skusobna", "stav", "--samo") == 2


def test_vypnutie_plati_aj_ked_stroj_agenti_neodpoveda(k, sk, capsys, monkeypatch):
    sk("skusobna", "zapni")

    def nejde():
        raise ks.ChybaSiete("bezi_ina", "Skúška sa nedá zastaviť.")
    monkeypatch.setitem(ks.PRIKAZY, "vypni", nejde)
    assert sk("skusobna", "vypni") == 1 and not bezi_casovac(k)
    chyba = capsys.readouterr().err
    assert "Nová skúška sa už nespustí" in chyba and "zopakujte bin/domov skusobna vypni" in chyba and "neostalo" not in chyba


def test_vypnuty_modul_a_obnova_zo_zalohy_skusobnu_vypnu(k, sk, capsys):
    s, h = k.stroje["mozog"], k.stroje["hostitel"]
    sk("skusobna", "zapni")
    s.modul(False)
    k10.KROK.sprav(k)
    assert not (ks.PRIECINOK / "zapnuta").exists() and not set(SK.JEDNOTKY) & set(h.subory) and zle(k) == []
    assert sk("skusobna", "zapni") == 1 and "modul zapni agenti" in capsys.readouterr().err
    s.modul(True)
    ks.zapni()                                                       # stroj agenti je zo zálohy, počítač je nový
    k10.KROK.sprav(k)
    assert not (ks.PRIECINOK / "zapnuta").exists() and not bezi_casovac(k)


@pytest.fixture
def caka(k, sk, monkeypatch):
    """Zapnutá skúšobňa s jednou čakajúcou ponukou. Vráti, ktoré ponuky sa začali skúšať."""
    sk("skusobna", "zapni")
    skusane = []

    def vyskusaj(karantena, sha, kde, nesmie):
        skusane.append(sha)
        for _ in range(100):                                         # skutočný beh sa pýta každú sekundu
            if nesmie():
                raise ks.ChybaSiete("prerusena", "x")
            if skusane[1:]:
                break
            time.sleep(0.05)
        return {**ks.nebezalo(sha, ""), "vysledok": "presla", "testov": 3}
    monkeypatch.setattr(ks, "vyskusaj", vyskusaj)
    monkeypatch.setattr(ks, "caka", lambda s: [SHA])
    k.stroje["agenti"].volania.clear()
    return skusane


def _aktualizacia(monkeypatch, po: int):
    """Aktualizácia sa začne po `po` otázkach."""
    otazky = []

    @contextlib.contextmanager
    def jediny_beh():
        otazky.append(1)
        if len(otazky) > po:
            raise A.PraveBezi("Aktualizácia práve beží.")
        yield
    monkeypatch.setattr(A, "jediny_beh", jediny_beh)


@pytest.mark.parametrize("co, veta", [
    (["noc"], "doma má byť ticho"), (["budik"], "zvoní budík"), (["rozhovor"], "sa práve rozpráva"), (None, "neodpovedá"),
    ("aktualizacia", "beží aktualizácia"), ("vypnuta", "Skúšobňa je vypnutá."), ("strop", "čas na skúšanie sa minul"),
    ("prazdna", "nič nečaká"), ("bezi", "Skúška už beží.")])
def test_casovac_neskusa_ked_sa_nesmie(k, sk, caka, co, veta, monkeypatch, capsys):
    if co == "aktualizacia":
        _aktualizacia(monkeypatch, 0)
    elif co == "vypnuta":
        ks.vypni()
    elif co == "strop":
        monkeypatch.setattr(ks, "DENNE", 2 * ks.CAS - 1)
    elif co == "prazdna":
        monkeypatch.setattr(ks, "caka", lambda s: [])
    elif co == "bezi":
        monkeypatch.setattr(ks, "_sam", lambda: (_ for _ in ()).throw(ks.ChybaSiete("bezi_ina", "Práve beží iná skúška.")))
    else:
        k.stroje["mozog"].pokoj = [co]
    capsys.readouterr()
    assert sk("skusobna", "--samo", terminal=False) == 0 and veta in capsys.readouterr().out
    assert caka == [] and not [v for v in k.stroje["agenti"].volania if v[0] == "touch"]


def test_casovac_vyskusa_ponuku_a_povolenie_po_sebe_zmaze(k, sk, caka, capsys):
    caka.append("už sa nečaká")
    capsys.readouterr()
    assert sk("skusobna", "--samo", terminal=False) == 0 and capsys.readouterr().out == f"Ponuka {SHA[:12]}: presla, testov 3.\n"
    assert caka[1:] == [SHA] and not (ks.PRIECINOK / "povolenie").exists()
    assert ks.stav()["ponuky"][SHA]["vysledok"]["vysledok"] == "presla"


@pytest.mark.parametrize("co", ("rozhovor", "aktualizacia", "výpadok Home Assistanta"))
def test_ked_sa_pokoj_narusi_skuska_sa_zastavi(k, sk, caka, co, monkeypatch, capsys):
    if co == "aktualizacia":
        _aktualizacia(monkeypatch, 3)
    k.stroje["mozog"].pokoj = [[], [], [], {"rozhovor": [co]}.get(co, None if "výpadok" in co else [])]
    capsys.readouterr()
    assert sk("skusobna", "--samo", terminal=False) == 0 and "nebezalo prerusena" in capsys.readouterr().out
    assert caka == [SHA] and not (ks.PRIECINOK / "povolenie").exists()


@pytest.mark.parametrize("zmena, kod", [("strop", 3), ("program", 1)])
def test_skusobna_po_odpovedi_overi_podmienky(k, sk, monkeypatch, zmena, kod):
    def odpoved():
        with K.jeden_krok():
            if zmena == "strop":
                monkeypatch.setattr(ks, "DENNE", ks.DENNE * 2)
            else:
                k.stroje["agenti"].subory.pop(SK.ZNACKA)
        return "áno"

    assert sk("skusobna", "zapni", vstup=odpoved) == kod
    assert not bezi_casovac(k) and not (ks.PRIECINOK / "zapnuta").exists()
