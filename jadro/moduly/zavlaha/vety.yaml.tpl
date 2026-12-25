[# Dĺžky sa skladajú tu, aby číslica aj slovo viedli k tomu istému počtu minút. Viac než 60 zoznam nemá, taká veta
   sa nerozpozná a vodu nepustí. #]
[% set male = ["", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť", "desať", "jedenásť", "dvanásť",
               "trinásť", "štrnásť", "pätnásť", "šestnásť", "sedemnásť", "osemnásť", "devätnásť"] %]
[% set desiatky = ["", "", "dvadsať", "tridsať", "štyridsať", "päťdesiat", "šesťdesiat"] %]
[% set ns = namespace(minuty=[]) %]
[% for m in range(1, 61) %]
[% set slovom = [male[m]] if m < 20 else ([desiatky[m // 10]] if m % 10 == 0
                else [desiatky[m // 10] ~ male[m % 10], desiatky[m // 10] ~ " " ~ male[m % 10]]) %]
[% set jednotka = "minútu" if m == 1 else ("minúty" if m < 5 else "minút") %]
[% for tvar in ({1: ["jednu"], 2: ["dve"]}.get(m) or slovom) + [m ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ " " ~ jednotka, "out": m}) %]
[% endfor %]
[% endfor %]
[% set _ = ns.minuty.extend([{"in": "minútu", "out": 1}, {"in": "štvrť hodiny", "out": 15}, {"in": "štvrťhodinu", "out": 15},
                             {"in": "pol hodiny", "out": 30}, {"in": "polhodinu", "out": 30},
                             {"in": "trištvrte hodiny", "out": 45}, {"in": "hodinu", "out": 60},
                             {"in": "jednu hodinu", "out": 60}, {"in": "1 hodinu", "out": 60}]) %]
[# Mená okruhov sú v moduly/zavlaha.json. „Polej trávnik“ patrí celej záhrade, len kým sa tak nevolá niektorý okruh. #]
[% set mena = namespace(z=[]) %]
[% for o in profil.udaje("zavlaha").get("okruhy", []) if o is mapping %]
[% for tvar in o.get("tvary", []) if tvar is string and tvar | slova | trim %]
[% set _ = mena.z.append(tvar | slova | lower | trim) %]
[% endfor %]
[% endfor %]
language: sk
expansion_rules:
  redimo_domov_zavlaha_co: "(závlahu|polievanie|zavlažovanie)"
intents:
  # Pustenie vody potvrdzuje človek. Odpoveď dáva integrácia redimo_domov, preto v intent_script nie je.
  RedimoDomovZavlahaPolej:
    data:
      - sentences:
[% if "záhradu" not in mena.z %]
          - "(polej|polejte|zalej|zalejte|polievaj|polievajte) [mi|nám] záhradu [na] [{redimo_domov_zavlaha_minuty:minuty}]"
[% endif %]
[% if "trávnik" not in mena.z %]
          - "(polej|polejte|zalej|zalejte|polievaj|polievajte) [mi|nám] trávnik [na] [{redimo_domov_zavlaha_minuty:minuty}]"
[% endif %]
[% if mena.z %]
          - "(polej|polejte|zalej|zalejte|polievaj|polievajte) [mi|nám] [okruh] {redimo_domov_zavlaha_okruh:okruh} \
             [na] [{redimo_domov_zavlaha_minuty:minuty}]"
[% endif %]
          - "(zapni|zapnite|spusti|spustite|pusti|pustite) <redimo_domov_zavlaha_co> [na] [{redimo_domov_zavlaha_minuty:minuty}]"
  # „Zastav vodu“ patrí modulu hlas, zatvára hlavný uzáver.
  RedimoDomovZavlahaZastav:
    data:
      - sentences:
          - "(zastav|zastavte|vypni|vypnite|ukonči|ukončite|stopni) <redimo_domov_zavlaha_co>"
          - "(prestaň|prestaňte) polievať"
  RedimoDomovZavlahaKedy:
    data:
      - sentences:
          - "kedy [sa] (bude|budeš|budete) [najbližšie] polievať [záhrada|záhradu]"
          - "kedy (pôjde|sa spustí) závlaha"
  RedimoDomovZavlahaPreco:
    data:
      - sentences:
          - "prečo sa [dnes] nepolievalo"
          - "prečo [si|ste] dnes (nepolievala|nepolievali)"
          - "prečo dnes nešla závlaha"
  # Zimný režim chráni potrubie pred mrazom, preto ho hlas len zapína. Vypne ho človek v Home Assistante.
  RedimoDomovZavlahaZimaZapni:
    data:
      - sentences:
          - "(zapni|zapnite|nastav) zimný režim (závlahy|závlahe|polievania)"
lists:
[% if mena.z %]
  redimo_domov_zavlaha_okruh:
    values: [[ mena.z | y ]]
[% endif %]
  redimo_domov_zavlaha_minuty:
    values: [[ ns.minuty | y ]]
