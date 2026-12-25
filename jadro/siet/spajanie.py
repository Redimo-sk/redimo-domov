"""Spojenie vybraných ponúk do jednej verzie oblasti a verzií oblastí do hlavnej (docs/SIET.md, Od vetiev k verzii).

Rovnaké vstupy dajú každému presne ten istý zápis Gitu. Preto ho správcovia môžu podpísať nezávisle od seba a kto im neverí,
spojí si to doma a porovná. Program nič nespúšťa ani nevyberá, poradie určí `lievik.rebricek`.

  spoj(…)      ponuky nad posledný stav; čo sa bije, vynechá a povie prečo
  over(…)      či podpísaný zápis naozaj vznikol z uvedených ponúk
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

from .ponuka import ZAPIS, git, mail, over_zmeny, riadok
from .zapis import ChybaSiete

NAJVIAC = 200                   # ponúk v jednej verzii oblasti, aby sa dala posúdiť
_STALE = ("merge.renames=false", "merge.conflictStyle=merge", "diff.algorithm=histogram")       # rovnaký výsledok všade


@dataclass(frozen=True)
class Spojene:
    zapis: str                  # keď sa nič nepridalo, je to `zaklad`
    pridane: tuple
    vynechane: tuple            # ((ponuka, súbory, ktoré sa bijú), …); agent správcu ju upraví a ponúkne znova


def _over_ponuku(sklad, zapis: str) -> None:
    if not ZAPIS.fullmatch(zapis) or len(riadok(sklad, "rev-list", "--parents", "-n", "1", zapis).split()) != 2:
        raise ChybaSiete("ponuka", "Spojiť sa dá len čistá ponuka, jediný zápis nad hlavnou verziou.")


def spoj(sklad, zaklad: str, ponuky: list, oblast: str, cas: datetime) -> Spojene:
    """`ponuky` sú zápisy v poradí od najlepšej: keď sa dve bijú, ostane tá vyššie. Vychádzať smú aj zo staršej verzie."""
    if len(ponuky) != len(set(ponuky)) or len(ponuky) > NAJVIAC:
        raise ChybaSiete("ponuky", f"Naraz sa spojí najviac {NAJVIAC} rôznych ponúk.")
    strom, pridane, vynechane = riadok(sklad, "rev-parse", f"{zaklad}^{{tree}}"), [], []
    for p in ponuky:
        _over_ponuku(sklad, p)
        r = git(sklad, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", f"--merge-base={p}^", strom, p,
                over=False, nastavenie=_STALE)
        casti = r.stdout.decode("utf-8", "replace").split("\0")
        # Pri zhode aj pri spore vypíše Git výsledný strom. Bez neho nejde o spor, ale o chybu, a tá sa nesmie tváriť ako vynechaná ponuka.
        if r.returncode not in (0, 1) or not ZAPIS.fullmatch(casti[0]):
            raise ChybaSiete("spojenie", "Ponuku sa nepodarilo spojiť. Balík je neúplný alebo poškodený, prípadne je Git starší než 2.45.")
        if r.returncode == 0 and casti[0] != strom:
            strom = casti[0]
            pridane.append(p)
        else:                                                           # nič nové je tiež vynechané, bez bijúcich sa súborov
            vynechane.append((p, tuple(sorted({c for c in casti[1:] if c}))))
    if not pridane:
        return Spojene(zaklad, (), tuple(vynechane))
    kedy = f"{int(cas.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0).timestamp())} +0000"
    kto = {f"GIT_{k}_{x}": h for k in ("AUTHOR", "COMMITTER") for x, h in (("NAME", f"oblast {oblast}"), ("EMAIL", mail("oblast")), ("DATE", kedy))}
    sprava = f"{oblast}: {len(pridane)} spojených ponúk\n\n" + "".join(f"Ponuka: {p}\n" for p in pridane)
    return Spojene(riadok(sklad, "commit-tree", strom, "-p", zaklad, vstup=sprava.encode("utf-8"), prostredie=kto), tuple(pridane), tuple(vynechane))


def over(sklad, zapis: str, zaklad: str, ponuky: list, oblast: str, cas: datetime, kontrola) -> tuple:
    """Zmenené súbory, keď `zapis` vznikol presne zo `zaklad` a `ponuky`. Inak v ňom je niečo, čo nikto neponúkol."""
    s = spoj(sklad, zaklad, ponuky, oblast, cas)
    if s.zapis != zapis or s.zapis == zaklad:
        raise ChybaSiete("ine", "Spojená verzia nezodpovedá uvedeným ponukám. Nepodpisujte ju.")
    return over_zmeny(sklad, zaklad, zapis, kontrola)
