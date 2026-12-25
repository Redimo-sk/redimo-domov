[# Časy a dĺžky sa skladajú tu, aby hovorený tvar aj číslice viedli k tomu istému času.
   Zoznam cas dáva hodinu v tvare 06:00, „pol siedmej“ rovno 06:30. Minúty za hodinou sú v zozname minuta. #]
[% set male = ["nula", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť", "desať", "jedenásť", "dvanásť",
               "trinásť", "štrnásť", "pätnásť", "šestnásť", "sedemnásť", "osemnásť", "devätnásť"] %]
[% set desiatky = ["", "", "dvadsať", "tridsať", "štyridsať", "päťdesiat"] %]
[% set ns = namespace(cas=[], minuta=[], minuty=[]) %]
[# Tvary hodiny: o šiestej, na šiestu, šesť. #]
[% set o = ["nultej", "jednej", "druhej", "tretej", "štvrtej", "piatej", "šiestej", "siedmej", "ôsmej", "deviatej", "desiatej",
            "jedenástej", "dvanástej", "trinástej", "štrnástej", "pätnástej", "šestnástej", "sedemnástej", "osemnástej",
            "devätnástej", "dvadsiatej", "dvadsiatej prvej", "dvadsiatej druhej", "dvadsiatej tretej"] %]
[% set na = ["nultú", "jednu", "druhú", "tretiu", "štvrtú", "piatu", "šiestu", "siedmu", "ôsmu", "deviatu", "desiatu",
             "jedenástu", "dvanástu", "trinástu", "štrnástu", "pätnástu", "šestnástu", "sedemnástu", "osemnástu",
             "devätnástu", "dvadsiatu", "dvadsiatu prvú", "dvadsiatu druhú", "dvadsiatu tretiu"] %]
[% for h in range(24) %]
[% set slovom = {1: "jedna", 2: "dve", 20: "dvadsať", 21: "dvadsaťjeden", 22: "dvadsaťdva", 23: "dvadsaťtri"}.get(h) or male[h] %]
[% for tvar in [o[h], na[h], slovom, h ~ "", "%02d" | format(h)] | unique %]
[% set _ = ns.cas.append({"in": tvar, "out": "%02d:00" | format(h)}) %]
[% endfor %]
[% endfor %]
[% set _ = ns.cas.extend([{"in": "polnoci", "out": "00:00"}, {"in": "polnoc", "out": "00:00"}]) %]
[% for h in range(1, 13) %]
[% set predtym = "%02d" | format((h - 2) % 12 + 1) %]
[% set pocet = {1: "jednu", 2: "dve"}.get(h) or male[h] %]
[% set _ = ns.cas.extend([{"in": "pol " ~ o[h], "out": predtym ~ ":30"}, {"in": "štvrť na " ~ pocet, "out": predtym ~ ":15"},
                          {"in": "trištvrte na " ~ pocet, "out": predtym ~ ":45"}, {"in": "pol " ~ h, "out": predtym ~ ":30"},
                          {"in": "štvrť na " ~ h, "out": predtym ~ ":15"}, {"in": "trištvrte na " ~ h, "out": predtym ~ ":45"}]) %]
[% endfor %]
[% for m in range(60) %]
[% set slovom = [male[m]] if m < 20 else ([desiatky[m // 10]] if m % 10 == 0
                else [desiatky[m // 10] ~ male[m % 10], desiatky[m // 10] ~ " " ~ male[m % 10]]) %]
[% set cislicou = [m ~ "", "%02d" | format(m)] | unique | list %]
[% for tvar in slovom + (["nula " ~ male[m], "nula " ~ m] if 0 < m < 10 else []) + cislicou %]
[% set _ = ns.minuta.append({"in": tvar, "out": m}) %]
[% endfor %]
[% if m %]
[% set jednotka = "minútu" if m == 1 else ("minúty" if m < 5 else "minút") %]
[% for tvar in {1: ["jednu", "1"], 2: ["dve", "2"]}.get(m) or slovom + [m ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ " " ~ jednotka, "out": m}) %]
[% endfor %]
[% endif %]
[% endfor %]
[% for h in range(2, 13) %]
[% for tvar in [male[h] if h > 2 else "dve", h ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ (" hodiny" if h < 5 else " hodín"), "out": h * 60}) %]
[% endfor %]
[% endfor %]
[% set _ = ns.minuty.extend([{"in": "minútu", "out": 1}, {"in": "hodinu", "out": 60}, {"in": "jednu hodinu", "out": 60}, {"in": "1 hodinu", "out": 60},
                             {"in": "pol hodiny", "out": 30}, {"in": "polhodinu", "out": 30}, {"in": "štvrť hodiny", "out": 15},
                             {"in": "štvrťhodinu", "out": 15}, {"in": "trištvrte hodiny", "out": 45},
                             {"in": "hodinu a pol", "out": 90}, {"in": "poldruha hodiny", "out": 90}]) %]
[# „Zobuď Petra“: mená členov v štvrtom páde. #]
[% set ludia = namespace(koho=[]) %]
[% for o in profil.osoby %]
[% for tvar in (o.oslovenie | pady).koho | select %]
[% set _ = ludia.koho.append({"in": tvar, "out": tvar | capitalize}) %]
[% endfor %]
[% endfor %]
language: sk
intents:
  RedimoDomovBudikNastav:
    data:
      - sentences:
          - "<redimo_domov_budik_povel> [{redimo_domov_budik_den:den}] [{redimo_domov_budik_opakovanie:opakovanie}] [{redimo_domov_budik_cast:cast}] <redimo_domov_budik_o> [{redimo_domov_budik_cast:cast}] [{redimo_domov_budik_den:den}] [{redimo_domov_budik_opakovanie:opakovanie}]"
          - "{redimo_domov_budik_den:den} [{redimo_domov_budik_cast:cast}] <redimo_domov_budik_osoba> (zobuď|zobuďte) [{redimo_domov_budik_cast:cast}] <redimo_domov_budik_o> [{redimo_domov_budik_cast:cast}]"
          - "{redimo_domov_budik_opakovanie:opakovanie} <redimo_domov_budik_osoba> (zobuď|zobuďte|buď|buďte) <redimo_domov_budik_o> [{redimo_domov_budik_cast:cast}]"
          - "<redimo_domov_budik_povel> (o|za) {redimo_domov_budik_minuty:minuty}"
      # Ďalší budík k tomu, ktorý už je.
      - sentences:
          - "(zobuď|zobuďte) (ma|nás|{redimo_domov_budik_koho:kto}) (aj|ešte|ešte aj|potom aj) [{redimo_domov_budik_den:den}] [{redimo_domov_budik_cast:cast}] <redimo_domov_budik_o> [{redimo_domov_budik_cast:cast}]"
          - "(nastav|nastavte|daj|zapni) [mi|nám] (druhý|ďalší|ešte jeden|ešte) budík [pre {redimo_domov_budik_koho:kto}] [{redimo_domov_budik_den:den}] [{redimo_domov_budik_opakovanie:opakovanie}] [{redimo_domov_budik_cast:cast}] <redimo_domov_budik_o> [{redimo_domov_budik_cast:cast}] [{redimo_domov_budik_den:den}] [{redimo_domov_budik_opakovanie:opakovanie}]"
        slots: {dalsi: ano}
  RedimoDomovBudikVynechaj:
    data:
      - sentences:
          - "{redimo_domov_budik_den:den} [ráno] <redimo_domov_budik_osoba> (nebuď|nebuďte)"
          - "(nebuď|nebuďte) <redimo_domov_budik_osoba> {redimo_domov_budik_den:den} [ráno]"
          - "{redimo_domov_budik_den:den} [ráno] (nechcem|nechceme|nepotrebujem|nepotrebujeme) budík"
          - "{redimo_domov_budik_den:den} [ráno] [nech] budík [nech] (nezvoní|nechcem|nechceme)"
          - "{redimo_domov_budik_den:den} [ráno] bez budíka"
          - "(zruš|zrušte|vypni|vynechaj|vynechajte) [mi|nám] budík [na] {redimo_domov_budik_den:den} [ráno]"
          - "(zruš|zrušte|vypni|vynechaj|vynechajte) [mi|nám] [na] {redimo_domov_budik_den:den} budík"
          - "(zruš|zrušte|vypni|vynechaj|vynechajte) [mi|nám] {redimo_domov_budik_ktory:den} budík"
          - "(zruš|zrušte|vypni|vynechaj|vynechajte) [mi|nám] [na] {redimo_domov_budik_den:den} [ráno] budík (<redimo_domov_budik_o>|pre {redimo_domov_budik_koho:kto})"
          - "(zruš|zrušte|vypni|vynechaj|vynechajte) [mi|nám] budík (<redimo_domov_budik_o>|pre {redimo_domov_budik_koho:kto}) [na] {redimo_domov_budik_den:den} [ráno]"
  RedimoDomovBudikZrus:
    data:
      - sentences:
          - "(zruš|zrušte|zuš) [mi|nám] [ten|môj|náš] (budík|budíček|budenie) [pre {redimo_domov_budik_koho:kto}]"
          - "(zruš|zrušte|zuš) [mi|nám] [ten|môj|náš] budík <redimo_domov_budik_o> [{redimo_domov_budik_cast:cast}]"
          - "(zruš|zrušte|zuš) [mi|nám] budík {redimo_domov_budik_opakovanie:opakovanie}"
          - "budík (zruš|zrušte)"
          - "[už|viac] <redimo_domov_budik_osoba> [už|viac] (nebuď|nebuďte)"
          - "(nebuď|nebuďte) <redimo_domov_budik_osoba> [už|viac]"
  RedimoDomovBudikVypni:
    data:
      - sentences:
          - "(vypni|vypnite|zastav|zastavte|stíš|stopni) [mi|nám] [už] [ten] (budík|budenie)"
          - "budík (vypni|vypnite|stop|stačí)"
          - "stop budík"
        slots: {co: vypni}
      - sentences:
          - "[už] (som|sme) [už] hore"
          - "[už] (vstávam|vstávame)"
          - "[už] som [už] (vstal|vstala|zobudený|zobudená)"
        slots: {co: hore}
  RedimoDomovBudikOdloz:
    data:
      - sentences:
          - "(odlož|odložte) [mi|nám] [ešte] [ten] (budík|budenie) [ešte] [(o|na) {redimo_domov_budik_minuty:minuty}]"
          - "(odlož|odložte) [mi|nám] o {redimo_domov_budik_minuty:minuty} budík"
  RedimoDomovBudikVolby:
    data:
      - sentences:
          - "<redimo_domov_budik_sviatky> (ma|nás) (nebuď|nebuďte)"
          - "(nebuď|nebuďte) (ma|nás) <redimo_domov_budik_sviatky>"
          - "[nech] budík [nech] <redimo_domov_budik_sviatky> [nech] nezvoní"
          - "<redimo_domov_budik_sviatky> [nech] budík [nech] nezvoní"
          - "<redimo_domov_budik_sviatky> (nechcem|nechceme|nepotrebujem|nepotrebujeme) budík"
        slots: {sviatky: nezvoní}
      - sentences:
          - "[aj] <redimo_domov_budik_sviatky> (ma|nás) (buď|buďte|zobuď|zobuďte)"
          - "(buď|buďte|zobuď|zobuďte) (ma|nás) aj <redimo_domov_budik_sviatky>"
          - "[nech] budík [nech] zvoní aj <redimo_domov_budik_sviatky>"
          - "[nech] budík aj <redimo_domov_budik_sviatky> [nech] zvoní"
        slots: {sviatky: zvoní}
      - sentences:
          - "večer sa (ma|nás) (pýtaj|opýtaj|spýtaj|pýtajte|opýtajte|spýtajte) na budík"
          - "(pýtaj|opýtaj|spýtaj|pýtajte|opýtajte|spýtajte) sa (ma|nás) [každý] večer na budík"
        slots: {otazka: áno}
      - sentences:
          - "[už] sa (ma|nás) [večer] (nepýtaj|nepýtajte) na budík"
          - "večer sa (ma|nás) (nepýtaj|nepýtajte) na budík"
          - "(nepýtaj|nepýtajte) sa (ma|nás) [večer] na budík"
        slots: {otazka: nie}
  RedimoDomovBudikKedy:
    data:
      - sentences:
          - "(kedy|o koľkej|na kedy|na koľkú|na koľko) (mám|máme) [<redimo_domov_budik_inokedy>] [nastavený|zapnutý] budík [<redimo_domov_budik_inokedy>]"
          - "(kedy|o koľkej) (ma|nás) [<redimo_domov_budik_inokedy>] (zobudíš|zobudíte|budeš budiť|budete budiť)"
          - "(kedy|o koľkej) [mi|nám] [<redimo_domov_budik_inokedy>] (zvoní|zazvoní|bude zvoniť) budík"
          - "(je|mám|máme) [<redimo_domov_budik_inokedy>] (nastavený|zapnutý) [nejaký] budík [<redimo_domov_budik_inokedy>]"
          - "(je|mám|máme) [<redimo_domov_budik_inokedy>] budík [<redimo_domov_budik_inokedy>] [nastavený|zapnutý]"
expansion_rules:
  redimo_domov_budik_osoba: "(ma|nás|{redimo_domov_budik_koho:kto})"
  redimo_domov_budik_povel: "((zobuď|zobuďte|prebuď|vzbuď) <redimo_domov_budik_osoba>|(nastav|nastavte|daj|zapni) [mi|nám] budík [pre {redimo_domov_budik_koho:kto}]|budík [mi|nám] (nastav|nastavte|daj)|budík [pre {redimo_domov_budik_koho:kto}])"
  redimo_domov_budik_sviatky: "(cez|na) (sviatky|sviatok|každý sviatok|všetky sviatky) [a [cez|na] (voľno|dovolenku)]"
  # „O šesť hodín“ znamená za šesť hodín, preto slovo hodín patrí k času len po „na“.
  redimo_domov_budik_o: "([o|na] {redimo_domov_budik_cas:cas} [hodine|hodinu]|na {redimo_domov_budik_cas:cas} (hodín|hodiny)|[o|na] {redimo_domov_budik_cas:cas}(:|.| ){redimo_domov_budik_minuta:minuta} [minút|minúty]|na {redimo_domov_budik_cas:cas} (hodín|hodiny) [a] {redimo_domov_budik_minuta:minuta} [minút|minúty])"
  redimo_domov_budik_inokedy: "([na] (dnes|zajtra) [ráno|večer])"
lists:
  redimo_domov_budik_koho:
    values: [[ ludia.koho | y ]]
  redimo_domov_budik_cas:
    values: [[ ns.cas | y ]]
  redimo_domov_budik_minuta:
    values: [[ ns.minuta | y ]]
  redimo_domov_budik_minuty:
    values: [[ ns.minuty | y ]]
  redimo_domov_budik_cast:
    values:
      - {in: "ráno", out: rano}
      - {in: "dopoludnia", out: rano}
      - {in: "doobeda", out: rano}
      - {in: "popoludní", out: vecer}
      - {in: "poobede", out: vecer}
      - {in: "večer", out: vecer}
      - {in: "v noci", out: noc}
      - {in: "nadránom", out: noc}
  redimo_domov_budik_den:
    values: ["dnes", "zajtra"]
  redimo_domov_budik_ktory:
    values:
      - {in: "zajtrajší", out: zajtra}
      - {in: "dnešný", out: dnes}
  redimo_domov_budik_opakovanie:
    values:
      - {in: "pracovné dni", out: "pracovné dni"}
      - {in: "na pracovné dni", out: "pracovné dni"}
      - {in: "v pracovné dni", out: "pracovné dni"}
      - {in: "každý pracovný deň", out: "pracovné dni"}
      - {in: "cez týždeň", out: "pracovné dni"}
      - {in: "od pondelka do piatka", out: "pracovné dni"}
      - {in: "každý deň", out: "každý deň"}
      - {in: "na každý deň", out: "každý deň"}
      - {in: "každé ráno", out: "každý deň"}
      - {in: "denne", out: "každý deň"}
