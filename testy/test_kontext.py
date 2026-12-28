"""Testy pre rd/kontext.py: predvolené nastavenie, zostavy, chyby a pripojené stroje."""
import json
from pathlib import Path

import pytest

from rd import kontext as KC
from rd.kroky import Kontext
from rd.stroj import Kontajner, Stroj, Vystup


class FalosnyHostitel(Stroj):
    """Lokálny stroj s falošným /proc/meminfo a odpoveďami qm guest cmd."""

    def __init__(self, meminfo_kb=64_000_000, siet_json="[]", stav="status: running\n"):
        self.meno = "hostitel"
        self.meminfo_kb = meminfo_kb
        self.siet_json = siet_json
        self.stav = stav
        self.volania = []

    def spusti(self, prikaz, *, vstup=None, cas=120, over=True, cita=False):
        self.volania.append(list(prikaz))
        if prikaz[:2] == ["qm", "status"]:
            return Vystup(0, self.stav, "")
        if prikaz[:4] == ["qm", "guest", "cmd", "101"] and prikaz[4] == "network-get-interfaces":
            return Vystup(0, self.siet_json, "")
        return Vystup(0, "", "")

    def citaj(self, cesta):
        self.volania.append(["citaj", cesta])
        if cesta == "/proc/meminfo":
            return f"MemTotal:       {self.meminfo_kb} kB\n".encode()
        raise OSError(cesta)

    def zapis(self, cesta, obsah, *, prava=0o644, vlastnik="root:root"):
        self.volania.append(["zapis", cesta])


@pytest.fixture
def hostitel(monkeypatch):
    def vytvor(meminfo_kb=64_000_000, **kwargs):
        f = FalosnyHostitel(meminfo_kb=meminfo_kb, **kwargs)
        monkeypatch.setattr(KC, "Lokalny", lambda *a, **kw: f)
        return f
    return vytvor


def napis_json(cesta, data):
    cesta.write_text(json.dumps(data), encoding="utf-8")
    return str(cesta)


# --- predvolené nastavenie a zostava ----------------------------------------

def test_prevolene_nastavenie_pod_30_gb_je_najmensia(hostitel, tmp_path):
    hostitel(meminfo_kb=16_000_000)
    k = KC.nacitaj(str(tmp_path / "chyba.json"), str(tmp_path / "chyba2.json"))
    assert isinstance(k, Kontext)
    assert k.nastavenie["zostava"] == "najmensia"
    assert k.nastavenie["ulozisko"] is None
    assert k.nastavenie["most"] == "vmbr0"
    assert k.nastavenie["siet"] == {"rezim": "dhcp"}
    assert k.nastavenie["stroje"]["ha"] == {"pamat": 4096, "jadra": 2, "disk": 32}
    assert k.nastavenie["stroje"]["mozog"] == {"pamat": 5120, "jadra": 4, "disk": 40}
    assert k.nastavenie["stroje"]["agenti"] == {"pamat": 4096, "jadra": 4, "disk": 40}
    assert k.stroje["hostitel"] is not None
    assert k.stroje["ha"] is None and k.stroje["mozog"] is None and k.stroje["agenti"] is None


def test_auto_nad_30_gb_je_odporucana(hostitel, tmp_path):
    hostitel(meminfo_kb=64_000_000)
    k = KC.nacitaj(str(tmp_path / "a.json"), str(tmp_path / "b.json"))
    assert k.nastavenie["zostava"] == "odporucana"
    assert k.nastavenie["stroje"]["ha"] == {"pamat": 6144, "jadra": 4, "disk": 64}
    assert k.nastavenie["stroje"]["mozog"]["disk"] == 100
    assert k.nastavenie["stroje"]["agenti"]["pamat"] == 8192


def test_explicitna_zostava_a_zmeny_strojov(hostitel, tmp_path):
    hostitel()
    cesta = napis_json(tmp_path / "instalacia.json", {
        "zostava": "najmensia",
        "ulozisko": "data",
        "most": "vmbr1",
        "siet": {"rezim": "pevna", "brana": "192.0.2.1", "dns": "192.0.2.1",
                 "maska": "24",
                 "adresy": {"ha": "192.0.2.10", "mozog": "192.0.2.20", "agenti": "192.0.2.30"}},
        "stroje": {"ha": {"disk": 100}, "agenti": {"pamat": 2048, "jadra": 2, "disk": 20}},
    })
    k = KC.nacitaj(cesta, str(tmp_path / "stroje.json"))
    assert k.nastavenie["zostava"] == "najmensia"
    assert k.nastavenie["ulozisko"] == "data"
    assert k.nastavenie["most"] == "vmbr1"
    assert k.nastavenie["siet"]["rezim"] == "pevna"
    assert k.nastavenie["siet"]["maska"] == 24
    assert k.nastavenie["siet"]["adresy"]["mozog"] == "192.0.2.20"
    assert k.nastavenie["stroje"]["ha"] == {"pamat": 4096, "jadra": 2, "disk": 100}
    assert k.nastavenie["stroje"]["mozog"] == {"pamat": 5120, "jadra": 4, "disk": 40}
    assert k.nastavenie["stroje"]["agenti"] == {"pamat": 2048, "jadra": 2, "disk": 20}


# --- chyby nastavenia --------------------------------------------------------

def test_neznamy_kluc_je_chyba(hostitel, tmp_path):
    hostitel()
    cesta = napis_json(tmp_path / "zle.json", {"tajomstvo": "x"})
    with pytest.raises(KC.ChybaNastavenia) as e:
        KC.nacitaj(cesta, str(tmp_path / "s.json"))
    assert "tajomstvo" in str(e.value)


@pytest.mark.parametrize("nastavenie", [
    {"zostava": "velka"},
    {"ulozisko": 123},
    {"most": ""},
    {"siet": {"rezim": "staticka"}},
    {"siet": "dhcp"},
    {"siet": {"rezim": "pevna", "brana": "192.0.2.1"}},
    {"siet": {"rezim": "pevna", "brana": "192.0.2.1", "dns": "192.0.2.1", "maska": "40",
             "adresy": {"ha": "192.0.2.10", "mozog": "192.0.2.20", "agenti": "192.0.2.30"}}},
    {"siet": {"rezim": "pevna", "brana": "192.0.2.1", "dns": "192.0.2.1", "maska": 24,
             "adresy": {"ha": "192.0.2.10"}}},
    {"stroje": {"ha": {"pamat": -5}}},
    {"stroje": {"ha": {"pamat": "vela"}}},
    {"stroje": {"iny": {}}},
    {"stroje": {"ha": {"rychlost": 1}}},
    {"zalohy": "disk"},
    {"zalohy": {}},
    {"zalohy": {"ulozisko": "--storage"}},
    {"zalohy": {"ulozisko": "a", "kam": "b"}},
    {"zalohy": {"ulozisko": "a", "cas": "24:00"}},
    {"zalohy": {"ulozisko": "a", "cas": 330}},
    {"zalohy": {"ulozisko": "a", "drz": {"rocne": 1}}},
    {"zalohy": {"ulozisko": "a", "drz": 7}},
    {"zalohy": {"ulozisko": "a", "drz": {"denne": 0}}},
    {"zalohy": {"ulozisko": "a", "drz": {"mesacne": True}}},
    {"zalohy": {"ulozisko": "a", "drz": {"tyzdenne": -1}}},
])
def test_nezmyslne_hodnoty_su_chyba(hostitel, tmp_path, nastavenie):
    hostitel()
    cesta = napis_json(tmp_path / "zle.json", nastavenie)
    with pytest.raises(KC.ChybaNastavenia):
        KC.nacitaj(cesta, str(tmp_path / "s.json"))


def test_zalohy_bez_vyberu_a_s_vyberom(hostitel, tmp_path):
    hostitel()

    def zalohy(data):
        return KC.nacitaj(napis_json(tmp_path / "i.json", data), str(tmp_path / "s.json")).nastavenie["zalohy"]
    assert zalohy({}) is None and zalohy({"zalohy": None}) is None
    assert zalohy({"zalohy": {"ulozisko": "usb-disk"}}) == {
        "ulozisko": "usb-disk", "cas": "03:30", "drz": {"denne": 7, "tyzdenne": 4, "mesacne": 3}}
    assert zalohy({"zalohy": {"ulozisko": "nas", "cas": "23:05", "drz": {"denne": 2, "mesacne": 0}}}) == {
        "ulozisko": "nas", "cas": "23:05", "drz": {"denne": 2, "tyzdenne": 4, "mesacne": 0}}


def test_necitatelny_json_je_chyba(hostitel, tmp_path):
    hostitel()
    cesta = tmp_path / "zly.json"
    cesta.write_text("{nie je json", encoding="utf-8")
    with pytest.raises(KC.ChybaNastavenia):
        KC.nacitaj(str(cesta), str(tmp_path / "s.json"))


# --- pripojené stroje zo stroje.json -----------------------------------------

def test_stroje_json_vytvori_stroje(hostitel, tmp_path):
    hostitel()
    cesta = napis_json(tmp_path / "stroje.json", {
        "ha": {"id": 101, "druh": "vm"},
        "mozog": {"id": 102, "druh": "ct"},
        "agenti": {"id": 103, "druh": "ct"},
    })
    k = KC.nacitaj(str(tmp_path / "i.json"), cesta)
    assert isinstance(k.stroje["ha"], KC.VirtualnyStroj)
    assert k.stroje["ha"].id == 101
    assert isinstance(k.stroje["mozog"], Kontajner)
    assert k.stroje["mozog"].id == 102
    assert isinstance(k.stroje["agenti"], Kontajner)
    assert k.nastavenie["stroje"]["ha"]["id"] == 101
    assert k.nastavenie["stroje"]["ha"]["druh"] == "vm"


def test_stroje_json_zly_druh_je_chyba(hostitel, tmp_path):
    hostitel()
    cesta = napis_json(tmp_path / "stroje.json", {"ha": {"id": 101, "druh": "ct"}})
    with pytest.raises(KC.ChybaNastavenia):
        KC.nacitaj(str(tmp_path / "i.json"), cesta)


def test_stroje_json_zle_id_je_chyba(hostitel, tmp_path):
    hostitel()
    cesta = napis_json(tmp_path / "stroje.json", {"mozog": {"id": "abc", "druh": "ct"}})
    with pytest.raises(KC.ChybaNastavenia):
        KC.nacitaj(str(tmp_path / "i.json"), cesta)


# --- VirtualnyStroj ----------------------------------------------------------

SIET_JSON = json.dumps([{
    "name": "lo",
    "ip-addresses": [{"ip-address": "127.0.0.1", "ip-address-type": "ipv4", "prefix": 8}],
}, {
    "name": "eth0",
    "ip-addresses": [
        {"ip-address": "172.30" ".0.5", "ip-address-type": "ipv4", "prefix": 16},
        {"ip-address": "172.17" ".0.1", "ip-address-type": "ipv4", "prefix": 16},
        {"ip-address": "2001:db8::1", "ip-address-type": "ipv6", "prefix": 64},
        {"ip-address": "192.0.2.10", "ip-address-type": "ipv4", "prefix": 24},
    ],
}])


def test_rozbor_adresy_siete_vynecha_slucku_a_interné(hostitel):
    assert KC.rozbor_adresy_siete(SIET_JSON) == "192.0.2.10"
    assert KC.rozbor_adresy_siete("nie je json") is None
    assert KC.rozbor_adresy_siete("[]") is None
    assert KC.rozbor_adresy_siete(json.dumps(
        [{"ip-addresses": [{"ip-address": "127.0.0.1", "ip-address-type": "ipv4"}]}])) is None


def test_virtualny_stroj_adresa_a_bezi(hostitel):
    f = hostitel(siet_json=SIET_JSON, stav="status: running\n")
    vm = KC.VirtualnyStroj(f, 101)
    assert vm.adresa() == "192.0.2.10"
    assert vm.bezi() is True
    f.stav = "status: stopped\n"
    assert vm.bezi() is False


def test_rozbor_stav_qm():
    assert KC.rozbor_stav_qm("status: running\n") is True
    assert KC.rozbor_stav_qm("status: stopped\n") is False
    assert KC.rozbor_stav_qm("") is False


# --- zostavy, ktoré dostane správca nového uzla ------------------------------------

SERVERY = Path(__file__).resolve().parents[1] / "instalacia" / "servery"


def test_verejne_zostavy_bez_udajov_konkretneho_domu(hostitel, tmp_path):
    stroj = hostitel()
    for meno, stroje in KC.ZOSTAVY.items():
        cesta = SERVERY / f"{meno}.json"
        data = json.loads(cesta.read_text(encoding="utf-8"))
        assert data == {"zostava": meno, "ulozisko": None, "most": "vmbr0", "siet": {"rezim": "dhcp"},
                        "stroje": stroje, "zalohy": None}
        k = KC.nacitaj(str(cesta), str(tmp_path / "bez-strojov.json"))
        assert k.nastavenie == data
        assert all(k.stroje[rola] is None for rola in KC.STROJE)
    assert not stroj.volania


def test_roly_zodpovedaju_strojom_startu_a_jednotkam_vydania(hostitel):
    from rd.kroky import k00_pripravenost as k00, k01_stroje as k01
    stroj = hostitel()
    roly = json.loads((SERVERY / "roly.json").read_text(encoding="utf-8"))
    assert roly["hostitel"]["najmenej"] == k00.MIN_PVE_MAZOR
    assert tuple(roly["stroje"]) == KC.STROJE == k01.PORADIE
    for rola, popis in {"hostitel": roly["hostitel"], **roly["stroje"]}.items():
        jednotky = SERVERY.parent / rola / "systemd"
        assert popis["jednotky"] == sorted(p.name for p in jednotky.glob("*") if p.is_file())
        if rola == "hostitel":
            continue
        assert popis["meno"] == k01.MENA[rola]
        assert popis["druh"] == KC.PRIPUSTNE_DRUHY[rola] == k01.DRUHY[rola]
        vstup = (stroj, 101, popis["meno"], KC.ZOSTAVY["najmensia"][rola], "sklad", "vmbr0")
        if popis["druh"] == "vm":
            k01.KROK._vytvor_vm(*vstup, "obraz")
        else:
            k01.KROK._vytvor_ct(*vstup, {"rezim": "dhcp"}, "sablona", rola)
        prikaz = stroj.volania[-1]
        start = popis["start"]
        assert prikaz[prikaz.index("--onboot") + 1] == str(start["onboot"])
        assert prikaz[prikaz.index("--startup") + 1] == f"order={start['order']},up={start['up']}"
