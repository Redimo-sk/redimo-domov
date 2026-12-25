"""Testy pre jadro/siet/spajanie.py so skutočným Gitom."""

import re
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from test_siet_ponuka import git

from siet import spajanie as sp
from siet.zapis import ChybaSiete

CAS = datetime(2027, 3, 1, 14, 37, tzinfo=timezone.utc)
# Spájanie stromov vie Git od 2.45. Stroje domácnosti majú Debian 13 s 2.47, na staršom počítači vývojára sa skúšky vynechajú.
GIT = tuple(map(int, re.findall(r"\d+", subprocess.run(["git", "--version"], capture_output=True, text=True).stdout)[:2]))
stary_git = pytest.mark.skipif(GIT < (2, 45), reason=f"Git {GIT} je starší než 2.45")
A = "".join(f"riadok {i}\n" for i in range(40))


class Sklad:
    def __init__(self, kde):
        self.kde = kde
        git(kde, "init", "-q", "-b", "main")
        self.zaklad = self.zapis({"jadro/a.py": A, "jadro/b.py": "b\n"}, None)

    def zapis(self, subory, rodic, sprava="x"):
        if rodic:
            git(self.kde, "checkout", "-q", "--detach", rodic)
        for cesta, text in subory.items():
            c = self.kde / cesta
            c.parent.mkdir(parents=True, exist_ok=True)
            c.write_bytes(text.encode())
        git(self.kde, "add", "-A")
        git(self.kde, "commit", "-q", "-m", sprava)
        return git(self.kde, "rev-parse", "HEAD")

    def spoj(self, *ponuky, zaklad=None, cas=CAS):
        return sp.spoj(self.kde, zaklad or self.zaklad, list(ponuky), "kurenie", cas)

    def obsah(self, zapis, cesta):
        return git(self.kde, "show", f"{zapis}:{cesta}")


@pytest.fixture
def s(tmp_path):
    return Sklad(tmp_path)


def dovod(f, *a, **kw):
    with pytest.raises(ChybaSiete) as e:
        f(*a, **kw)
    return e.value.dovod


@stary_git
def test_viac_ponuk_je_jeden_zapis_a_kazdemu_vyjde_rovnaky(s):
    zaciatok = s.zapis({"jadro/a.py": A.replace("riadok 0\n", "začiatok\n")}, s.zaklad)
    koniec = s.zapis({"jadro/a.py": A.replace("riadok 39\n", "koniec\n")}, s.zaklad)
    novy = s.zapis({"jadro/c.py": "c\n"}, s.zaklad)
    v = s.spoj(zaciatok, koniec, novy)
    assert v.pridane == (zaciatok, koniec, novy) and v.vynechane == ()
    assert s.obsah(v.zapis, "jadro/a.py").startswith("začiatok") and s.obsah(v.zapis, "jadro/a.py").endswith("koniec")
    assert git(s.kde, "rev-list", "--parents", "-n", "1", v.zapis).split() == [v.zapis, s.zaklad]
    assert s.spoj(zaciatok, koniec, novy, cas=CAS + timedelta(minutes=20)) == v
    assert s.spoj(koniec, zaciatok, novy).zapis != v.zapis                           # poradie je súčasť výsledku
    assert sp.over(s.kde, v.zapis, s.zaklad, [zaciatok, koniec, novy], "kurenie", CAS, lambda c, o: []) == (
        ("M", "jadro/a.py"), ("A", "jadro/c.py"))


@stary_git
def test_pri_konflikte_ostane_lepsia_a_dalsie_pokracuju(s):
    lepsia = s.zapis({"jadro/b.py": "lepšia\n"}, s.zaklad)
    horsia = s.zapis({"jadro/b.py": "horšia\n"}, s.zaklad)
    ina = s.zapis({"jadro/c.py": "c\n"}, s.zaklad)
    v = s.spoj(lepsia, horsia, ina)
    assert v.pridane == (lepsia, ina) and v.vynechane == ((horsia, ("jadro/b.py",)),) and s.obsah(v.zapis, "jadro/b.py") == "lepšia"
    ista = s.zapis({"jadro/b.py": "lepšia\n"}, s.zaklad, "od iného domu")
    assert s.spoj(lepsia, ista).vynechane == ((ista, ()),)                             # to isté druhý raz nič nepridá
    assert s.spoj().zapis == s.zaklad


@stary_git
def test_ponuka_nad_starsou_verziou_nezrusi_novsie_zmeny(s):
    stara = s.zapis({"jadro/a.py": A.replace("riadok 0\n", "začiatok\n")}, s.zaklad)
    nova = s.zapis({"jadro/a.py": A.replace("riadok 39\n", "nový koniec\n")}, s.zaklad)
    v = s.spoj(stara, zaklad=nova)
    text = s.obsah(v.zapis, "jadro/a.py")
    assert text.startswith("začiatok") and text.endswith("nový koniec")


@stary_git
def test_podstrcena_zmena_sa_spozna(s):
    p = s.zapis({"jadro/c.py": "c\n"}, s.zaklad)
    podvrh = s.zapis({"jadro/c.py": "c\n", "rd/zle.py": "x\n"}, s.zaklad)
    assert dovod(sp.over, s.kde, podvrh, s.zaklad, [p], "kurenie", CAS, lambda c, o: []) == "ine"
    assert dovod(sp.over, s.kde, s.zaklad, s.zaklad, [], "kurenie", CAS, lambda c, o: []) == "ine"
    v = s.spoj(p)
    assert dovod(sp.over, s.kde, v.zapis, s.zaklad, [p], "kurenie", CAS, lambda c, o: ["nález"]) == "udaje"
    dvojita = s.zapis({"jadro/d.py": "d\n"}, p)
    assert s.spoj(dvojita).pridane == (dvojita,)                                       # prinesie len svoju vlastnú zmenu
    assert "c.py" not in git(s.kde, "ls-tree", "-r", "--name-only", s.spoj(dvojita).zapis)
    assert dovod(s.spoj, p, p) == "ponuky" and dovod(s.spoj, s.zaklad) == "ponuka" and dovod(s.spoj, "main") == "ponuka"


def test_chyba_gitu_nie_je_vynechana_ponuka(s, monkeypatch):
    """Starší Git skončí kódom 1 ako pri spore, len nič nevypíše. Ponuky by sa inak potichu stratili."""
    p, skutocny = s.zapis({"jadro/e.py": "e\n"}, s.zaklad), sp.git
    monkeypatch.setattr(sp, "git", lambda k, *a, **kw: subprocess.CompletedProcess(a, 1, b"", b"") if a[0] == "merge-tree" else skutocny(k, *a, **kw))
    assert dovod(s.spoj, p) == "spojenie"
