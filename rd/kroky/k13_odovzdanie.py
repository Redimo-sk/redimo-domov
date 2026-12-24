"""Krok 13-odovzdanie: domácnosť preberá človek.

Krok overí celok, zapne to, čo sa má diať samo (aktualizácie a nočnú kontrolu), a pripraví doklad, v ktorom je po
slovensky, čo dom vie a ako s ním žiť. Potom človek s agentom vyskúša tri veci a agentovi odoberie prístup.
Záloha (12) a kanál (11) odovzdanie nezdržia, krok len povie, čo v nich chýba. Cudzie kľúče krok nemaže, len ukáže.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import time
from types import SimpleNamespace

from rd import aktualizacia as A
from rd import kroky as K
from rd import odovzdanie as O
from rd import vydanie, zaloha
from rd.kontext import ChybaNastavenia
from rd.kroky import Krok, Zistenie
from rd.kroky import k12_zalohy as k12
from rd.kroky.k02_mozog import REPO
from rd.kroky.k03_trezor import CLOVEK_TEXT as RADA_KOD
from rd.kroky.k03_trezor import POTVRDENIE, nahrad_subor
from rd.kroky.k04_ha import rozbor_zisteni
from rd.kroky.k05_ucty import BRANA
from rd.kroky.k06_domacnost import PROFIL
from rd.kroky.k09_moduly import KROKY as KROKY_MODULOV
from rd.kroky.k09_moduly import PROGRAM as MODULY
from rd.kroky.k11_kanal import kluce_redima
from rd.stroj import ChybaPrikazu, Nasucho
from rd.vydanie import ChybaVydania

DOKLAD_HTML = "/etc/redimo-domov/odovzdanie.html"
DOKLAD_MD = "/etc/redimo-domov/odovzdanie.md"
KARTICKA_HTML = "/etc/redimo-domov/karticka.html"      # pre hostí, s menom asistentky z profilu
DOKLAD_MOZOG = "/etc/kardea/odovzdanie.md"             # odtiaľ ho číta program pre Home Assistant
VYSLEDKY = "/var/lib/redimo-domov/odovzdanie.json"
POMOC = "/opt/kardea/bin/kardea_ha_pomoc.py"
PROGRAMY = ("kardea_ha_pomoc.py", "kardea_ha_priprava.py", "kardea_domacnost.py")
JEDNOTKY_V_REPO = REPO / "instalacia" / "hostitel" / "systemd"
CASOVACE = {"redimo-domov-aktualizacia": "Časovač aktualizácií", "redimo-domov-kontrola": "Časovač nočnej kontroly"}
NEBLOKUJU = ("11-kanal", "12-zalohy")
NEDOKONCENE = "Nedokončené, odovzdanie to nezdrží: "
RADA = "Spustite krok 13-odovzdanie."
RADA_SKUSKA = "Spustite bin/domov skus-s-clovekom a prejdite navrhnuté veci s človekom."
AUTORIZOVANE = ("/root/.ssh/authorized_keys", "/root/.ssh/authorized_keys2")
VLASTNE_KLUCE = ("/root/.ssh/id_rsa.pub", "/root/.ssh/id_ed25519.pub", "/root/.ssh/id_ecdsa.pub")
KLUC_RE = re.compile(r"(?:^|\s)((?:ssh|ecdsa|sk)-[\w@.-]+)\s+(AAAA[A-Za-z0-9+/]+=*)(?:\s+(.*))?$")
CHYBY = (ChybaPrikazu, ChybaNastavenia, ChybaVydania, OSError)


# --- kľúče na prihlásenie do počítača ----------------------------------------

def rozbor_klucov(text: str) -> dict:
    """Riadky authorized_keys: kľúč -> popis. Riadok, ktorému nerozumieme, ostáva celý, aby sa nestratil."""
    kluce = {}
    for riadok in (r.strip() for r in text.splitlines()):
        if riadok and not riadok.startswith("#"):
            m = KLUC_RE.search(riadok)
            popis = m[3] if m and m[3] else ""
            kluce[m[2] if m else riadok] = "".join(c for c in popis if c.isprintable())
    return kluce


def odtlacok(kluc: str) -> str:
    """Rovnaký odtlačok, aký ukazuje ssh-keygen."""
    try:
        obsah = base64.b64decode(kluc, validate=True)
    except (binascii.Error, ValueError):
        return "nečitateľný riadok"
    return "SHA256:" + base64.b64encode(hashlib.sha256(obsah).digest()).decode("ascii").rstrip("=")


def _text(s, cesta: str) -> str:
    """Obsah súboru; keď súbor nie je, prázdny text. Iná chyba čítania sa nesmie tváriť ako prázdny súbor."""
    try:
        return s.citaj(cesta).decode("utf-8", "replace")
    except FileNotFoundError:
        return ""


def cudzie_kluce(h) -> list:
    """Kľúče, ktorými sa dá prihlásiť, okrem vlastného kľúča tohto počítača (ten si pridáva Proxmox)."""
    vlastne = {k for cesta in VLASTNE_KLUCE for k in rozbor_klucov(_text(h, cesta))}
    vsetky = {k: p for cesta in AUTORIZOVANE for k, p in rozbor_klucov(_text(h, cesta)).items()}
    return [f"„{popis or 'bez mena'}“ ({odtlacok(k)})" for k, popis in vsetky.items() if k not in vlastne]


# --- podpísané vydanie --------------------------------------------------------

class _RovnakaVerzia(A.Aktualizacia):
    """Stiahne vydanie tej istej verzie, z akej beží inštalácia z Gitu.

    Aktualizácia ho odmietne, lebo nie je novšie. Podpis, súpis aj odtlačky sa overia rovnako prísne, len sa ako
    dnešná verzia uvedie najstaršia, z ktorej vydanie dovoľuje prejsť. Že ide o tú istú verziu, vyberá volajúci.
    """

    def __init__(self, k, najstarsia: str, cas):
        super().__init__(k, cas=cas)
        self._najstarsia = najstarsia

    def verzia(self) -> str:
        return self._najstarsia


def zapni_vydanie(k, cas) -> str:
    """Rozbalí a zapne podpísané vydanie dnešnej verzie. Vráti vetu pre človeka, prázdnu, keď netreba nič."""
    if vydanie.aktualna(A.KOREN):
        return ""
    a, n = A.Aktualizacia(k, cas=cas), A.nacitaj_nastavenie()
    if a._nenastavene(n):
        return a._nenastavene(n)
    verzia = a.verzia()
    with A.jediny_beh():
        v = next((v for v in a._zoznam(n).vydania if v.verzia == verzia), None)
        if v is None:
            return f"Vydanie {verzia} nie je v zozname vydaní, domácnosť beží ďalej z priečinka inštalácie."
        a._over_miesto(4 * v.velkost + A.REZERVA)
        with a._docasny() as p:
            a._rozbal(_RovnakaVerzia(k, v.najstarsia, cas)._stiahni(v, n["adresa"], p))
        # Rovnaký zápis ako zapnutá verzia znamená, že pred ňou žiadna nebola a `domov vrat` sa nemá kam vrátiť.
        vydanie._zapis_text(os.path.join(A.KOREN, ".predosla"), verzia + "\n")
        vydanie.prepni(A.KOREN, verzia)
    return f"Domácnosť beží z podpísaného vydania {verzia}."


# --- krok ---------------------------------------------------------------------

class Odovzdanie(Krok):
    id = "13-odovzdanie"
    nazov = "Odovzdanie domácnosti človeku"
    zavisi = ("09-moduly",)
    clovek = ("Vyskúšajte s agentom tri veci, ktoré navrhne bin/domov skus-s-clovekom. Prečítajte si doklad o odovzdaní. "
              "Keď agent skončí, odoberte mu prístup podľa dokladu.")

    def __init__(self, cas=time.time, miestny=time.localtime, kroky=K.nacitaj_kroky):
        self.cas, self.miestny, self.kroky = cas, miestny, kroky

    # --- fakty ----------------------------------------------------------------

    def _mozog(self, k):
        s = k.stroje.get("mozog")
        if s is None:
            raise ChybaPrikazu("Stroj mozog nie je zapojený. Najprv dokončite krok 01-stroje.")
        return s

    def _z_profilu(self, k) -> dict:
        s = self._mozog(k)
        try:
            f = {pole: json.loads(s.citaj(f"{PROFIL}/{subor}.json")) for pole, subor in (
                ("profil", "domacnost"), ("roly", "roly"), ("miestnosti", "miestnosti"))}
            f["moduly"] = json.loads(s.spusti([MODULY, "zoznam"], over=False, cita=True).text)
            if any("zapnuty" not in m for m in f["moduly"]):
                raise ValueError
        except (ValueError, TypeError):
            raise ChybaPrikazu("Profil domácnosti alebo zoznam modulov sa nedá prečítať. "
                               "Spustite kontrolu krokov 06-domacnost a 09-moduly.") from None
        return f

    def _ucty(self, k) -> tuple:
        m = re.search(r"Účty AI: ([^.\n]+)", self._mozog(k).spusti([BRANA, "over"], over=False, cita=True).text)
        if not m:
            raise ChybaPrikazu("Nedá sa zistiť, aký účet AI má domácnosť. Spustite kontrolu kroku 05-ucty.")
        return tuple(u.strip() for u in m[1].split(",") if u.strip() != "žiadny")

    def _zalohy(self, k, h) -> dict | None:
        zal = k.nastavenie.get("zalohy")
        if not zal:
            return None
        try:
            uloha = k12.nasa_uloha(h)
            bezi = uloha is not None and not k12.rozdiely_ulohy(uloha, k12.zelana_uloha(zal, zaloha.nase_stroje(h)))
        except ChybaPrikazu:                    # čo je so zálohou zle, povie krok 12
            bezi = False
        return {"ulozisko": zal["ulozisko"], "cas": zal["cas"], "bezi": bezi}

    def _skuska_obnovy(self, h) -> dict | None:
        s = zaloha.nacitaj_stav(h).get("skuska")
        if not s:
            return None
        c = self.miestny(s["cas"])
        return {"datum": f"{c.tm_mday}. {c.tm_mon}. {c.tm_year}", "ok": s["ok"]}

    def _fakty(self, k) -> O.Fakty:
        h, z_profilu = k.stroje["hostitel"], self._z_profilu(k)
        a, n = A.Aktualizacia(k), A.nacitaj_nastavenie()
        navody = {m["id"]: REPO / "jadro" / "moduly" / m["id"] / "NAVOD.md" for m in z_profilu["moduly"]}
        kanal = "zapnuty" if z_profilu["profil"]["moduly"].get("kanal") else "vypnuty"
        return O.Fakty(
            **z_profilu, verzia=a.verzia(), ucty=self._ucty(k), zalohy=self._zalohy(k, h), skuska=self._skuska_obnovy(h),
            navody={i: c.read_text(encoding="utf-8") for i, c in navody.items() if c.is_file()},
            aktualizacie={"nastavene": not a._nenastavene(n), "bezpecnostne": n["bezpecnostne"], "funkcne": n["funkcne"]},
            kanal=kanal if kluce_redima() else "nepripraveny",
            kroky=tuple(m for m, krok in KROKY_MODULOV.items() if krok in self.kroky()))

    def _doklady(self, k) -> list:
        """Čo má kde byť: (stroj, cesta, text, práva, vlastník)."""
        f = self._fakty(k)
        bloky = O.doklad(f)
        h, md = k.stroje["hostitel"], O.markdown(bloky)
        karticka = O.karticka((REPO / "docs" / "karticka.html").read_text(encoding="utf-8"), f)
        return [(h, DOKLAD_HTML, O.html(bloky), 0o644, "root:root"), (h, DOKLAD_MD, md, 0o644, "root:root"),
                (h, KARTICKA_HTML, karticka, 0o644, "root:root"),
                (self._mozog(k), DOKLAD_MOZOG, md, 0o640, "root:kardea")]

    # --- kontrola (len číta) ----------------------------------------------------

    def over(self, k) -> list[Zistenie]:
        return self._over_kroky(k) + self.vlastne(k)

    def vlastne(self, k) -> list[Zistenie]:
        """Kontrola bez predošlých krokov. Nočná kontrola ich spúšťa sama, dvakrát netreba."""
        z = []
        for cast in (self._over_casovace, self._over_vydanie, self._over_doklad, self._over_stranku, self._over_kod,
                     self._over_skusku, self._over_pristup):
            try:
                z += cast(k)
            except CHYBY as e:
                z.append(Zistenie(False, str(e), "Opravte príčinu a spustite kontrolu znova."))
        return z

    def _over_kroky(self, k) -> list:
        z, vsetko = [], True
        for id_, krok in sorted(self.kroky().items()):
            if id_ >= self.id:
                continue
            try:
                zistenia = K.over_krok(krok, k) or [Zistenie(False, "Kontrola nič nezistila.")]
            except CHYBY as e:
                zistenia = [Zistenie(False, str(e))]
            zle = [x for x in zistenia if not x.ok]
            if id_ in NEBLOKUJU:
                z += [Zistenie(True, f"{NEDOKONCENE}{x.co} {x.rada}".strip()) for x in zle]
            elif zle:
                vsetko = False
                z.append(Zistenie(False, f"Krok {id_} nie je v poriadku: {zle[0].co}",
                                  zle[0].rada or f"Spustite bin/domov over {id_}."))
        return ([Zistenie(True, "Predošlé kroky, ktoré domácnosť používa, sú v poriadku.")] if vsetko else []) + z

    def _stav(self, h, otazka: str, casovac: str) -> str:
        return h.spusti(["systemctl", otazka, casovac], over=False, cita=True).text.strip()

    def _over_casovace(self, k) -> list:
        h, z = k.stroje["hostitel"], []
        for meno, popis in CASOVACE.items():
            ok = (self._stav(h, "is-active", f"{meno}.timer") == "active"
                  and self._stav(h, "is-enabled", f"{meno}.timer") == "enabled")
            z.append(Zistenie(ok, f"{popis} {'beží' if ok else 'nebeží'}.", RADA))
        return z

    def _over_vydanie(self, k) -> list:
        nenastavene, verzia = A.Aktualizacia(k)._nenastavene(A.nacitaj_nastavenie()), vydanie.aktualna(A.KOREN)
        if nenastavene:
            return [Zistenie(True, NEDOKONCENE + nenastavene)]
        if verzia is None:
            return [Zistenie(True, f"{NEDOKONCENE}Domácnosť beží z priečinka inštalácie, podpísané vydanie ešte nie je "
                                   f"zapnuté. {RADA}")]
        return [Zistenie(True, f"Domácnosť beží z podpísaného vydania {verzia}.")]

    def _over_doklad(self, k) -> list:
        ok = all(self._sedi(*d[:3]) for d in self._doklady(k))
        return [Zistenie(ok, "Doklad o odovzdaní zodpovedá dnešnému stavu domácnosti." if ok
                         else "Doklad o odovzdaní chýba alebo nezodpovedá dnešnému stavu domácnosti.", RADA)]

    @staticmethod
    def _sedi(s, cesta: str, text: str) -> bool:
        try:
            return s.citaj(cesta) == text.encode("utf-8")
        except (OSError, ChybaPrikazu):          # v kontajneri zlyhá `cat`, na počítači otvorenie súboru
            return False

    def _over_stranku(self, k) -> list:
        return rozbor_zisteni(self._mozog(k).spusti([POMOC, "over"], cas=300, over=False, cita=True).text,
                              "Doklad ešte nie je pripravený pre Home Assistant.", RADA)

    def _over_kod(self, k) -> list:
        ok = self._mozog(k).spusti(["test", "-f", POTVRDENIE], over=False, cita=True).kod == 0
        return [Zistenie(ok, "Človek potvrdil, že má odložený obnovovací kód trezora." if ok
                         else "Človek ešte nepotvrdil, že má odložený obnovovací kód trezora.", RADA_KOD)]

    def _over_skusku(self, k) -> list:
        vysledky = self._vysledky(k.stroje["hostitel"])
        ano = [i for i, v in vysledky.items() if v["vysledok"] == "ano"]
        nie = [i for i, v in vysledky.items() if v["vysledok"] == "nie"]
        ok = len(ano) >= O.TREBA_ANO
        return [Zistenie(ok, "Človek vyskúšal tri veci a fungovali." if ok
                         else f"Skúška s človekom nie je hotová, overené sú {len(ano)} z {O.TREBA_ANO} vecí.",
                         (f"Nefungovalo: {', '.join(nie)}. Nájdite príčinu a skúšku zopakujte. " if nie else "")
                         + RADA_SKUSKA)]

    def _over_pristup(self, k) -> list:
        """Agent krok ešte len dokončuje, preto cudzí kľúč nie je chyba. Človek o ňom musí vedieť."""
        try:
            kluce = cudzie_kluce(k.stroje["hostitel"])
        except (OSError, ChybaPrikazu):
            return [Zistenie(True, "Nedá sa overiť, kto sa môže do počítača prihlásiť kľúčom. Pozrite súbor "
                                   f"{AUTORIZOVANE[0]} podľa dokladu, časť Keď agent skončí.")]
        if not kluce:
            return [Zistenie(True, "Správca počítača nemá povolený žiadny cudzí kľúč na prihlásenie.")]
        return [Zistenie(True, f"Do počítača sa ako správca dá prihlásiť cudzím kľúčom: {', '.join(kluce)}. Keď agent "
                               f"skončí, odoberte mu ho. Postup je v doklade, časť Keď agent skončí.")]

    # --- vykonanie (opakovateľné) ------------------------------------------------

    def sprav(self, k) -> None:
        h = k.stroje["hostitel"]
        if h.spusti(["test", "-f", f"{A.KOREN}/bin/domov"], over=False, cita=True).kod != 0:
            raise ChybaPrikazu(f"V {A.KOREN} nie je Redimo Domov, časovače by nemali čo spúšťať. Skopírujte tam celý "
                               f"priečinok a krok zopakujte.")
        self._vydanie(k, h)
        self._casovace(h)
        for s, cesta, text, prava, vlastnik in self._doklady(k):
            if not self._sedi(s, cesta, text):
                s.spusti(["mkdir", "-p", os.path.dirname(cesta)])
                s.zapis(cesta, text, prava=prava, vlastnik=vlastnik)
        self._stranka(k, h)
        k.zapis(f"Doklad pre človeka je v {DOKLAD_HTML}. Skopírujte mu ho, nech si ho prečíta a vytlačí. "
                f"Kartička k hlasovej jednotke pre hostí je v {KARTICKA_HTML}.")
        k.zapis("Keď agent skončí, človek mu odoberie prístup:\n" + "\n".join(
            f"{i}. {x.replace('`', '')}" for i, x in enumerate(O.ODOBRATIE, 1)))

    def _vydanie(self, k, h) -> None:
        if isinstance(h, Nasucho):               # vydanie sa zapisuje priamo na disk, nie cez stroj
            k.zapis("Naostro by sa ešte zaplo podpísané vydanie, ak je pre túto verziu dostupné.")
            return
        try:
            text = zapni_vydanie(k, self.cas)
        except CHYBY as e:                       # domácnosť beží aj z priečinka inštalácie
            text = f"Podpísané vydanie sa teraz nepodarilo zapnúť: {e} Domácnosť beží ďalej ako doteraz."
        if text:
            k.zapis(text)

    def _casovace(self, h) -> None:
        zmena = {meno: [nahrad_subor(h, JEDNOTKY_V_REPO / f"{meno}.{druh}", f"/etc/systemd/system/{meno}.{druh}", 0o644)
                        for druh in ("service", "timer")] for meno in CASOVACE}
        if any(map(any, zmena.values())):
            h.spusti(["systemctl", "daemon-reload"])
        for meno in CASOVACE:
            casovac = f"{meno}.timer"
            if self._stav(h, "is-enabled", casovac) != "enabled":
                h.spusti(["systemctl", "enable", casovac])
            if any(zmena[meno]) or self._stav(h, "is-active", casovac) != "active":
                h.spusti(["systemctl", "restart", casovac])

    def _stranka(self, k, h) -> None:
        s = self._mozog(k)
        for meno in PROGRAMY:
            nahrad_subor(s, REPO / "jadro" / "kardea" / "bin" / meno, f"/opt/kardea/bin/{meno}", 0o755)
        out = s.spusti([POMOC, "nastav"], cas=300, over=False)
        if not isinstance(h, Nasucho):
            for z in rozbor_zisteni(out.text, "Doklad sa do Home Assistanta nepodarilo vložiť.", RADA):
                k.zapis(f"{z.co} {z.rada}".strip())

    # --- skúška s človekom --------------------------------------------------------

    def _vysledky(self, h) -> dict:
        try:
            vysledky = json.loads(_text(h, VYSLEDKY) or "{}").get("skuska", {})
            if all(v["vysledok"] in ("ano", "nie") for v in vysledky.values()):
                return vysledky
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
        raise ChybaPrikazu(f"Súbor {VYSLEDKY} sa nedá prečítať. Pozrite ho a poškodený premenujte.")

    def skus_s_clovekom(self, k, id_=None, vysledok=None, poznamka="") -> tuple:
        """Navrhne tri veci alebo zapíše výsledok jednej. Vráti kód (0 hotové alebo zapísané, 2 neznáma vec, 3 treba
        človeka) a údaje."""
        h, navrhy = k.stroje["hostitel"], O.navrhy(SimpleNamespace(**self._z_profilu(k)))
        vysledky = self._vysledky(h)
        if id_ is not None:
            if id_ not in navrhy:
                k.zapis(f"Vec '{id_}' v návrhu nie je. Možné sú: {', '.join(navrhy)}.")
                return 2, {}
            vysledky = {**vysledky, id_: {"vysledok": vysledok, "poznamka": poznamka, "cas": int(self.cas())}}
            h.spusti(["mkdir", "-p", os.path.dirname(VYSLEDKY)])
            h.zapis(VYSLEDKY, json.dumps({"skuska": vysledky}, ensure_ascii=False, indent=2) + "\n")
        hotovo = sum(v["vysledok"] == "ano" for v in vysledky.values()) >= O.TREBA_ANO
        veci = [{"id": i, "co": co, "vysledok": vysledky.get(i, {}).get("vysledok")} for i, co in navrhy.items()]
        udaje = {"hotovo": hotovo, "navrh": veci[:O.TREBA_ANO], "nahradne": veci[O.TREBA_ANO:]}
        self._vypis_skusku(k, udaje, id_)
        return 0 if hotovo or id_ is not None else 3, udaje

    @staticmethod
    def _vypis_skusku(k, udaje: dict, zapisane) -> None:
        if zapisane is not None:
            k.zapis(f"Výsledok „{zapisane}“ je zapísaný.")
        if udaje["hotovo"]:
            k.zapis("Skúška s človekom je hotová, tri veci fungovali.")
            return
        slovo = {"ano": "áno", "nie": "nie", None: "ešte nevyskúšané"}
        k.zapis("Prejdite s človekom tieto veci, jednu po druhej:")
        for v in udaje["navrh"]:
            k.zapis(f"- {v['id']} ({slovo[v['vysledok']]}): {v['co']}")
        k.zapis("Keď sa niektorá u vás nedá vyskúšať, vezmite namiesto nej:")
        for v in udaje["nahradne"]:
            k.zapis(f"- {v['id']} ({slovo[v['vysledok']]}): {v['co']}")
        k.zapis("Výsledok zapíšte tak, ako ho povedal človek: bin/domov skus-s-clovekom <vec> ano, alebo nie s poznámkou.")


KROK = Odovzdanie()
