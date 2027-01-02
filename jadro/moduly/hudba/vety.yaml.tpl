[# Čísla sa skladajú tu, aby slovo aj číslice viedli k tej istej hodnote, aj keď prepis vynechá diakritiku. #]
[% set male = ["", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť", "desať", "jedenásť", "dvanásť",
               "trinásť", "štrnásť", "pätnásť", "šestnásť", "sedemnásť", "osemnásť", "devätnásť"] %]
[% set desiatky = ["", "", "dvadsať", "tridsať", "štyridsať", "päťdesiat", "šesťdesiat", "sedemdesiat", "osemdesiat",
                   "deväťdesiat"] %]
[% set ns = namespace(uroven=[], minuty=[], izby=[], zdroj=[], stanice=[], tvary=[]) %]
[% for n in range(1, 101) %]
[% set slovom = {1: ["jeden", "jedna", "jedno"], 2: ["dva", "dve"], 100: ["sto"]}.get(n)
                or ([male[n]] if n < 20 else ([desiatky[n // 10]] if n % 10 == 0
                else [desiatky[n // 10] ~ male[n % 10], desiatky[n // 10] ~ " " ~ male[n % 10]])) %]
[% for tvar in slovom + [n ~ ""] %]
[% set _ = ns.uroven.append({"in": tvar, "out": n}) %]
[% endfor %]
[% set jednotka = "minútu" if n == 1 else ("minúty" if n < 5 else "minút") %]
[% for tvar in {1: ["jednu", "1"], 2: ["dve", "2"]}.get(n) or slovom + [n ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ " " ~ jednotka, "out": n}) %]
[% endfor %]
[% endfor %]
[% for h in range(2, 13) %]
[% for tvar in [male[h] if h > 2 else "dve", h ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ (" hodiny" if h < 5 else " hodín"), "out": h * 60}) %]
[% endfor %]
[% endfor %]
[% set _ = ns.minuty.extend([{"in": "minútu", "out": 1}, {"in": "hodinu", "out": 60}, {"in": "jednu hodinu", "out": 60},
                             {"in": "1 hodinu", "out": 60}, {"in": "pol hodinu", "out": 30}, {"in": "pol hodiny", "out": 30},
                             {"in": "polhodinu", "out": 30}, {"in": "štvrť hodinu", "out": 15}, {"in": "štvrť hodiny", "out": 15},
                             {"in": "štvrťhodinu", "out": 15}, {"in": "trištvrte hodinu", "out": 45},
                             {"in": "trištvrte hodiny", "out": 45}, {"in": "hodinu a pol", "out": 90},
                             {"in": "poldruha hodiny", "out": 90}]) %]
[# Id aj mená staníc sú rovnaké ako v balicek.yaml.tpl. Stanica domácnosti nahradí predvolenú, ktorá má rovnaké id alebo meno. #]
[% set predvolene = [
  {"id": "slovensko", "meno": "Rádio Slovensko", "vyslovnosti": []},
  {"id": "regina", "meno": "Rádio Regina", "vyslovnosti": ["reginu", "regína", "regínu"]},
  {"id": "devin", "meno": "Rádio Devín", "vyslovnosti": []},
  {"id": "fm", "meno": "Rádio FM", "vyslovnosti": ["ef em", "efem"]},
  {"id": "expres", "meno": "Rádio Expres", "vyslovnosti": ["express"]},
  {"id": "europa2", "meno": "Európa 2", "vyslovnosti": ["európa dva", "európu 2", "európu dva"]},
  {"id": "melody", "meno": "Rádio Melody", "vyslovnosti": ["melódy", "melódia"]},
  {"id": "rock", "meno": "Rádio Rock", "vyslovnosti": ["rok"]},
  {"id": "fun", "meno": "Fun rádio", "vyslovnosti": ["fun", "fan rádio", "fan"]},
  {"id": "vlna", "meno": "Rádio Vlna", "vyslovnosti": ["vlnu"]}
] %]
[% set ns.zdroj = profil.udaje("hudba").get("stanice", []) | list %]
[% set vlastne = ns.zdroj | map(attribute="id") | list + ns.zdroj | map(attribute="meno") | map("trim") | map("lower") | list %]
[% for s in predvolene if s.id not in vlastne and s.meno | lower not in vlastne %]
[% set ns.zdroj = ns.zdroj + [s] %]
[% endfor %]
[% for s in ns.zdroj %]
[% set vyslovnosti = s.get("vyslovnosti", []) %]
[% for text in [s.get("meno", "")] + ([vyslovnosti] if vyslovnosti is string else vyslovnosti | list) %]
[# Slovo „rádio“ pred menom je vo vete nepovinné, preto v zozname nie je. Rovnaké meno dvoch staníc patrí prvej. #]
[% set cele = text | slova | lower | trim %]
[% set tvar = cele[6:] | trim if cele.startswith("rádio ") or cele.startswith("radio ") else cele %]
[% if tvar and s.get("id") and tvar not in ns.tvary %]
[% set _ = ns.tvary.append(tvar) %]
[% set _ = ns.stanice.append({"in": tvar, "out": s.get("id")}) %]
[% endif %]
[% endfor %]
[% endfor %]
[% for m in profil.miestnosti %]
[% set _ = ns.izby.append(m.kde | slova | lower) %]
[% endfor %]
language: sk
intents:
  RedimoDomovHudbaPokracuj:
    data:
      - sentences:
          - "(pokračuj|pokračujte) [ďalej] (v hudbe|v muzike|v prehrávaní hudby)"
        slots: {co: hudba}
      - sentences:
          - "(pokračuj|pokračujte) [ďalej] [v prehrávaní]"
        slots: {co: neurcene}
  RedimoDomovHudbaPusti:
    data:
      - sentences:
          - "<redimo_domov_hudba_pusti> [{redimo_domov_hudba_izba:izba}] [nejaké] rádio"
          - "<redimo_domov_hudba_pusti> [nejaké] rádio {redimo_domov_hudba_izba:izba}"
          - "{redimo_domov_hudba_izba:izba} [mi|nám] <redimo_domov_hudba_pusti> [nejaké] rádio"
          - "<redimo_domov_hudba_pusti> [{redimo_domov_hudba_izba:izba}] <redimo_domov_hudba_ktora>"
          - "<redimo_domov_hudba_pusti> <redimo_domov_hudba_ktora> {redimo_domov_hudba_izba:izba}"
          - "{redimo_domov_hudba_izba:izba} [mi|nám] <redimo_domov_hudba_pusti> <redimo_domov_hudba_ktora>"
          - "(prepni|prepnite|prelaď|prelaďte) na <redimo_domov_hudba_ktora> [{redimo_domov_hudba_izba:izba}]"
        slots: {co: radio}
      - sentences:
          - "<redimo_domov_hudba_pusti> [{redimo_domov_hudba_izba:izba}] [nejakú] <redimo_domov_hudba_hudbu>"
          - "<redimo_domov_hudba_pusti> [nejakú] <redimo_domov_hudba_hudbu> {redimo_domov_hudba_izba:izba}"
          - "{redimo_domov_hudba_izba:izba} [mi|nám] <redimo_domov_hudba_pusti> [nejakú] <redimo_domov_hudba_hudbu>"
        slots: {co: hudba}
  RedimoDomovHudbaDalsia:
    data:
      - sentences:
          - "[<redimo_domov_hudba_pusti>] <redimo_domov_hudba_dalsiu> [{redimo_domov_hudba_izba:izba}]"
          - "<redimo_domov_hudba_pusti> {redimo_domov_hudba_izba:izba} <redimo_domov_hudba_dalsiu>"
          - "{redimo_domov_hudba_izba:izba} [mi|nám] <redimo_domov_hudba_pusti> <redimo_domov_hudba_dalsiu>"
          - "(prepni|prepnite|prelaď|prelaďte) [na] <redimo_domov_hudba_dalsiu> [{redimo_domov_hudba_izba:izba}]"
          - "(preskoč|preskočte) [túto|tú] (pesničku|skladbu|stanicu) [{redimo_domov_hudba_izba:izba}]"
  RedimoDomovHudbaHlasitost:
    data:
      - sentences:
          - "(stíš|stíšte) [trochu|trošku|ešte] [<redimo_domov_hudba_zvuk>] [trochu|trošku|ešte] [{redimo_domov_hudba_izba:izba}]"
          - "(stíš|stíšte) {redimo_domov_hudba_izba:izba} [trochu|trošku|ešte] <redimo_domov_hudba_zvuk>"
          - "{redimo_domov_hudba_izba:izba} (stíš|stíšte) [trochu|trošku|ešte] [<redimo_domov_hudba_zvuk>]"
          - "[<redimo_domov_hudba_hraj>] [trochu|trošku|ešte] tichšie [{redimo_domov_hudba_izba:izba}]"
          - "(zníž|znížte|uber|uberte) [trochu|trošku|ešte] hlasitosť [{redimo_domov_hudba_coho:co}] [{redimo_domov_hudba_izba:izba}]"
        slots: {smer: tichsie}
      - sentences:
          - "(zosilni|zosilnite) [trochu|trošku|ešte] [<redimo_domov_hudba_zvuk>] [trochu|trošku|ešte] \
             [{redimo_domov_hudba_izba:izba}]"
          - "(zosilni|zosilnite) {redimo_domov_hudba_izba:izba} [trochu|trošku|ešte] <redimo_domov_hudba_zvuk>"
          - "{redimo_domov_hudba_izba:izba} (zosilni|zosilnite) [trochu|trošku|ešte] [<redimo_domov_hudba_zvuk>]"
          - "[<redimo_domov_hudba_hraj>] [trochu|trošku|ešte] hlasnejšie [{redimo_domov_hudba_izba:izba}]"
          - "(zvýš|zvýšte|pridaj|pridajte) [trochu|trošku|ešte] hlasitosť [{redimo_domov_hudba_coho:co}] [{redimo_domov_hudba_izba:izba}]"
        slots: {smer: hlasnejsie}
      - sentences:
          - "[<redimo_domov_hudba_nastav>] hlasitosť [{redimo_domov_hudba_coho:co}] [{redimo_domov_hudba_izba:izba}] [na] \
             <redimo_domov_hudba_kolko>"
          - "[<redimo_domov_hudba_nastav>] hlasitosť [{redimo_domov_hudba_coho:co}] [na] <redimo_domov_hudba_kolko> \
             {redimo_domov_hudba_izba:izba}"
          - "<redimo_domov_hudba_nastav> {redimo_domov_hudba_izba:izba} hlasitosť [{redimo_domov_hudba_coho:co}] [na] \
             <redimo_domov_hudba_kolko>"
          - "{redimo_domov_hudba_izba:izba} [<redimo_domov_hudba_nastav>] hlasitosť [{redimo_domov_hudba_coho:co}] [na] \
             <redimo_domov_hudba_kolko>"
        slots: {smer: presne}
  # „To“ je, čo v izbe práve ide: hudba alebo televízor.
  RedimoDomovHudbaTo:
    data:
      - sentences:
          - "(vypni|vypnite) to [{redimo_domov_hudba_izba:izba}]"
        slots: {povel: vypni}
      - sentences:
          - "(zastav|zastavte|pozastav|pozastavte|stopni|stopnite) [to] [{redimo_domov_hudba_izba:izba}]"
        slots: {povel: zastav}
  RedimoDomovHudbaZastav:
    data:
      - sentences:
          - "<redimo_domov_hudba_vypni> [{redimo_domov_hudba_izba:izba}] <redimo_domov_hudba_co_vypnut>"
          - "<redimo_domov_hudba_vypni> <redimo_domov_hudba_co_vypnut> {redimo_domov_hudba_izba:izba}"
          - "{redimo_domov_hudba_izba:izba} <redimo_domov_hudba_vypni> <redimo_domov_hudba_co_vypnut>"
          - "[už] (prestaň|prestaňte) [už] hrať [{redimo_domov_hudba_izba:izba}]"
          - "[už] (nehraj|nehrajte) [už] [{redimo_domov_hudba_izba:izba}]"
  RedimoDomovHudbaVypniO:
    data:
      - sentences:
          - "<redimo_domov_hudba_vypni> [{redimo_domov_hudba_izba:izba}] <redimo_domov_hudba_co_vypnut> <redimo_domov_hudba_o>"
          - "<redimo_domov_hudba_vypni> <redimo_domov_hudba_co_vypnut> {redimo_domov_hudba_izba:izba} <redimo_domov_hudba_o>"
          - "<redimo_domov_hudba_vypni> <redimo_domov_hudba_co_vypnut> <redimo_domov_hudba_o> {redimo_domov_hudba_izba:izba}"
          - "<redimo_domov_hudba_vypni> <redimo_domov_hudba_o> <redimo_domov_hudba_co_vypnut> [{redimo_domov_hudba_izba:izba}]"
          - "{redimo_domov_hudba_izba:izba} <redimo_domov_hudba_vypni> <redimo_domov_hudba_co_vypnut> <redimo_domov_hudba_o>"
          - "<redimo_domov_hudba_o> <redimo_domov_hudba_vypni> <redimo_domov_hudba_co_vypnut> [{redimo_domov_hudba_izba:izba}]"
  RedimoDomovHudbaCoHra:
    data:
      - sentences:
          - "čo [to] [teraz|práve] hrá [teraz|práve] [{redimo_domov_hudba_izba:izba}]"
          - "čo [to] [teraz|práve] {redimo_domov_hudba_izba:izba} [teraz|práve] hrá"
          - "(aká|ktorá) [to] (stanica|pesnička|skladba|hudba) [to] [teraz|práve] hrá [{redimo_domov_hudba_izba:izba}]"
          - "(aké|ktoré) [to] rádio [to] [teraz|práve] hrá [{redimo_domov_hudba_izba:izba}]"
          - "čo je to za (stanicu|pesničku|skladbu|hudbu|rádio)"
          - "ako sa volá (táto|tá) (stanica|pesnička|skladba)"
expansion_rules:
  redimo_domov_hudba_pusti: "(pusti|pustite|zapni|zapnite|spusti|spustite|zahraj|zahrajte|prehraj|prehrajte) [mi|nám]"
  redimo_domov_hudba_ktora: "[stanicu] [rádio] {redimo_domov_hudba_stanica:stanica}"
  redimo_domov_hudba_hudbu: "(hudbu|muziku|pesničku|pesničky)"
  redimo_domov_hudba_dalsiu: "((ďalšia|ďalšiu|nasledujúca|nasledujúcu) \
     [pesnička|pesničku|skladba|skladbu|stanica|stanicu]|inú (pesničku|skladbu|stanicu))"
  # Čo sa má stíšiť, sa vymenúva, aby „stíš budík“ ostalo budíku a „stíš televízor“ televízoru.
  # Kto povie „hudbu“, myslí hudbu. Kto povie „to“, myslí aj televízor.
  redimo_domov_hudba_zvuk: "(to|zvuk|hlasitosť|{redimo_domov_hudba_ktoru:co})"
  redimo_domov_hudba_hraj: "(hraj|hrajte|daj|dajte|pusti|pustite) [to|{redimo_domov_hudba_ktoru:co}]"
  redimo_domov_hudba_nastav: "(nastav|nastavte|daj|dajte|zmeň|zmeňte)"
  redimo_domov_hudba_kolko: "{redimo_domov_hudba_uroven:uroven}[ percent| percentá| %|%]"
  redimo_domov_hudba_vypni: "(vypni|vypnite|zastav|zastavte|stopni|stopnite|ukonči|ukončite)"
  redimo_domov_hudba_co_vypnut: "[to|tú|túto] (hudbu|muziku|rádio|pesničku|pesničky|prehrávanie)"
  redimo_domov_hudba_o: "(o|za) {redimo_domov_hudba_minuty:minuty}"
lists:
  redimo_domov_hudba_ktoru:
    values: [{in: "(hudbu|muziku|rádio|pesničku)", out: hudba}]
  redimo_domov_hudba_coho:
    values: [{in: "(hudby|muziky|rádia)", out: hudba}]
  redimo_domov_hudba_stanica:
    values: [[ ns.stanice | y ]]
  redimo_domov_hudba_uroven:
    values: [[ ns.uroven | y ]]
  redimo_domov_hudba_minuty:
    values: [[ ns.minuty | y ]]
  redimo_domov_hudba_izba:
    values:
[% for m in profil.miestnosti %]
      - {in: [[ m.kde | slova | lower | y ]], out: [[ m.id ]]}
[% endfor %]
[% for veta in ["všade", "v celom dome", "v celom byte", "po celom dome", "po celom byte", "vo všetkých izbách"]
   if veta not in ns.izby %]
      - {in: [[ veta | y ]], out: dom}
[% endfor %]
