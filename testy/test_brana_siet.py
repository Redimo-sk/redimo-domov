"""Ochrana portov brány modelov a pamäte; falošný program nft vracia výpis v tvare skutočného `nft -j list table`."""
import copy
import ipaddress
import json
import re
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

KOREN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KOREN / "jadro" / "kardea" / "bin"))
import kardea_brana_siet as b  # noqa: E402

HA = ipaddress.ip_address("192.0.2.10")          # stroj ha zo vzorovej domácnosti
JEDNOTKY = KOREN / "instalacia" / "mozog" / "systemd"


def _podmienka(lavy, pravy):
    return {"match": {"op": "==", "left": lavy, "right": pravy}}


def vypis(text):
    """Zo súboru pravidiel urobí výpis, aký po načítaní vráti jadro."""
    polozky = [{"metainfo": {"version": "1.1.3", "json_schema_version": 1}},
               {"table": {"family": "inet", "name": "redimo_domov", "handle": 1}},
               {"chain": {"family": "inet", "table": "redimo_domov", "name": "vstup", "handle": 1, "type": "filter",
                          "hook": "input", "prio": 0, "policy": "accept"}}]
    for riadok in text.splitlines():
        m = re.fullmatch(r'\s+(?:iifname "(\w+)" |(ip6?) saddr (\S+) )?tcp dport (\d+) (accept|drop)', riadok)
        if m:
            vyraz = [_podmienka({"meta": {"key": "iifname"}}, m[1])] if m[1] else []
            vyraz += [_podmienka({"payload": {"protocol": m[2], "field": "saddr"}}, m[3])] if m[2] else []
            vyraz += [_podmienka({"payload": {"protocol": "tcp", "field": "dport"}}, int(m[4])), {m[5]: None}]
            polozky.append({"rule": {"family": "inet", "table": "redimo_domov", "chain": "vstup", "handle": 9, "expr": vyraz}})
    return {"nftables": polozky}


class Nft:
    def __init__(self):
        self.jadro, self.volania, self.chyba = None, [], ""

    def __call__(self, prikaz, **volby):
        assert prikaz[0] == b.NFT
        self.volania.append(prikaz[1:])
        if prikaz[1] == "-f":
            if self.chyba:
                return SimpleNamespace(returncode=1, stdout="", stderr=self.chyba)
            self.jadro = vypis(Path(prikaz[2]).read_text(encoding="utf-8"))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        assert prikaz[1:] == ["-j", "list", "table", "inet", "redimo_domov"]
        if self.jadro is None:
            return SimpleNamespace(returncode=1, stdout="", stderr="Error: No such file or directory")
        return SimpleNamespace(returncode=0, stdout=json.dumps(self.jadro), stderr="")


@pytest.fixture
def nft(tmp_path, monkeypatch):
    falosny = Nft()
    monkeypatch.setattr(b.subprocess, "run", falosny)
    monkeypatch.setattr(b, "SUBOR", tmp_path / "etc" / "brana.nft")
    falosny.profil = tmp_path / "profil"
    monkeypatch.setenv("KARDEA_DOMACNOST", str(falosny.profil))
    return falosny


def beh(capsys, prikaz):
    kod = b.main([prikaz])
    return kod, json.loads(capsys.readouterr().out)[0]


def test_pravidla_pustia_len_tento_stroj_a_home_assistant():
    riadky = [r.strip() for r in b.text_pravidiel(HA).splitlines()]
    assert riadky[1:3] == ["table inet redimo_domov", "delete table inet redimo_domov"]      # opakované načítanie
    assert [r for r in riadky if "dport" in r] == [r for port in (4000, 4010) for r in (
        f'iifname "lo" tcp dport {port} accept', f"ip saddr 192.0.2.10 tcp dport {port} accept", f"tcp dport {port} drop")]
    assert "policy accept" in b.text_pravidiel(HA) and "flush" not in b.text_pravidiel(HA)
    assert "ip6 saddr 2001:db8::10 tcp dport 4000 accept" in b.text_pravidiel(ipaddress.ip_address("2001:db8::10"))


def test_bez_profilu_len_tento_stroj_a_po_profile_aj_home_assistant(nft, capsys):
    assert beh(capsys, "over")[0] == 1 and not b.SUBOR.exists()
    kod, z = beh(capsys, "nastav")
    assert kod == 0 and z["co"] == "Na bránu modelov a do pamäte domácnosti sa dostane len tento stroj."
    assert "saddr" not in b.SUBOR.read_text(encoding="utf-8") and b.SUBOR.stat().st_mode & 0o777 == 0o644
    shutil.copytree(KOREN / "domacnost-vzor", nft.profil)
    assert beh(capsys, "over")[0] == 0                       # brána je stále chránená
    kod, z = beh(capsys, "nastav")
    assert kod == 0 and "Home Assistant" in z["co"] and "192.0.2.10" in b.SUBOR.read_text(encoding="utf-8")
    nft.volania.clear()
    zapisane = b.SUBOR.stat().st_mtime_ns, b.SUBOR.stat().st_ino
    assert beh(capsys, "nastav")[0] == 0 and beh(capsys, "over")[0] == 0
    assert all(v[0] == "-j" for v in nft.volania) and (b.SUBOR.stat().st_mtime_ns, b.SUBOR.stat().st_ino) == zapisane


def test_zmena_adresy_home_assistanta_zrusi_povodnu_vynimku(nft, capsys):
    shutil.copytree(KOREN / "domacnost-vzor", nft.profil)
    beh(capsys, "nastav")
    stroje = nft.profil / "stroje.json"
    stroje.write_text(stroje.read_text(encoding="utf-8").replace("192.0.2.10", "192.0.2.77"), encoding="utf-8")
    kod, z = beh(capsys, "over")
    assert kod == 1 and "nezodpovedá profilu" in z["co"] and "05-ucty" in z["rada"]
    assert beh(capsys, "nastav")[0] == 0 and b.platne() == b.ocakavane(ipaddress.ip_address("192.0.2.77"))


def _uprav(vypis_jadra, ako):
    v = copy.deepcopy(vypis_jadra)
    pravidla = [p["rule"]["expr"] for p in v["nftables"] if "rule" in p]
    ako(v["nftables"], pravidla)
    return json.dumps(v)


def test_oslabena_ochrana_sa_nepovazuje_za_platnu():
    dobre = vypis(b.text_pravidiel(HA))
    assert b.rozbor(json.dumps(dobre)) == b.ocakavane(HA)
    ipv4 = _podmienka({"meta": {"key": "nfproto"}}, "ipv4")
    for ako in (
        lambda p, r: p.pop(),                                                  # chýba zákaz pamäte
        lambda p, r: p.pop(5),                                                 # chýba zákaz brány modelov
        lambda p, r: r[2].insert(0, ipv4),                                     # zákaz bez IPv6
        lambda p, r: r[1].pop(0),                                              # výnimka pre všetkých
        lambda p, r: r[1][0]["match"].update(op="!="),
        lambda p, r: r[1][0]["match"].update(right={"prefix": {"addr": "192.0.2.0", "len": 24}}),
        lambda p, r: p.insert(3, {"rule": {"expr": [{"accept": None}]}}),
        lambda p, r: p[1]["table"].update(flags=["dormant"]),
        lambda p, r: p[2]["chain"].update(hook="forward"),
    ):
        assert b.rozbor(_uprav(dobre, ako)) != b.ocakavane(HA)
    # Podmienky, ktoré z pravidla aj tak vyplývajú, nevadia.
    navyse = _uprav(dobre, lambda p, r: (r[1].insert(0, ipv4), r[2].insert(0, _podmienka({"meta": {"key": "l4proto"}}, "tcp"))))
    assert b.rozbor(navyse) == b.ocakavane(HA)
    for text in ("", "[]", '{"nftables": [{"rule": {}}]}'):
        assert b.rozbor(text) is None


def test_zmazana_tabulka_alebo_subor_je_chyba_a_nastav_ich_vrati(nft, capsys):
    beh(capsys, "nastav")
    nft.jadro = None
    kod, z = beh(capsys, "over")
    assert kod == 1 and "nie je zapnutá" in z["co"]
    assert beh(capsys, "nastav")[0] == 0
    b.SUBOR.unlink()                                          # po reštarte by brána nenabehla
    assert beh(capsys, "over")[0] == 1 and beh(capsys, "nastav")[0] == 0


def test_chyby_maju_radu_a_nic_nezmenia(nft, capsys, monkeypatch):
    nft.chyba = "Error: Could not process rule: Operation not permitted"
    kod, z = beh(capsys, "nastav")
    assert kod == 3 and "Operation not permitted" in z["co"] and z["rada"]
    b.SUBOR.unlink()
    shutil.copytree(KOREN / "domacnost-vzor", nft.profil)
    stroje = nft.profil / "stroje.json"
    povodne = stroje.read_text(encoding="utf-8")
    stroje.write_text(povodne.replace("192.0.2.10", "ha.example.com"), encoding="utf-8")
    kod, z = beh(capsys, "nastav")
    assert kod == 3 and "IP adresu" in z["co"] and not b.SUBOR.exists()
    stroje.write_text("{", encoding="utf-8")
    kod, z = beh(capsys, "nastav")
    assert kod == 3 and "nie je platný" in z["co"] and not b.SUBOR.exists()
    stroje.write_text(povodne, encoding="utf-8")

    def chyba_program(*a, **k):
        raise FileNotFoundError
    monkeypatch.setattr(b.subprocess, "run", chyba_program)
    kod, z = beh(capsys, "over")
    assert kod == 3 and "02-mozog" in z["rada"]
    monkeypatch.setattr(b, "zapis", lambda text: (_ for _ in ()).throw(PermissionError(13, "Permission denied")))
    kod, z = beh(capsys, "nastav")
    assert kod == 3 and "nedá zapísať" in z["co"]
    assert b.main([]) == 2 and b.main(["zmaz"]) == 2


def test_bez_ochrany_brana_nenabehne():
    brana = (JEDNOTKY / "kardea-litellm.service").read_text(encoding="utf-8")
    ochrana = (JEDNOTKY / "redimo-domov-brana.service").read_text(encoding="utf-8")
    assert "Requires=redimo-domov-brana.service" in brana and "--host 0.0.0.0 --port 4000" in brana
    assert "redimo-domov-brana.service" in re.search(r"^After=(.*)$", brana, re.M)[1].split()
    assert f"ExecStart={b.NFT} -f /etc/redimo-domov/brana.nft" in ochrana
    assert "Type=oneshot" in ochrana and "RemainAfterExit=yes" in ochrana
    pamat = (JEDNOTKY / "kardea-pamat.service").read_text(encoding="utf-8")
    assert "Requires=redimo-domov-brana.service" in pamat
    assert "redimo-domov-brana.service" in re.search(r"^After=(.*)$", pamat, re.M)[1].split()
    assert "Before=kardea-litellm.service kardea-pamat.service" in ochrana
