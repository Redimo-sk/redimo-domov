"""Ponuka a kontrola hodnôt spoločná pre server aplikácie a Home Assistant."""
import math
import re
if __package__:
    from .triedenie import _norm
else:
    from triedenie import _norm


# Len známe svetelné efekty. Z názvu neznámeho efektu sa nedá vylúčiť počúvanie.
SCENY = {"rainbow", "duha", "candle", "candlelight", "sviecka", "fire", "fireplace", "ohen", "krb", "aurora",
         "sunrise", "sunset", "ocean", "forest", "twinkle", "sparkle", "pulse", "breathe", "breathing",
         "colorloop", "color loop", "random", "fade", "slow fade", "fast fade", "flash", "solid"}


NEBEZPECNE = re.compile(r"kamer|camera|\bcam\b|heslo|password|token|\bpin\b|alarm|ohrev|heat|brana|gate|unlock|"
                         r"mikrof|microph|\bmic\b|music|hudb|zvuk|sound|rytm|rhythm|audio|nahrav|record|privacy|"
                         r"pritomn|presence|pohyb|motion|tracking|poloha|location|cloud|stream|reset|siren")


def sceny(a):
    ponuka = a.get("effect_list")
    if not isinstance(ponuka, (tuple, list)):
        return []
    return list(dict.fromkeys(x for x in ponuka[:64] if isinstance(x, str) and len(x) <= 64 and _norm(x) in SCENY))


def moznost(eid, nazov, stav, a):
    """Jedna voľba z overeného zariadenia. Službu a jej parametre neurčuje klient."""
    domena = eid.partition(".")[0]
    pole = {"nazov": nazov, "hodnota": stav, "volby": []}
    if domena == "switch" and stav in ("on", "off"):
        return dict(pole, typ="prepinac")
    if domena == "button":
        return dict(pole, typ="tlacidlo", hodnota="")
    if domena == "select":
        volby = a.get("options")
        if (isinstance(volby, (tuple, list)) and 0 < len(volby) <= 64
                and all(isinstance(v, str) and 0 < len(v) <= 80 and not NEBEZPECNE.search(_norm(v)) for v in volby)):
            return dict(pole, typ="vyber" if stav in volby else "tlacidla", volby=[[v, v] for v in volby])
    if domena == "text" and a.get("mode") != "password" and not a.get("pattern"):
        od, do = a.get("min", 0), a.get("max", 255)
        if type(od) is type(do) is int and 0 <= od <= do <= 255 and len(stav) <= do:
            return dict(pole, typ="text", min=od, max=do)
    if domena == "number":
        od, do, krok = a.get("min"), a.get("max"), a.get("step", 1)
        if (all(type(x) in (float, int) and abs(x) <= 1e9 for x in (od, do, krok))
                and od < do and 0 < krok and (do - od) / krok <= 1e7):
            return dict(pole, typ="cislo" if a.get("mode") == "box" else "posuvnik", min=od, max=do, krok=krok,
                        jednotka=str(a.get("unit_of_measurement") or "")[:20])


def sluzba(pole, x):
    if not pole or not isinstance(x, str):
        return None
    typ = pole["typ"]
    if typ == "prepinac" and x in ("on", "off"):
        return "turn_" + x, {}
    if typ == "tlacidlo" and x == "stlac":
        return "press", {}
    if typ in ("vyber", "tlacidla") and any(x == v for v, _ in pole["volby"]):
        return "select_option", {"option": x}
    if typ == "text" and pole["min"] <= len(x) <= pole["max"] and x.isprintable():
        return "set_value", {"value": x}
    if typ in ("cislo", "posuvnik") and re.fullmatch(r"-?\d{1,12}([.,]\d{1,12})?", x):
        n = float(x.replace(",", "."))
        kroky = (n - pole["min"]) / pole["krok"]
        if pole["min"] <= n <= pole["max"] and math.isclose(kroky, round(kroky), rel_tol=0, abs_tol=1e-7):
            return "set_value", {"value": n}
