[# Poschodie, ktoré je v tejto domácnosti izbou, patrí vetám o izbách. #]
[% set ns = namespace(izby=[]) %]
[% for m in profil.miestnosti %]
[% set _ = ns.izby.append(m.kde | slova | lower) %]
[% endfor %]
[% set poschodia = [("na prízemí", "prizemie"), ("dole", "dole"), ("na poschodí", "poschodie"),
                    ("na prvom poschodí", "poschodie"), ("na druhom poschodí", "druhe_poschodie"), ("hore", "hore"),
                    ("v podkroví", "podkrovie"), ("v suteréne", "suteren"), ("v pivnici", "suteren")] %]
[# Čísla sa skladajú tu, aby slovo aj číslica viedli k tej istej hodnote. #]
[% set male = ["", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť", "desať", "jedenásť", "dvanásť",
               "trinásť", "štrnásť", "pätnásť", "šestnásť", "sedemnásť", "osemnásť", "devätnásť"] %]
[% set desiatky = ["", "", "dvadsať", "tridsať", "štyridsať", "päťdesiat", "šesťdesiat", "sedemdesiat", "osemdesiat",
                   "deväťdesiat"] %]
[% set cisla = namespace(jas=[]) %]
[% for n in range(1, 101) %]
[% set slovom = {1: ["jeden", "jedno"], 2: ["dva", "dve"], 100: ["sto"]}.get(n)
                or ([male[n]] if n < 20 else ([desiatky[n // 10]] if n % 10 == 0
                else [desiatky[n // 10] ~ male[n % 10], desiatky[n // 10] ~ " " ~ male[n % 10]])) %]
[% for tvar in slovom + [n ~ ""] %]
[% set _ = cisla.jas.append({"in": tvar, "out": n}) %]
[% endfor %]
[% endfor %]
[# Farba tak, ako sa hovorí: na modrú, na modro, modré svetlo, modrá. #]
[% set farby = [("modr", "modra"), ("červen", "cervena"), ("zelen", "zelena"), ("oranžov", "oranzova"), ("fialov", "fialova"),
                ("ružov", "ruzova"), ("tyrkysov", "tyrkysova")] %]
[# Tvary mena jedného svetla sú v moduly/svetla.json. Dom ich neskloňuje sám. #]
[% set mena = namespace(z=[]) %]
[% for s in profil.udaje("svetla").get("svetla", []) if s is mapping %]
[% for tvar in s.get("tvary", []) if tvar is string and tvar | slova | trim %]
[% set _ = mena.z.append({"in": tvar | slova | lower | trim, "out": s.get("entita", "")}) %]
[% endfor %]
[% endfor %]
language: sk
intents:
[% if pozastavit %]
  RedimoDomovSvetlaPauza:
    data:
[% for dokedy, veta in [("1", "na hodinu"), ("4", "na (štyri|4) hodiny"), ("24", "na (dvadsaťštyri|24) hodín"),
                        ("zajtra", "do zajtra"), ("trvalo", "kým (nezapnem|to nezapnem)")] %]
      - sentences:
          - [[ ("(nesvieť|nerozsvecuj) na pohyb " ~ veta) | y ]]
        slots: {dokedy: [[ dokedy | y ]]}
[% endfor %]
      - sentences:
          - "(obnov rozsvecovanie|zase svieť) na pohyb"
        slots: {dokedy: "obnov"}
[% endif %]
  RedimoDomovSvetlaJas:
    data:
      - sentences:
          - "<redimo_domov_svetla_rozsviet> [<redimo_domov_svetla_ake>] [{redimo_domov_svetla_izba:izba}] <redimo_domov_svetla_na>"
          - "<redimo_domov_svetla_rozsviet> [<redimo_domov_svetla_ake>] <redimo_domov_svetla_na> {redimo_domov_svetla_izba:izba}"
          - "(zapni|zapnite) <redimo_domov_svetla_ake> [{redimo_domov_svetla_izba:izba}] <redimo_domov_svetla_na>"
          - "(zapni|zapnite) <redimo_domov_svetla_ake> <redimo_domov_svetla_na> {redimo_domov_svetla_izba:izba}"
          - "{redimo_domov_svetla_izba:izba} <redimo_domov_svetla_rozsviet> [<redimo_domov_svetla_ake>] <redimo_domov_svetla_na>"
[% if mena.z %]
          - "(<redimo_domov_svetla_rozsviet>|zapni|zapnite) {redimo_domov_svetla_svetlo:svetlo} <redimo_domov_svetla_na>"
[% endif %]
        slots: {povel: jas, rozsviet: ano}
      - sentences:
          - "<redimo_domov_svetla_nastav> [jas] <redimo_domov_svetla_ake> [{redimo_domov_svetla_izba:izba}] <redimo_domov_svetla_na>"
          - "<redimo_domov_svetla_nastav> [jas] <redimo_domov_svetla_ake> <redimo_domov_svetla_na> {redimo_domov_svetla_izba:izba}"
          - "<redimo_domov_svetla_nastav> jas [{redimo_domov_svetla_izba:izba}] <redimo_domov_svetla_na>"
          - "<redimo_domov_svetla_ake> [{redimo_domov_svetla_izba:izba}] <redimo_domov_svetla_na>"
[% if mena.z %]
          - "[<redimo_domov_svetla_nastav>] [jas] {redimo_domov_svetla_svetlo:svetlo} <redimo_domov_svetla_na>"
[% endif %]
        slots: {povel: jas}
      - sentences:
          - "(pridaj|pridajte) [trochu|trošku|ešte] (svetlo|svetlá|svetla) [{redimo_domov_svetla_izba:izba}]"
          - "(pridaj|pridajte|zvýš|zvýšte) [trochu|trošku|ešte] jas [svetla|svetiel] [{redimo_domov_svetla_izba:izba}]"
          - "[daj|dajte|pridaj|pridajte] [trochu|trošku|ešte] viac svetla [{redimo_domov_svetla_izba:izba}]"
[% if mena.z %]
          - "(pridaj|pridajte) [trochu|trošku|ešte] {redimo_domov_svetla_svetlo:svetlo}"
[% endif %]
        slots: {povel: viac}
      - sentences:
          - "(uber|uberte|stlm|stlmte|stíš|stíšte) [trochu|trošku|ešte] (svetlo|svetlá|svetla) [{redimo_domov_svetla_izba:izba}]"
          - "(uber|uberte|zníž|znížte|stlm|stlmte) [trochu|trošku|ešte] jas [svetla|svetiel] [{redimo_domov_svetla_izba:izba}]"
          - "[daj|dajte] [trochu|trošku|ešte] menej svetla [{redimo_domov_svetla_izba:izba}]"
[% if mena.z %]
          - "(uber|uberte|stlm|stlmte) [trochu|trošku|ešte] {redimo_domov_svetla_svetlo:svetlo}"
[% endif %]
        slots: {povel: menej}
  RedimoDomovSvetlaPomaly:
    data:
      - sentences:
          - "pomaly (zhasni|zhasnite) [<redimo_domov_svetla_ake>] [{redimo_domov_svetla_izba:izba}] [za {redimo_domov_svetla_minuty:minuty} (minútu|minúty|minút)]"
          - "(zhasni|zhasnite) <redimo_domov_svetla_ake> [{redimo_domov_svetla_izba:izba}] pomaly [za {redimo_domov_svetla_minuty:minuty} (minútu|minúty|minút)]"
      - sentences:
          - "pomaly (zhasni|zhasnite) [<redimo_domov_svetla_ake>] [{redimo_domov_svetla_izba:izba}] za {redimo_domov_svetla_dlzka:minuty} minút"
          - "(zhasni|zhasnite) <redimo_domov_svetla_ake> [{redimo_domov_svetla_izba:izba}] pomaly za {redimo_domov_svetla_dlzka:minuty} minút"
      - sentences:
          - "(zruš|zrušte) (to|[pomalé] zhasínanie)"
        slots: {zrus: ano}
  RedimoDomovSvetlaFarba:
    data:
      - sentences:
          - "(vráť|vráťte) (to|svetlo|svetlá) [ako to bolo]"
        slots: {povel: spat}
      - sentences:
          - "teplejšie"
        slots: {farba: teplejsie, kratko: ano}
      - sentences:
          - "studenšie"
        slots: {farba: studensie, kratko: ano}
      - sentences:
          - "[daj|dajte] teplejšie svetlo [{redimo_domov_svetla_izba:izba}]"
          - "nie takú studenú [bielu]"
        slots: {farba: teplejsie}
      - sentences:
          - "[daj|dajte] studenšie svetlo [{redimo_domov_svetla_izba:izba}]"
          - "nie takú teplú [bielu]"
        slots: {farba: studensie}
      - sentences:
          - "na {redimo_domov_svetla_farba:farba}"
          - "<redimo_domov_svetla_zmen> <redimo_domov_svetla_ake> [{redimo_domov_svetla_izba:izba}] na {redimo_domov_svetla_farba:farba} [a] <redimo_domov_svetla_na>"
          - "<redimo_domov_svetla_zmen> <redimo_domov_svetla_ake> [{redimo_domov_svetla_izba:izba}] <redimo_domov_svetla_na> [a] na {redimo_domov_svetla_farba:farba}"
      - sentences:
          - "<redimo_domov_svetla_rozsviet> [<redimo_domov_svetla_ake>] [{redimo_domov_svetla_izba:izba}] na {redimo_domov_svetla_farba:farba} [a <redimo_domov_svetla_na>]"
          - "<redimo_domov_svetla_rozsviet> [{redimo_domov_svetla_izba:izba}] {redimo_domov_svetla_farba:farba} <redimo_domov_svetla_ake>"
          - "(<redimo_domov_svetla_rozsviet>|zapni|zapnite) {redimo_domov_svetla_farba:farba} <redimo_domov_svetla_ake> \
             [{redimo_domov_svetla_izba:izba}]"
[% if mena.z %]
          - "(<redimo_domov_svetla_rozsviet>|zapni|zapnite) {redimo_domov_svetla_svetlo:svetlo} na {redimo_domov_svetla_farba:farba}"
[% endif %]
        slots: {rozsviet: ano}
      - sentences:
          - "<redimo_domov_svetla_zmen> farbu [svetla|svetiel|svetlá] [{redimo_domov_svetla_izba:izba}] na {redimo_domov_svetla_farba:farba}"
          - "<redimo_domov_svetla_zmen> <redimo_domov_svetla_ake> [{redimo_domov_svetla_izba:izba}] na {redimo_domov_svetla_farba:farba}"
          - "<redimo_domov_svetla_zmen> <redimo_domov_svetla_ake> na {redimo_domov_svetla_farba:farba} {redimo_domov_svetla_izba:izba}"
          - "<redimo_domov_svetla_zmen> {redimo_domov_svetla_farba:farba} (<redimo_domov_svetla_ake>|farbu [svetla|svetiel]) \
             [{redimo_domov_svetla_izba:izba}]"
          - "<redimo_domov_svetla_zmen> {redimo_domov_svetla_farba:farba} {redimo_domov_svetla_izba:izba}"
          - "{redimo_domov_svetla_izba:izba} <redimo_domov_svetla_zmen> {redimo_domov_svetla_farba:farba} <redimo_domov_svetla_ake>"
[% if mena.z %]
          - "<redimo_domov_svetla_zmen> {redimo_domov_svetla_svetlo:svetlo} na {redimo_domov_svetla_farba:farba}"
[% endif %]
  # Bez slova svetlá je to aj televízor a hudba. „Zhasni všetko“ ostáva len pre svetlá.
  RedimoDomovSvetlaVypniVsetko:
    data:
      - sentences:
          - "(vypni|vypnite|povypínaj|povypínajte) [úplne] všetko [<redimo_domov_svetla_dom>]"
          - "<redimo_domov_svetla_dom> (vypni|vypnite|povypínaj|povypínajte) [úplne] všetko"
  RedimoDomovSvetlaZhasniVsetky:
    data:
      - sentences:
          - "(zhasni|vypni|pozhasínaj|povypínaj) [úplne] všetky svetlá [<redimo_domov_svetla_dom>]"
          - "(zhasni|vypni|pozhasínaj|povypínaj) svetlá <redimo_domov_svetla_dom>"
          - "(zhasni|pozhasínaj) [úplne] všetko [<redimo_domov_svetla_dom>]"
          - "(zhasni|pozhasínaj) <redimo_domov_svetla_dom>"
          - "zhasni celý (dom|byt)"
  RedimoDomovSvetlaZhasniPoschodie:
    data:
      - sentences:
          - "(zhasni|vypni|pozhasínaj|povypínaj) [všetky] (svetlá|svetlo) {redimo_domov_svetla_poschodie:poschodie}"
          - "(zhasni|pozhasínaj) [všetko] {redimo_domov_svetla_poschodie:poschodie}"
          - "{redimo_domov_svetla_poschodie:poschodie} (zhasni|vypni|pozhasínaj|povypínaj) [všetky] (svetlá|svetlo)"
  RedimoDomovSvetlaZapniPoschodie:
    data:
      - sentences:
          - "(zapni|rozsvieť|zažni|zasvieť) [všetky] (svetlá|svetlo) {redimo_domov_svetla_poschodie:poschodie}"
          - "(rozsvieť|zasvieť) {redimo_domov_svetla_poschodie:poschodie}"
          - "{redimo_domov_svetla_poschodie:poschodie} (zapni|rozsvieť|zažni|zasvieť) [všetky] (svetlá|svetlo)"
  RedimoDomovSvetlaStavIzby:
    data:
      - sentences:
          - "(je|ostalo|zostalo) [ešte] (zapnuté|rozsvietené) [nejaké] svetlo {redimo_domov_svetla_izba:izba}"
          - "(je|ostalo|zostalo) [ešte] [nejaké] svetlo {redimo_domov_svetla_izba:izba} [ešte] (zapnuté|rozsvietené)"
          - "(je|ostalo|zostalo) [ešte] {redimo_domov_svetla_izba:izba} [ešte] (zapnuté|rozsvietené) [svetlo]"
          - "(je|ostalo|zostalo) [ešte] {redimo_domov_svetla_izba:izba} [ešte] (zasvietené|rozsvietené|zhasnuté)"
          - "(sú|ostali|zostali) [ešte] (zapnuté|rozsvietené) [nejaké] svetlá {redimo_domov_svetla_izba:izba}"
          - "(svieti|svietia) [sa] [ešte] [niečo|nejaké] [svetlo|svetlá] {redimo_domov_svetla_izba:izba} [ešte] [svetlo|svetlá]"
  RedimoDomovSvetlaKtoreSvietia:
    data:
      - sentences:
          - "(ktoré|aké) svetlá [teraz|ešte|práve] svietia [<redimo_domov_svetla_dom>]"
          - "(ktoré|aké) svetlá sú [teraz|ešte|práve] (zapnuté|rozsvietené) [<redimo_domov_svetla_dom>]"
          - "čo [všetko|všade] [teraz|ešte|práve] svieti [<redimo_domov_svetla_dom>]"
          - "kde [všade] [sa] [teraz|ešte|práve] svieti [svetlo]"
          - "kde [všade] [teraz|ešte|práve] (svietia svetlá|je zapnuté svetlo|sú zapnuté svetlá)"
          - "(svieti|svietia) [sa] [ešte|teraz] niekde [ešte] [svetlo|svetlá]"
          - "(je|ostalo|zostalo) [ešte] niekde [ešte] (zapnuté|rozsvietené) svetlo"
          - "(je|ostalo|zostalo) [ešte] niekde [ešte] svetlo (zapnuté|rozsvietené)"
          - "(sú|ostali|zostali) [ešte] niekde [ešte] (zapnuté|rozsvietené) svetlá"
  RedimoDomovSvetlaFilm:
    data:
      - sentences:
          - "(ideme|ideme si|poďme|poďme si|idem|idem si) (pozerať|pozrieť) film [{redimo_domov_svetla_izba:izba}]"
          - "(pozeráme|pozerám|budeme pozerať) film [{redimo_domov_svetla_izba:izba}]"
          - "[<redimo_domov_svetla_film_zapni>] <redimo_domov_svetla_film> [{redimo_domov_svetla_izba:izba}]"
  RedimoDomovSvetlaFilmKoniec:
    data:
      - sentences:
          - "koniec filmu"
          - "film [sa] (skončil|dobehol)"
          - "(dopozerali|dopozeral|dopozerala) (sme|som) [film]"
          - "(vypni|vypnite|ukonči|ukončite|zruš|zrušte) <redimo_domov_svetla_film>"
  # „Zapamätaj si …“ a „zabudni …“ patria aj pamäti a „zapni …“ každému zariadeniu. Veta o scéne preto vždy hovorí o svetlách
  # alebo o scéne.
  RedimoDomovSvetlaScenaUloz:
    data:
      - sentences:
          - "(ulož|uložte|zapamätaj|zapamätajte) [si] [všetky|tieto|tie] (svetlá|svetlo) [{redimo_domov_svetla_izba:izba}] ako [scénu] {redimo_domov_svetla_scena:meno}"
          - "(ulož|uložte) [si] [tieto] [svetlá] [{redimo_domov_svetla_izba:izba}] [ako] scénu {redimo_domov_svetla_scena:meno}"
  RedimoDomovSvetlaScenaZapni:
    data:
      - sentences:
          - "(zapni|zapnite|nastav|nastavte|spusti|spustite|daj|dajte) scénu {redimo_domov_svetla_scena:meno}"
          - "(rozsvieť|rozsvieťte|nastav|nastavte|zapni|zapnite) svetlá ako {redimo_domov_svetla_scena:meno}"
          - "scéna {redimo_domov_svetla_scena:meno}"
  RedimoDomovSvetlaScenaZabudni:
    data:
      - sentences:
          - "(zabudni|zabudnite|vymaž|vymažte|zmaž|zmažte|zruš|zrušte) scénu {redimo_domov_svetla_scena:meno}"
  RedimoDomovSvetlaScenaZoznam:
    data:
      - sentences:
          - "(aké|ktoré) (mám|máme|sú) [uložené] scény [svetiel]"
          - "(aké|ktoré) scény (mám|máme|poznáš)"
          - "(vymenuj|povedz) [mi|nám] [všetky] [moje|naše] scény"
  RedimoDomovSvetlaOzdobneZapni:
    data:
      - sentences:
          - "(zapni|zapnite|rozsvieť|rozsvieťte|zažni|zažnite|zasvieť|zasvieťte) <redimo_domov_svetla_ozdobne>"
  RedimoDomovSvetlaOzdobneVypni:
    data:
      - sentences:
          - "(vypni|vypnite|zhasni|zhasnite) <redimo_domov_svetla_ozdobne>"
      - sentences:
          - "(vypni|vypnite|zhasni|zhasnite) [mi|nám] <redimo_domov_svetla_ozdobne> [na] dnes"
          - "(vypni|vypnite|zhasni|zhasnite) ich [na] dnes"
          - "dnes [už] (nezapínaj|nezapínajte|nerozsvecuj|nerozsvecujte) <redimo_domov_svetla_ozdobne>"
        slots: {dnes: ano}
expansion_rules:
  redimo_domov_svetla_film: "(režim film|filmový režim|režim kino)"
  redimo_domov_svetla_film_zapni: "(zapni|zapnite|nastav|nastavte|spusti|spustite)"
  redimo_domov_svetla_ozdobne: "((vianočné|ozdobné|sviatočné) (svetlá|svetielka|osvetlenie)|[vianočnú] výzdobu|[vianočný] stromček)"
  redimo_domov_svetla_rozsviet: "(rozsvieť|rozsvieťte|zasvieť|zasvieťte|zažni|zažnite)"
  redimo_domov_svetla_nastav: "(nastav|nastavte|daj|dajte|zmeň|zmeňte|stlm|stlmte|stiahni|stiahnite|zníž|znížte|zvýš|zvýšte)"
  redimo_domov_svetla_zmen: "(zmeň|zmeňte|nastav|nastavte|daj|dajte|prepni|prepnite)"
  redimo_domov_svetla_ake: "[všetky] (svetlo|svetlá|svetla|svetiel)"
  redimo_domov_svetla_na: "(na {redimo_domov_svetla_jas:hodnota}( percent| percentá| percento| %|%)|{redimo_domov_svetla_medza:hodnota})"
  redimo_domov_svetla_dom: "(všade|v [celom] dome|v [celom] byte|doma|po celom (dome|byte))"
lists:
  redimo_domov_svetla_minuty:
    values:
      - {in: "jednu", out: 1}
[% for polozka in cisla.jas %]
      - [[ polozka | y ]]
[% endfor %]
[% for i in range(1, 21) %]
      - {in: [[ ("sto" ~ (male[i] if i < 20 else "dvadsať")) | y ]], out: [[ 100 + i ]]}
[% endfor %]
[% for i in range(101, 121) %]
      - {in: "[[ i ]]", out: [[ i ]]}
[% endfor %]
  redimo_domov_svetla_dlzka:
    wildcard: true
  redimo_domov_svetla_poschodie:
    values:
[% for veta, kluc in poschodia if veta not in ns.izby %]
      - {in: [[ veta | y ]], out: [[ kluc ]]}
[% endfor %]
  redimo_domov_svetla_izba:
    values:
[% for m in profil.miestnosti %]
      - {in: [[ m.kde | slova | lower | y ]], out: [[ m.id ]]}
[% endfor %]
  redimo_domov_svetla_jas:
    values: [[ cisla.jas | y ]]
  redimo_domov_svetla_medza:
    values:
      - {in: "(naplno|na plno|na maximum|na plný (jas|výkon))", out: 100}
      - {in: "na polovicu", out: 50}
      - {in: "na minimum", out: 1}
  redimo_domov_svetla_farba:
    values:
[% for kmen, id in farby %]
      - {in: [[ (kmen ~ "(ú|é|á|o)") | y ]], out: [[ id ]]}
[% endfor %]
      - {in: "(žltú|žlté|žltá|žlto)", out: zlta}
      - {in: "(bielu|biele|biela|bielo|neutrálnu [bielu]|neutrálne [biele])", out: biela}
      - {in: "(teplú [bielu]|teplé [biele])", out: tepla}
      - {in: "(studenú [bielu]|studené [biele])", out: studena}
  redimo_domov_svetla_scena:
    wildcard: true
[% if mena.z %]
  redimo_domov_svetla_svetlo:
    values: [[ mena.z | y ]]
[% endif %]
