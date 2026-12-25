"""Spojenie medzi uzlami: tenká vrstva pod výmenou (docs/SIET.md, Ako sa uzly spoja).

Obsah je podpísaný, preto na ceste nezáleží. Cesta len doručí bajty žiadosti a odpovede tomu, koho sieťový kľúč
overila. Skúšajú sa všetky naraz a platí prvá, ktorá odpovie. Cesta, na ktorej sa rozhovor pretrhol, je hodinu až
posledná možnosť: relé, ktoré niečo zahadzuje, tak výmenu len spomalí.

  over_zoznam(z, poverenia)     podpísaný zoznam relé a adresa centrály
  vyber_rele(z, dobrovolnicke)  relé, ktoré smie uzol použiť
  CestaIroh, CestaHttps         dve cesty; ďalšia len doplní `moznosti`
  Spojenia.rozhovor(kto, …)     jeden rozhovor cez prvú cestu, ktorá ide
  Skupina                       oddelený rozhovor domov jednej skupiny tým istým spojením

Uzol sa nikdy nepripojí na server, ktorý nie je v podpísanom zozname. Keď zoznam chýba, nespojí sa s nikým.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import re
import secrets
import socket
import ssl
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone

from . import preukaz as pr
from . import zapis
from .vymena import MAX_SPRAVA, Priebeh, Strop
from .zapis import ChybaSiete, proto

OZNACENIE_SIETE = "redimo-domov/siet/1"
OZNACENIE_SKUPINY = "redimo-domov/skupina/1"
CAS_SPOJENIA = 20               # sekúnd na nájdenie prvej cesty
CAS_ODPOVEDE = 30               # sekúnd na jednu odpoveď
CAS_PRVEJ = 10                  # sekúnd na prvú žiadosť od toho, kto sa pripojil
ZLA_CESTA = timedelta(hours=1)
MAX_SPOJENI = 32                # naraz prijatých
MAX_OD_UZLA = 4                 # z toho od jedného uzla, aby jeden neobsadil všetky
HTTPS_CESTA = "/siet/v1/vymena"
HTTPS_ODCHYLKA = timedelta(minutes=5)


class ChybaSpojenia(Exception):
    """Druhá strana sa touto cestou nedá zastihnúť."""


# --- podpísaný zoznam relé --------------------------------------------------------------------------------------

_ADRESA = proto._vzor(r"https://[a-z0-9](?:[a-z0-9.-]{0,200}[a-z0-9])?")
_TVAR_ZOZNAMU = {
    "v": proto._cislo(1, 1), "seria": zapis.SERIA, "centrala": proto._null(_ADRESA),
    "rele": proto._zoznam(0, 32, proto._objekt(
        adresa=_ADRESA, prevadzkuje=proto._jedno("redimo", "zmluva", "dobrovolnik"))),
    "kid": zapis.KLUC, "sig": zapis.PODPIS}


def zoznam_rele(par, *, seria: int, centrala, rele) -> dict:
    """Zoznam podpísaný pracovným kľúčom centrály."""
    z = {"v": 1, "seria": seria, "centrala": centrala, "rele": list(rele), "kid": par.kid}
    return {**z, "sig": zapis.podpis(par, zapis.vstup("rele", z))}


def over_zoznam(z, poverenia, hlavny: str) -> dict:
    """Zoznam musí podpísať pracovný kľúč, ktorý poveril hlavný kľúč centrály z vydania."""
    pr._over_tvar(_TVAR_ZOZNAMU, z, "zoznam relé")
    for p in poverenia:
        pr.over_poverenie(p, hlavny)
    najnovsie = max(poverenia, key=lambda p: p["seria"], default=None)
    kluce = [p["pracovny"] for p in poverenia if p is najnovsie or najnovsie["stare_plati"]]
    if not any(zapis.kid(k) == z["kid"] and zapis.podpis_sedi(k, z["sig"], zapis.vstup("rele", z)) for k in kluce):
        raise ChybaSiete("podpis", "Zoznam relé nepodpísala centrála. Nepoužije sa, sieť zatiaľ zostane odpojená.")
    return z


def vyber_rele(z, dobrovolnicke: bool = False) -> list:
    """Relé dobrovoľníka vidí adresu domácnosti, preto len so súhlasom majiteľa."""
    return [r["adresa"] for r in z["rele"] if dobrovolnicke is True or r["prevadzkuje"] != "dobrovolnik"]


# --- rámce ------------------------------------------------------------------------------------------------------------


async def posli_ramec(prud, bajty: bytes):
    """Štyri bajty dĺžky a obsah. Prázdny rámec je mlčanie."""
    await prud.zapis(len(bajty).to_bytes(4, "big") + bajty)


async def citaj_ramec(prud) -> bytes:
    dlzka = int.from_bytes(await prud.citaj(4), "big")
    if dlzka > MAX_SPRAVA:
        raise ChybaSpojenia("druhá strana posiela priveľkú správu")
    return await prud.citaj(dlzka) if dlzka else b""


class Kanal:
    """Otvorené spojenie s jedným uzlom pre jeden druh rozhovoru. `cez` je meno cesty."""

    def __init__(self, prud, cez: str):
        self.prud, self.cez = prud, cez

    async def spytaj(self, bajty: bytes) -> bytes:
        await posli_ramec(self.prud, bajty)
        if not (odpoved := await citaj_ramec(self.prud)):
            raise ChybaSpojenia("druhá strana neodpovedá")
        return odpoved

    async def zavri(self):
        await self.prud.zavri()


# --- cesty --------------------------------------------------------------------------------------------------------------


class Cesta:
    """Ďalšia cesta doplní len `moznosti`: dvojice (meno, funkcia, ktorá otvorí Kanal)."""

    def moznosti(self, kto: str, oznacenie: str) -> list:
        raise NotImplementedError

    async def zavri(self):
        pass


def _slucky() -> list:
    """Slučka oboch rodín adries. Ktorá sa nezadá, tú knižnica otvorí do celého sveta (overené s iroh 2.0.0)."""
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as s:
            s.bind(("::1", 0))
        return ["127.0.0.1:0", "[::1]:0"]
    except OSError:                     # stroj bez IPv6
        return ["127.0.0.1:0"]


class KniznicaIroh:
    """Jediné miesto, ktoré pozná knižnicu iroh (overené s 2.0.0, skusky/siet_spojenie.py). Keď sa jej rozhranie líši,
    uzol sa radšej nespojí, než by použil servery výrobcu alebo prezradil adresu domácnosti.

    Každé relé má vlastný bod s tým istým kľúčom. Jeden spoločný by bol pripojený len na jedno relé a po jeho
    výpadku by bol dom desiatky sekúnd nedostupný; takto ho zastihne ktorékoľvek hneď."""

    def __init__(self, iroh=None):
        if iroh is None:
            try:
                import iroh
            except ImportError:
                raise ChybaSiete("kniznica", "Knižnica iroh na stroji nie je, sieť ide zatiaľ len cez centrálu.") from None
        self.iroh, self.body, self._prislo, self._zber = iroh, {}, None, []

    async def spusti(self, semienko: bytes, rele: list, oznacenia, priame: bool):
        self._prislo = asyncio.Queue(MAX_SPOJENI)
        try:
            for r in rele:
                self.body[r] = await self._bod(semienko, r, oznacenia, priame)
        except (AttributeError, TypeError) as e:
            await self.zavri()
            raise ChybaSiete("kniznica", "Knižnica iroh má iné rozhranie, než program čaká. Sieť zostane odpojená, "
                             f"kým nevyjde oprava ({type(e).__name__}).") from None
        except BaseException:
            await self.zavri()
            raise
        self._zber = [asyncio.create_task(self._zbieraj(b)) for b in self.body.values()]

    async def _bod(self, semienko, rele, oznacenia, priame):
        i = self.iroh
        b = i.EndpointBuilder()
        b.apply_minimal()                                       # bez serverov a objavovania výrobcu
        b.relay_mode(i.RelayMode.custom_from_urls([rele]))
        # Od tejto verzie podpis pri prihlásení na relé platí len preň. Inak by sa ním cudzie relé vydávalo za dom na inom.
        b.min_relay_protocol_version(i.RelayProtocolVersion.V3)
        b.secret_key(semienko)
        b.alpns([o.encode("ascii") for o in oznacenia])
        for a in ([] if priame else _slucky()):                 # predvolene UDP len na slučke
            b.bind_addr(a)
        bod = await b.bind()
        if not priame and not all(a.startswith(("127.0.0.1:", "[::1]:")) for a in bod.bound_sockets()):
            await bod.close()
            raise ChybaSiete("adresa", "Knižnica iroh počúva aj mimo slučky a prezradila by adresu domácnosti. "
                             "Sieť zostane odpojená, kým nevyjde oprava.")
        return bod

    async def _zbieraj(self, bod):
        while (prislo := await bod.accept_next()) is not None:
            await self._prislo.put(prislo)

    async def spoj(self, kto: bytes, rele: str, oznacenie: str):
        """Adresa druhého uzla nesie len relé, nikdy priamu adresu."""
        i = self.iroh
        adresa = i.EndpointAddr(i.EndpointId.from_bytes(kto), rele, [])
        spojenie = await self.body[rele].connect(adresa, oznacenie.encode("ascii"))
        return await self._prud(spojenie, spojenie.open_bi)

    async def prijmi(self):
        """Ďalší, kto sa hlási, z ktoréhokoľvek relé. Na nič od neho nečaká, to robí až `otvor`."""
        return await self._prislo.get()

    async def otvor(self, prislo):
        """(sieťový kľúč druhej strany, označenie rozhovoru, prúd). Volá sa s časovým stropom."""
        spojenie = await (await prislo.accept()).connect()
        prud = await self._prud(spojenie, spojenie.accept_bi)
        return proto.b64url(bytes(spojenie.remote_id().to_bytes())), bytes(spojenie.alpn()).decode("ascii", "replace"), prud

    async def odmietni(self, prislo):
        await prislo.refuse()

    @staticmethod
    async def _prud(spojenie, otvor):
        try:
            return _PrudIroh(spojenie, await otvor())
        except BaseException:           # aj zrušenie po uplynutí času; inak by spojenie ostalo visieť
            spojenie.close(0, b"")
            raise

    async def zavri(self):
        for u in self._zber:
            u.cancel()
        body, self.body = list(self.body.values()), {}
        await asyncio.gather(*(b.close() for b in body), return_exceptions=True)
        if self._prislo is not None and not self._prislo.full():
            self._prislo.put_nowait(None)           # kto čaká na ďalšieho, skončí


class _PrudIroh:
    def __init__(self, spojenie, prud):
        self.spojenie, self.von, self.dnu = spojenie, prud.send(), prud.recv()

    async def zapis(self, bajty):
        await self.von.write_all(bajty)

    async def citaj(self, n):
        return bytes(await self.dnu.read_exact(n))

    async def zavri(self):
        self.spojenie.close(0, b"")


class CestaIroh(Cesta):
    """Priama sieť uzlov cez relé. Ktoré relé druhý uzol používa, sa nevie, preto je každé samostatná možnosť."""

    def __init__(self, semienko: bytes, rele: list, *, priame=False, kniznica=None):
        # Meno s koncovkou .invalid podľa RFC 6761 nikdy neexistuje. V zozname drží miesto relé, ktoré ešte nikto neprevádzkuje.
        # Knižnica by ho hľadala stále dokola, vyše sto otázkami DNS za minútu.
        rele = [r for r in rele if not r.endswith(".invalid")]
        if not rele:
            raise ChybaSiete("rele", "V podpísanom zozname nie je žiadne relé, ktoré smie uzol použiť. "
                             "Zostane len spojenie s centrálou.")
        self.semienko, self.rele, self.priame = semienko, list(rele), priame is True
        self.kniznica = kniznica or KniznicaIroh()
        self._bezia, self._od_uzla = set(), {}

    async def spusti(self, oznacenia):
        await self.kniznica.spusti(self.semienko, self.rele, oznacenia, self.priame)

    def moznosti(self, kto, oznacenie):
        async def otvor(rele):
            return Kanal(await self.kniznica.spoj(zapis.z_b64url(kto), rele, oznacenie), rele)
        return [(r, lambda r=r: otvor(r)) for r in self.rele]

    async def prijimaj(self, obsluhy: dict):
        """`obsluhy` sú {označenie: funkcia(kto, bajty) -> bajty alebo None}. Chyba ani mlčanie jedného spojenia
        nezastaví ďalšie."""
        while True:
            try:
                prislo = await self.kniznica.prijmi()
            except Exception:
                await asyncio.sleep(1)
                continue
            if prislo is None:
                return
            uloha = asyncio.create_task(self._obsluz(obsluhy, prislo, len(self._bezia) < MAX_SPOJENI))
            self._bezia.add(uloha)
            uloha.add_done_callback(self._bezia.discard)

    async def _obsluz(self, obsluhy, prislo, je_miesto):
        kto = prud = None
        try:
            if not je_miesto:
                return await asyncio.wait_for(self.kniznica.odmietni(prislo), CAS_PRVEJ)
            meno, oznacenie, prud = await asyncio.wait_for(self.kniznica.otvor(prislo), CAS_PRVEJ)
            if oznacenie not in obsluhy or self._od_uzla.get(meno, 0) >= MAX_OD_UZLA:
                return
            kto, cakaj = meno, CAS_PRVEJ
            self._od_uzla[kto] = self._od_uzla.get(kto, 0) + 1
            while True:
                odpoved = obsluhy[oznacenie](kto, await asyncio.wait_for(citaj_ramec(prud), cakaj))
                await asyncio.wait_for(posli_ramec(prud, odpoved or b""), CAS_ODPOVEDE)
                if odpoved is None:
                    return
                cakaj = CAS_ODPOVEDE * 2
        except Exception:
            pass        # spojenie skončilo; čo prišlo celé, je uložené
        finally:
            if kto:
                self._od_uzla[kto] -= 1
                if not self._od_uzla[kto]:
                    del self._od_uzla[kto]
            if prud:
                await _zavri(prud)

    async def zavri(self):
        for u in list(self._bezia):
            u.cancel()
        await self.kniznica.zavri()


class CestaHttps(Cesta):
    """Centrála. Žiadosť podpisuje sieťový kľúč uzla, centrálu overí jej certifikát. Bez presmerovania a proxy."""

    def __init__(self, adresa: str, par, kluc_centraly: str, *, teraz, posli=None):
        self.adresa, self.par, self.kluc_centraly, self.teraz = adresa, par, kluc_centraly, teraz
        self.posli = posli or _https_posli

    def moznosti(self, kto, oznacenie):
        if kto != self.kluc_centraly or oznacenie != OZNACENIE_SIETE:
            return []

        async def otvor():
            return self
        return [("centrála", otvor)]

    cez = "centrála"

    async def spytaj(self, bajty: bytes) -> bytes:
        hlavicky = https_hlavicky(self.par, self.kluc_centraly, bajty, self.teraz())
        odpoved = await asyncio.to_thread(self.posli, self.adresa, hlavicky, bajty)
        if not odpoved:
            raise ChybaSpojenia("centrála neodpovedá")
        return odpoved


def _https_podpis(kluc, pre, cas, bajty) -> bytes:
    return zapis.vstup("https", {"v": 1, "kluc": kluc, "pre": pre, "cas": cas,
                                 "sha256": hashlib.sha256(bajty).hexdigest()})


def https_hlavicky(par, pre: str, bajty: bytes, teraz: datetime) -> dict:
    kluc, cas = par.jwk["x"], teraz.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"Content-Type": "application/json", "Redimo-Kluc": kluc, "Redimo-Cas": cas,
            "Redimo-Podpis": zapis.podpis(par, _https_podpis(kluc, pre, cas, bajty))}


def https_over(hlavicky, bajty: bytes, moj_kluc: str, teraz: datetime):
    """Strana centrály: sieťový kľúč toho, kto sa pýta, alebo None. Podpis platí len pre túto centrálu a chvíľu."""
    kluc, cas, sig = (hlavicky.get(f"Redimo-{x}") for x in ("Kluc", "Cas", "Podpis"))
    if not zapis.KLUC(kluc) or not proto._cas(cas) or len(bajty) > MAX_SPRAVA:
        return None
    if abs(datetime.fromisoformat(cas[:-1] + "+00:00") - teraz) > HTTPS_ODCHYLKA:
        return None
    return kluc if zapis.podpis_sedi(kluc, sig, _https_podpis(kluc, moj_kluc, cas, bajty)) else None


def _https_posli(adresa: str, hlavicky: dict, bajty: bytes) -> bytes:
    """http.client nepozná proxy z prostredia ani presmerovanie, spojí sa len s adresou zo zoznamu."""
    import http.client
    c = http.client.HTTPSConnection(re.sub("^https://", "", adresa), timeout=CAS_ODPOVEDE,
                                    context=ssl.create_default_context())
    try:
        c.request("POST", HTTPS_CESTA, body=bajty, headers=hlavicky)
        o = c.getresponse()
        telo = o.read(MAX_SPRAVA + 1)
        return telo if o.status == 200 and len(telo) <= MAX_SPRAVA else b""
    except (OSError, http.client.HTTPException) as e:
        raise ChybaSpojenia(f"centrála sa nedá zastihnúť ({type(e).__name__})") from None
    finally:
        c.close()


async def _zavri(kanal):
    try:
        await kanal.zavri()
    except Exception:
        pass            # zatvorené už bolo


# --- výber cesty a rozhovor ---------------------------------------------------------------------------------------------------


class Spojenia:
    def __init__(self, cesty, *, teraz, cas_spojenia=CAS_SPOJENIA, cas_odpovede=CAS_ODPOVEDE):
        self.cesty, self.teraz = list(cesty), teraz
        self.cas_spojenia, self.cas_odpovede = cas_spojenia, cas_odpovede
        self._zle = OrderedDict()

    def _moznosti(self, kto, oznacenie) -> list:
        """Všetky cesty okrem tých, na ktorých sa rozhovor nedávno pretrhol. Keď iná nie je, skúsia sa aj tie."""
        vsetky = [m for c in self.cesty for m in c.moznosti(kto, oznacenie)]
        dobre = [m for m in vsetky if self._zle.get((kto, m[0]), self.teraz()) <= self.teraz()]
        return dobre or vsetky

    def pretrhla_sa(self, kto, meno):
        self._zle[kto, meno] = self.teraz() + ZLA_CESTA
        while len(self._zle) > 1000:
            self._zle.popitem(last=False)

    async def otvor(self, kto: str, oznacenie: str) -> Kanal:
        """Všetky možnosti naraz, prvá úspešná platí a ostatné sa zrušia."""
        bezia = {asyncio.create_task(otvor()) for _, otvor in self._moznosti(kto, oznacenie)}
        koniec = asyncio.get_running_loop().time() + self.cas_spojenia
        kanal = None
        try:
            while bezia and kanal is None:
                zostava = koniec - asyncio.get_running_loop().time()
                hotove, bezia = await asyncio.wait(bezia, timeout=max(0, zostava), return_when=asyncio.FIRST_COMPLETED)
                if not hotove:
                    break
                for u in hotove:
                    if u.exception() is None:
                        if kanal is None:
                            kanal = u.result()
                        else:
                            await _zavri(u.result())
        finally:
            for u in bezia:
                u.cancel()
            for v in await asyncio.gather(*bezia, return_exceptions=True):
                if not isinstance(v, BaseException):        # stihlo sa otvoriť tesne pred zrušením
                    await _zavri(v)
        if kanal is None:
            raise ChybaSpojenia("druhý uzol sa nedá zastihnúť žiadnou cestou")
        return kanal

    async def rozhovor(self, kto: str, oznacenie: str, zacni, pokusov: int = 2) -> Priebeh:
        """`zacni()` dá generátor rozhovoru (Vymena.rozhovor, Skupina.rozhovor). Po pretrhnutí sa skúsi iná cesta,
        výmena pokračuje tam, kde sa skončila."""
        for _ in range(pokusov):
            try:
                kanal = await self.otvor(kto, oznacenie)
            except ChybaSpojenia:
                return Priebeh(dovod="nedostupny")
            try:
                return await self._ved(kanal, zacni())
            except ChybaSpojenia:
                self.pretrhla_sa(kto, kanal.cez)
            finally:
                await _zavri(kanal)
        return Priebeh(dovod="prerusene")

    async def _ved(self, kanal, kroky):
        try:
            von = next(kroky)
            while True:
                try:
                    dnu = await asyncio.wait_for(kanal.spytaj(von), self.cas_odpovede)
                except Exception as e:      # knižnica má vlastné chyby; chyba skladu nižšie sa neskryje
                    raise ChybaSpojenia(type(e).__name__) from None
                von = kroky.send(dnu)
        except StopIteration as e:
            return e.value
        finally:
            kroky.close()

    async def zavri(self):
        for c in self.cesty:
            await c.zavri()


# --- domáca skupina ----------------------------------------------------------------------------------------------------------------


_TVAR_SKUPINY = {
    "v": proto._cislo(1, 1), "mam": proto._zoznam(0, 1000, proto._vzor(r"[0-9a-f]{32}")),
    "veci": proto._zoznam(0, 1000, proto._objekt(id=proto._vzor(r"[0-9a-f]{32}"), poplach=proto._logicke,
                                                 obsah=proto._retazec))}
SKUPINA_DAVKA = 128 * 1024
SKUPINA_PRENOS = 500 * 1024 * 1024


class Skupina:
    """Oddelený rozhovor domov jednej skupiny. So sieťou má spoločné len spojenie: vlastné označenie, vlastný kľúč,
    vlastný strop a vlastný front. O skupine sa nedozvie ani sklad siete, ani jej stav.

    `clenovia()` vráti sieťové kľúče domov skupiny, `prijmi(kto, obsah, poplach)` dostane každú správu raz.
    Obsah správ (bajty) určuje skupina, tu sa nečíta. Čo sa nepotvrdilo, pošle sa znova."""

    def __init__(self, kluc: bytes, moj: str, *, clenovia, prijmi, teraz, strop: Strop | None = None):
        from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
        self.sifra, self.moj, self.clenovia, self.prijmi = ChaCha20Poly1305(kluc), moj, clenovia, prijmi
        self.strop = strop or Strop(teraz, na_den=SKUPINA_PRENOS)
        self._fronty, self._mam, self._potvrd = {}, OrderedDict(), {}

    # --- správy ---

    def posli(self, komu: str, obsah: bytes, poplach: bool = False):
        """Poplach ide pred všetkým, čo už čaká, aj keď je bežný prenos vyčerpaný."""
        if len(obsah) > SKUPINA_DAVKA // 2:
            raise ChybaSiete("velkost", "Správa pre skupinu je priveľká. Rozdeľte ju.")
        front = self._fronty.setdefault(komu, (deque(), deque()))
        front[0 if poplach else 1].append({"id": secrets.token_hex(16), "poplach": poplach,
                                           "obsah": base64.b64encode(obsah).decode("ascii")})

    def caka(self, komu: str) -> int:
        return sum(map(len, self._fronty.get(komu, ())))

    def poplach_caka(self) -> list:
        """Domy, ktorým treba zavolať hneď a nečakať na pravidelnú výmenu."""
        return [k for k, (poplachy, _) in self._fronty.items() if poplachy]

    def _davka(self, komu) -> list:
        poplachy, bezne = self._fronty.get(komu, ((), ()))
        davka, spolu = [], 0
        for v in [*poplachy, *(bezne if self.strop.smie_bezne(komu) else ())]:
            spolu += len(v["obsah"]) + 100
            if davka and (spolu > SKUPINA_DAVKA or len(davka) == 1000):
                break
            davka.append(v)
        return davka

    def _potvrdene(self, komu, ids):
        for front in self._fronty.get(komu, ()):
            nechaj = [v for v in front if v["id"] not in ids]
            front.clear()
            front.extend(nechaj)

    # --- šifra: kľúč skupiny, viazaná na označenie, odosielateľa a príjemcu ---

    @staticmethod
    def _vazba(od, komu) -> bytes:
        return proto.canonical([OZNACENIE_SKUPINY, od, komu])

    def _zabal(self, komu, veci) -> bytes:
        jasne = proto.canonical({"v": 1, "mam": self._potvrd.pop(komu, []), "veci": veci})
        nonce = secrets.token_bytes(12)
        von = nonce + self.sifra.encrypt(nonce, jasne, self._vazba(self.moj, komu))
        self.strop.zapocitaj(komu, len(von), bezne=not any(v["poplach"] for v in veci))
        return von

    def _rozbal(self, od, bajty):
        """Uloží a potvrdí nové správy; False, keď to nie je správa tejto skupiny."""
        from cryptography.exceptions import InvalidTag
        try:
            jasne = self.sifra.decrypt(bajty[:12], bajty[12:], self._vazba(od, self.moj))
            m = proto.nacitaj_prisne(jasne.decode("utf-8"))
            proto._skontroluj(_TVAR_SKUPINY, m, "skupina")
            veci = [(v["id"], base64.b64decode(v["obsah"], validate=True), v["poplach"]) for v in m["veci"]]
        except (InvalidTag, ValueError):
            return None
        self.strop.zapocitaj(od, len(bajty), bezne=not any(p for _, _, p in veci))
        self._potvrdene(od, set(m["mam"]))
        for id, obsah, poplach in sorted(veci, key=lambda v: not v[2]):
            if id not in self._mam:
                self.prijmi(od, obsah, poplach)
                self._mam[id] = True
        while len(self._mam) > 20000:
            self._mam.popitem(last=False)
        self._potvrd[od] = [id for id, _, _ in veci]
        return m

    # --- to isté rozhranie ako Vymena ---

    def odpovedz(self, kto: str, bajty: bytes):
        """Cudziemu uzlu sa neodpovedá vôbec, rovnako ako tam, kde žiadna skupina nie je."""
        if kto not in self.clenovia() or not self.strop.smie(kto) or self._rozbal(kto, bajty) is None:
            return None
        return self._zabal(kto, self._davka(kto))

    def rozhovor(self, kto: str):
        """Generátor: odovzdá, čo čaká, a prevezme, čo má druhý dom."""
        p = Priebeh()
        if kto not in self.clenovia():
            p.dovod = "nie je v skupine"
            return p
        while True:
            davka = self._davka(kto)
            m = self._rozbal(kto, (yield self._zabal(kto, davka)))
            if m is None:
                p.dovod = "nezmysel"
                return p
            p.prijate += len(m["veci"])
            if not m["veci"] and not self._davka(kto):
                p.zhoda = True
                return p
