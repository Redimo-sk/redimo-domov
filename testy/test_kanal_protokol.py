"""Testy pre jadro/kardea/bin/kardea_kanal_protokol.py: bez siete, s pevným časom."""

import base64
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

RA = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RA / "jadro" / "kardea" / "bin"))

import kardea_kanal_protokol as proto

TERAZ = datetime(2027, 1, 10, 8, 15, tzinfo=timezone.utc)
DOM = "dom-bkrtzmwqfh"
ID = "11111111-1111-4111-8111-111111111111"
VLAKNO = "22222222-2222-4222-8222-222222222222"
SPOLOCNE = json.loads((RA / "testy" / "data" / "kanal_vzorky.json").read_text(encoding="utf-8"))
VZORKY, OBNOVA = SPOLOCNE["vzorky"], SPOLOCNE["obnova"]
KONTROLA = {"params": proto.skontroluj_params, "result": proto.skontroluj_vysledok}
PAR = proto.novy_par_podpisovy()
KLUCE = {PAR.kid: PAR.jwk}


def b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def ping():
    return {"subject": "Ping", "action": "ping", "params": {}, "needs_approval": False, "text": None}


def odpoved():
    return {"subject": "Podpora", "status": "ok", "text": "Skúste reštart.",
            "result": {"stav": "vyriesene", "navod": None, "verzia": None}}


def polia(**zmeny):
    return {"id": ID, "ts": "2027-01-10T08:15:00+00:00", "from": "redimo-podpora", "agent": None,
            "to": "side:client", "project": DOM, "thread": VLAKNO, "type": "request",
            "priority": "info", "reply_to": None, "seq": 1, "body": ping(), **zmeny}


def over(obalka, **volby):
    v = proto.over(obalka, volby.pop("kluce", KLUCE), TERAZ, DOM, **volby)
    return v.dovod or v.stav


# --- spoločné vzorky ------------------------------------------------------------------


@pytest.mark.parametrize("vzorka", VZORKY, ids=lambda v: f"{v['akcia']}-{v['cast']}")
def test_spolocne_vzorky(vzorka):
    kontrola = KONTROLA[vzorka["cast"]]
    for sada in vzorka["spravne"]:
        kontrola(vzorka["akcia"], sada)
    assert len(vzorka["nespravne"]) >= 3
    for sada in vzorka["nespravne"]:
        with pytest.raises(proto.ChybaPola) as e:
            kontrola(vzorka["akcia"], sada["polia"])
        assert e.value.pole == sada["pole"], sada


def test_vzorky_pokryvaju_vsetky_akcie():
    assert {(v["akcia"], v["cast"]) for v in VZORKY} == (
        {(a, "params") for a in proto.PARAMS} | {(a, "result") for a in proto.VYSLEDKY})


def test_vzorky_maju_kontrolu_bez_kodu():
    assert any(k["kod"] is None for v in VZORKY if v["akcia"] == "stav.technicky"
               for sada in v["spravne"] for k in sada["kontroly"])


def test_chyba_pola_neprezradi_hodnotu_ani_neznamy_nazov():
    zle = {**VZORKY[0]["spravne"][0], "modul": "Tajná Hodnota"}
    with pytest.raises(proto.ChybaPola) as e:
        proto.skontroluj_params("podpora.otazka", zle)
    assert "Tajná" not in str(e.value) and "modul" in str(e.value)
    with pytest.raises(proto.ChybaPola) as e:
        proto.skontroluj_params("ping", {"Tajný názov": 1})
    assert e.value.pole == "neznáme"


@pytest.mark.parametrize("zmena, pole", [
    ({"subject": ""}, "subject"), ({"subject": "x" * 201}, "subject"),
    ({"text": "é" * 16385}, "text"), ({"text": 5}, "text"),
    ({"needs_approval": True}, "needs_approval"), ({"needs_approval": 0}, "needs_approval"),
    ({"action": "ine.cosi"}, "action"), ({"params": []}, "params"), ({"prilohy": []}, "prilohy"),
])
def test_telo_request(zmena, pole):
    proto.skontroluj_telo("request", {**ping(), "text": "é" * 16384, "subject": "x" * 200})
    with pytest.raises(proto.ChybaPola) as e:
        proto.skontroluj_telo("request", {**ping(), **zmena})
    assert e.value.pole == pole


def test_telo_response_a_neznamy_typ():
    proto.skontroluj_telo("response", odpoved())
    pong = {**odpoved(), "result": {"pong": True, "last_seq": 7}}
    proto.skontroluj_telo("response", pong)
    assert [proto.akcia_tela(t) for t in (odpoved(), pong, ping())] == ["podpora.odpoved", "ping", "ping"]
    for typ, telo, pole in (("response", {**odpoved(), "status": "hotovo"}, "status"),
                            ("response", {**odpoved(), "result": {}}, "stav"), ("ine", ping(), "action")):
        with pytest.raises(proto.ChybaPola) as e:
            proto.skontroluj_telo(typ, telo)
        assert e.value.pole == pole


@pytest.mark.parametrize("ts, ok", [
    ("2027-01-10T08:15:00+00:00", True), ("2027-01-10T08:15:00Z", False),
    ("2027-01-10T08:15:00.5+00:00", False), ("2027-01-10 08:15:00+00:00", False),
    ("2027-02-30T08:15:00+00:00", False), ("2027-01-10T09:15:00+01:00", False), (None, False),
])
def test_tvar_ts(ts, ok):
    assert proto.je_ts(ts) is ok


def test_vlakna_podla_tabulky():
    assert proto.vlakno("podpora.otazka", ID) == (f"podpora-{ID}", "Podpora", "incident")
    assert proto.vlakno("vydanie.vysledok", ID) == ("vydania", "Vydania", "discussion")
    assert proto.vlakno("stav.technicky", ID) == ("stav", "Technický stav", "discussion")
    assert proto.vlakno("navrh.novy", ID) == (f"navrh-{ID}", "Návrh", "discussion")
    assert proto.vlakno("poznatok.ponuka", ID) == (f"poznatok-{ID}", "Poznatok", "discussion")
    assert proto.vlakno("balik.ponuka", ID) == (f"balik-{ID}", "Balík", "discussion")
    assert proto.vlakno("ping", ID)[0] == "stav"


# --- JSON, kľúče a prihlásenie -----------------------------------------------------------


def test_canonical_a_prisny_json():
    assert proto.canonical({"b": 1, "a": "č", "z": [True, None]}) == '{"a":"č","b":1,"z":[true,null]}'.encode()
    assert proto.nacitaj_prisne('{"a": 9007199254740991, "b": -1}') == {"a": 2**53 - 1, "b": -1}


@pytest.mark.parametrize("text", [
    '{"x": 1.5}', '{"x": NaN}', '{"x": Infinity}', '{"x": -0}', '{"x": 9007199254740992}',
    pytest.param('{"x": ' + "9" * 5000 + "}", id="dlhe_cislo"), '{"x": "\\ud800"}', '{"\\ud800": 1}', '{"a": 1, "a": 1}', "nie",
    pytest.param("[" * 200000, id="hlboke_vnorenie"),
])
def test_prisny_json_odmietne(text):
    with pytest.raises(proto.ChybaProtokolu):
        proto.nacitaj_prisne(text)


def test_kid_rfc7638():
    x = proto.b64url(bytes(range(32)))
    assert proto.kid({"kty": "OKP", "crv": "Ed25519", "x": x, "use": "sig"}) == \
        "P7IdLIpiTZiFaIoOSqbX3JrSyps3hvZ4Y2SieP96XIY"
    ec = {"kty": "EC", "crv": "P-256", "x": proto.b64url(b"1" * 32), "y": proto.b64url(b"2" * 32)}
    assert proto.kid(ec) == "xFiYCzW_XUzUT7vbmHJy3v6THRKg-TO6zij2e8rkdo0"
    with pytest.raises(proto.ChybaProtokolu):
        proto.kid({"kty": "RSA", "n": "x", "e": "AQAB"})


def test_tvrdenie_jwt_es256():
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

    par = proto.novy_par_prihlasovaci()
    hlavicka, telo, podpis = proto.tvrdenie(DOM, par, TERAZ).split(".")
    assert json.loads(b64d(hlavicka)) == {"alg": "ES256", "typ": "JWT", "kid": par.kid}
    polia_jwt = json.loads(b64d(telo))
    assert len(polia_jwt.pop("jti")) == 32
    iat = int(TERAZ.timestamp())
    assert polia_jwt == {"iss": DOM, "sub": DOM, "aud": proto.AUD_PRIHLASENIA, "iat": iat, "exp": iat + 60}
    p = b64d(podpis)
    assert len(p) == 64
    par.privatny.public_key().verify(
        encode_dss_signature(int.from_bytes(p[:32], "big"), int.from_bytes(p[32:], "big")),
        f"{hlavicka}.{telo}".encode(), ec.ECDSA(hashes.SHA256()))


# --- obálka ------------------------------------------------------------------------------


def test_zabal_da_presne_polia_a_standardne_base64():
    o = proto.zabal(polia(), PAR)
    assert set(o) == proto.POLIA_OBALKY and o["v"] == 3 and o["human"] is None and o["kid"] == PAR.kid
    assert len(o["sig"]) == 88 and len(base64.b64decode(o["sig"], validate=True)) == 64
    for zle in ({k: v for k, v in polia().items() if k != "to"}, {**polia(), "navyse": 1}):
        with pytest.raises(proto.ChybaProtokolu):
            proto.zabal(zle, PAR)


def test_over_prijme_pre_stranu_aj_agenta():
    assert over(proto.zabal(polia(), PAR)) == "nova"
    assert over(proto.zabal(polia(to=f"agent:{DOM}-agent"), PAR)) == "nova"
    assert over(proto.zabal(polia(type="response", reply_to=ID, body=odpoved()), PAR)) == "nova"
    assert over(proto.zabal(polia(seq=3), PAR), ocakavane_seq=2) == "medzera"


@pytest.mark.parametrize("zmeny, dovod", [
    ({"ts": "2027-01-10T08:15:00Z"}, "schema"), ({"seq": 0}, "schema"), ({"seq": True}, "schema"),
    ({"id": "nie-uuid"}, "schema"), ({"type": "ine"}, "schema"), ({"thread": None}, "schema"),
    ({"from": "side:redimo"}, "unknown_sender"), ({"project": "dom-xxxxxxxxxx"}, "unknown_recipient"),
    ({"to": "side:redimo"}, "unknown_recipient"), ({"to": "agent:iny-agent"}, "unknown_recipient"),
    ({"ts": "2027-01-10T08:25:01+00:00"}, "too_old"), ({"ts": "2026-12-11T08:14:59+00:00"}, "too_old"),
    ({"body": {**ping(), "params": {"x": 1}}}, "schema"), ({"body": "text"}, "schema"),
    ({"body": {**ping(), "action": "balik.ponuka"}}, "schema"),
    ({"type": "response", "body": odpoved()}, "schema"),  # bez reply_to
])
def test_over_dovody(zmeny, dovod):
    v = proto.over(proto.zabal(polia(**zmeny), PAR), KLUCE, TERAZ, DOM)
    assert (v.stav, v.dovod) == ("odmietnuta", dovod)
    # Číslo spotrebuje len správa, ktorej podpis a poradie sedia, ale telo nie.
    assert v.spotrebuje is (dovod == "schema" and ("body" in zmeny))


def test_domacnost_neposle_svoje_akcie_sebe():
    telo = {"subject": "x", "action": "navrh.novy", "needs_approval": False, "text": None,
            "params": {"nazov": "x", "modul": "hlas", "komu_pomoze": "x"}}
    proto.skontroluj_telo("request", telo)
    assert over(proto.zabal(polia(body=telo), PAR)) == "schema"


def test_over_krajne_casy():
    assert over(proto.zabal(polia(ts="2027-01-10T08:25:00+00:00"), PAR)) == "nova"
    assert over(proto.zabal(polia(ts="2026-12-11T08:15:00+00:00"), PAR)) == "nova"


def test_over_poradie_kontrol():
    """Každý krok pridá skoršiu chybu; vyhrať musí vždy tá skoršia."""
    stara = (TERAZ - timedelta(days=40)).isoformat()
    zle_telo = {**ping(), "params": {"x": 1}}
    videne = {ID: "iny"}.get
    o = proto.zabal(polia(body=zle_telo), PAR)
    assert over(o) == "schema"
    assert over(o, ocakavane_seq=2) == "replay"
    assert over(o, prijate_seq=lambda seq: True) == "replay"
    o = proto.zabal(polia(body=zle_telo, ts=stara), PAR)
    assert over(o, ocakavane_seq=2) == "too_old"
    assert over(o, videne=videne) == "replay"
    zly_podpis = {**o, "sig": base64.b64encode(b"\0" * 64).decode()}
    assert over(zly_podpis, videne=videne) == "signature"
    assert over({**zly_podpis, "body": {}}) == "body_hash"
    assert over({**zly_podpis, "body": {}, "to": "x"}) == "unknown_recipient"
    assert over({**zly_podpis, "to": "x"}, kluce={}) == "unknown_key"
    assert over({**zly_podpis, "from": "x"}, kluce={}) == "unknown_sender"
    assert over({**zly_podpis, "from": "x", "navyse": 1}, kluce={}) == "schema"


def test_over_zname_id():
    o = proto.zabal(polia(), PAR)
    znama = {ID: proto.odtlacok_obsahu(o)}.get
    assert over(o, videne=znama, ocakavane_seq=5) == "zname"
    # Po obnove zo zálohy smie byť iné všetko okrem obsahu, aj čas, ktorý by novej správe nevyhovel.
    iny = proto.novy_par_podpisovy()
    znova = proto.zabal(polia(seq=2, ts="2026-11-01T00:00:00+00:00", thread=ID), iny)
    assert over(znova, videne=znama, ocakavane_seq=5, kluce={**KLUCE, iny.kid: iny.jwk}) == "zname"
    for zmeny in ({"body": {**ping(), "subject": "iný"}}, {"to": f"agent:{DOM}-agent"},
                  {"type": "response", "reply_to": ID}):
        assert over(proto.zabal(polia(**zmeny), PAR), videne=znama, ocakavane_seq=2) == "replay"


@pytest.mark.parametrize("vzorka", OBNOVA["prijem"], ids=lambda v: v["nazov"])
def test_spolocne_vzorky_prijatia_po_obnove(vzorka):
    kluce = {k["kid"]: k for k in OBNOVA["skusobne_kluce"].values()}
    assert all(proto.kid(k) == kid and set(k) == {"kty", "crv", "x", "kid"} for kid, k in kluce.items())
    prijata = OBNOVA["uz_prijata"]
    v = proto.over(
        vzorka["obalka"], kluce, datetime.fromisoformat(OBNOVA["teraz"]), OBNOVA["domacnost"],
        ocakavane_seq=prijata["seq"] + 1, videne={prijata["id"]: proto.odtlacok_obsahu(prijata)}.get,
        zneplatnene={OBNOVA["skusobne_kluce"][k]["kid"] for k in vzorka["zneplatnene"]})
    assert (v.dovod or v.stav) == vzorka["vysledok"]
    assert (v.stav == "nepotvrdena") is (vzorka["potvrdenie"] is None)
    if v.stav == "odmietnuta":
        assert vzorka["potvrdenie"] == {"state": "rejected", "reason_code": v.dovod}


@pytest.mark.parametrize("vzorka", OBNOVA["peers"], ids=lambda v: v["nazov"])
def test_peers_odpovede_portalu(vzorka):
    kluce = {k["kid"]: k for k in OBNOVA["skusobne_kluce"].values()}
    stavy = proto.stavy_klucov(vzorka["odpoved"], kluce)
    assert bool(stavy) is vzorka["citatelna"]
    assert {k for k, zle in stavy.items() if zle} == {
        OBNOVA["skusobne_kluce"][m]["kid"] for m in vzorka["zneplatnene"]}
    assert proto.stavy_klucov(vzorka["odpoved"], {"iny": {}}) == {}  # kľúč mimo vydania sa nepridá


def peers(platne=(), zneplatnene=(), brana="redimo-podpora"):
    return {"peers": [{"gateway": brana, "keys": [{"kid": k, "status": s} for k, s in platne]}],
            "revoked": [{"gateway": brana, "kid": k, "status": s} for k, s in zneplatnene]}


@pytest.mark.parametrize("odpoved, stavy", [
    (peers([("a", "previous"), ("b", "active")]), {"a": False, "b": False}),
    (peers([("b", "active")], [("a", "retired")]), {"a": True, "b": False}),
    (peers([("a", "active")], [("a", "compromised")]), {"a": True}),
    (peers([("a", "active")], [("b", "compromised")], brana="redimo-id"), {}),
    ({"peers": None, "revoked": peers([], [("a", "compromised")])["revoked"]}, {"a": True}),
    ({"peers": peers([("a", "active")])["peers"]}, {}),
    ({"peers": [None, {"gateway": "redimo-podpora", "keys": 5}, *peers([(5, "x"), (["x"], "x")])["peers"]],
      "revoked": [None, 5, {"gateway": "redimo-podpora"}]}, {}),
    ([], {}),
], ids=["plánovaná výmena", "vyradený", "zneplatnenie má prednosť", "iná brána", "bez peers", "bez revoked",
        "pokazené položky", "nie je objekt"])
def test_peers_kluc_len_uberie(odpoved, stavy):
    assert proto.stavy_klucov(odpoved, {"a": {}, "b": {}}) == stavy


def test_last_seq_je_cele_cislo_do_2_na_53():
    for dobre in (0, 2**53 - 1):
        proto.skontroluj_vysledok("ping", {"pong": True, "last_seq": dobre})
    for zle in (-1, 2**53, 1.0, True, None):
        with pytest.raises(proto.ChybaPola):
            proto.skontroluj_vysledok("ping", {"pong": True, "last_seq": zle})


@pytest.mark.parametrize("pole, hodnota", [("seq", 2), ("priority", "ina"), ("agent", "x"), ("thread", ID)])
def test_zmena_podpisaneho_pola(pole, hodnota):
    assert over({**proto.zabal(polia(), PAR), pole: hodnota}) == "signature"


def test_url_base64_podpis_neprejde():
    o = proto.zabal(polia(), PAR)
    assert over({**o, "sig": o["sig"].rstrip("=")}) == "signature"


def test_over_znesie_aj_nezmysel():
    for x in (None, [], "text", {}, {**proto.zabal(polia(), PAR), "seq": 1.0},
              {**proto.zabal(polia(), PAR), "body": {"x": float("nan")}}):
        assert over(x) == "schema"


def test_kod_domacnosti():
    assert proto.DOMACNOST_RE.fullmatch(DOM)
    for zly in ("dom-abcdfghjkl", "dom-bkrtzmwqf", "dom-bkrtzmwqfhh", "dom-ykrtzmwqfh", "DOM-bkrtzmwqfh"):
        assert not proto.DOMACNOST_RE.fullmatch(zly)


# --- GET /me: odpovede zo skutočného kódu portálu (24. 12. 2026) ---

ME = json.loads((RA / "testy" / "data" / "me_priklady.json").read_text(encoding="utf-8"))["odpovede"]
DOVODY_ME = {
    "aktívny súhlas, kanál zapnutý": "suhlas_podpory",
    "aktívny súhlas domácnosti, súhlas pre podporu pozastavený": "suhlas_podpory",
    "aktívny súhlas, kanál vypnutý": "kanal_vypnuty",
    "súhlas domácnosti pozastavený": "suhlas_pozastaveny",
    "súhlas domácnosti odvolaný alebo nenavrhnutý": "suhlas_chyba",
    "súhlas čaká na potvrdenie": "suhlas_caka",
}


def test_me_skutocne_odpovede_maju_spravny_dovod():
    dostane = {v["nazov"]: proto.dovod_z_me(v["odpoved"], v["odpoved"]["gateway"], True) for v in ME if v["http"] == 200}
    assert dostane == DOVODY_ME
    chyby = {v["odpoved"]["error"] for v in ME if v["http"] == 403}
    assert chyby == {"channel_paused", "role_forbidden", "gateway_inactive"}
