"""Krátka dohoda jednotiek v jednom cykle udalostí. Zvuk sa neukladá."""
import asyncio
from dataclasses import dataclass, field


@dataclass
class Pokus:
    kedy: float
    odtlacok: int
    jednotka: str
    kontext: str | None
    budenie: float | None
    sila: float
    spracovava: asyncio.Task | None = None
    zamok: asyncio.Lock = field(default_factory=asyncio.Lock)
    vybavene: bool = False


class Rozhodca:
    def __init__(self, cas):
        self.cas = cas
        self.pokusy = []
        self.budenia = {}

    def zobudena(self, jednotka, sila):
        self.budenia[jednotka] = self.cas(), sila if isinstance(sila, (int, float)) else 0

    async def odovzdaj(self, jednotka, veta, vykonaj, kontext=None):
        teraz = self.cas()
        odtlacok = hash(veta)
        kontext = getattr(kontext, "id", None)
        budenie, sila = self.budenia.get(jednotka, (None, 0))
        if budenie is not None and teraz - budenie > 30:
            budenie, sila = None, 0
        self.pokusy = [p for p in self.pokusy if teraz - p.kedy <= 2][-63:]
        pokus = next((p for p in reversed(self.pokusy)
                      if (p.odtlacok == odtlacok and (p.jednotka != jednotka or not p.vybavene
                                                      or kontext and kontext == p.kontext))
                      or (p.jednotka != jednotka and budenie is not None and p.budenie is not None
                          and abs(budenie - p.budenie) <= 0.5)), None)
        if pokus is None:
            pokus = Pokus(teraz, odtlacok, jednotka, kontext, budenie, sila)
            self.pokusy.append(pokus)
        if pokus.spracovava is asyncio.current_task():
            # Rozhovor môže volať spúšťače aj sám v rámci toho istého povelu.
            return await vykonaj()
        pokus.sila = max(pokus.sila, sila)
        # Pri súbehu dostane prednosť hlasnejší z hotových prepisov.
        await asyncio.sleep(0)
        if sila < pokus.sila:
            await asyncio.sleep(0)
        async with pokus.zamok:
            if pokus.vybavene:
                return ""
            pokus.spracovava = asyncio.current_task()
            try:
                vysledok = await vykonaj()
            finally:
                pokus.spracovava = None
            # None zo spúšťača znamená, že veta ešte len pôjde do rozhovoru.
            odpoved = getattr(vysledok, "response", vysledok)
            typ = getattr(odpoved, "response_type", None)
            pokus.vybavene = odpoved is not None and getattr(typ, "value", typ) != "error"
            if pokus.vybavene:
                pokus.jednotka, pokus.kontext = jednotka, kontext
            return vysledok
