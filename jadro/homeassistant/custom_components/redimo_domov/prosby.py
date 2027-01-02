"""Súkromný rad prosieb. Účet určuje Home Assistant, nikdy údaje poslané volajúcim."""
import asyncio
import time

DEN = 86400


def pohlad(stav, moje):
    """Interné automatizácie majú moje=None. Člen vidí len svoje oslovenia a svoju rozpracovanú vec."""
    if moje is None:
        return stav
    teraz = stav.get("teraz") or {}
    jeho = teraz.get("kde") in moje
    return {"teraz": teraz if jeho else {}, "caka": bool(teraz),
            "rad": {k: v for k, v in stav["rad"].items() if jeho and k == teraz["vec"]},
            "dnes": {k: v for k, v in stav["dnes"].items() if v.get("kde") in moje},
            "pauza": stav.get("pauza", 0)}


def odpoved(stav, zmena, moje, t):
    """Ani priamym volaním služby sa nedá podstrčiť text, iný adresát či cudzí kľúč."""
    teraz = stav.get("teraz") or {}
    vysledok = zmena.get("vysledok")
    pauza = t + 10800
    if not teraz and vysledok == "pauza" and (moje is None or moje.intersection(stav.get("clenovia", []))):
        return {"pauza": pauza}
    if not teraz or moje is not None and teraz.get("kde") not in moje:
        raise ValueError("Na túto prosbu môže odpovedať iba adresát.")
    vec, kluc = teraz["vec"], teraz["kluc"]
    if vysledok not in ("hotovo", "overene", "neoverene", "neskor", "nejde", "pauza"):
        raise ValueError("Neznáma odpoveď na prosbu.")
    zapis = {"teraz": {}, "dnes": {kluc: dict(stav["dnes"][kluc], vysledok=vysledok)}}
    pol = stav["rad"].get(vec)
    if not pol:
        return zapis
    if vysledok == "pauza":
        zapis.update(pauza=pauza, rad={vec: dict(pol, po=pauza)})
    elif vysledok == "neskor" and pol["neskor"] < 2:
        zapis["rad"] = {vec: dict(pol, po=t + 3600, neskor=pol["neskor"] + 1)}
    elif vysledok == "neoverene":
        zapis["rad"] = {vec: dict(pol, overit=t)}
    elif vysledok == "nejde" and zmena.get("iny") is True:
        zapis["rad"] = {vec: dict(pol, skusene=pol["skusene"] + [teraz["komu"]], po=t)}
    else:
        zapis.update(rad={vec: None}, bolo={vec: t})
        if vysledok == "nejde" and zmena.get("udrzba_ak_nejde") is True:
            zapis["udrzba"] = {vec: {"co": pol["co"], "od": t}}
    return zapis


def uprav(stav, zmena, moje, t):
    """Jedna zmena radu, histórie a rozpracovanej prosby. Starú odpoveď nepriradíme novej prosbe."""
    teraz = stav.get("teraz") or {}
    if "kluc" in zmena and zmena["kluc"] != teraz.get("kluc", ""):
        raise ValueError("Prosba sa medzitým zmenila.")
    novy = dict(stav)
    if moje is not None or "kluc" in zmena:
        if "kluc" not in zmena:
            raise ValueError("Chýba označenie prosby.")
        zmena = odpoved(stav, zmena, moje, t)
    elif "clenovia" in zmena:
        novy["clenovia"] = zmena["clenovia"]
    for pole, limit in (("rad", 20), ("bolo", 512), ("udrzba", 128), ("dnes", 12)):
        obsah = {**stav.get(pole, {}), **zmena.get(pole, {})}
        if pole == "bolo":
            obsah = {k: v for k, v in obsah.items() if v and v > t - 7 * DEN}
        elif pole in ("udrzba", "dnes"):
            cas = "od" if pole == "udrzba" else "kedy"
            obsah = {k: v for k, v in obsah.items() if v and v[cas] > t - 2 * DEN}
        novy[pole] = dict([(k, v) for k, v in obsah.items() if v is not None][-limit:])
    if isinstance(zmena.get("teraz"), dict):
        novy["teraz"] = zmena["teraz"]
    if zmena.get("pauza"):
        novy["pauza"] = zmena["pauza"]
    return novy


async def spusti(hass):
    from homeassistant.core import SupportsResponse
    from homeassistant.helpers.storage import Store

    sklad = Store(hass, 1, "redimo_domov_prosby", private=True)
    zamok = asyncio.Lock()
    stav = None

    async def sluzba(volanie):
        nonlocal stav
        async with zamok:
            if hass.states.get("script.redimo_domov_prosba_odpoved") is None:
                return {}
            if stav is None:
                stav = await sklad.async_load() or {}
            ucet = volanie.context.user_id
            moje = None if ucet is None else {
                e for s in hass.states.async_all("person") if s.attributes.get("user_id") == ucet
                for e in [s.entity_id, *(s.attributes.get("device_trackers") or [])] if e}
            t = int(time.time())
            aktualny = uprav(stav, {}, None, t)
            if volanie.data:
                novy = uprav(aktualny, volanie.data, moje, t)
                await sklad.async_save(novy)
                stav = novy
                return {"ok": True}
            if aktualny != stav:
                await sklad.async_save(aktualny)
                stav = aktualny
            return pohlad(stav, moje)

    hass.services.async_register("redimo_domov", "prosby", sluzba, supports_response=SupportsResponse.ONLY)
