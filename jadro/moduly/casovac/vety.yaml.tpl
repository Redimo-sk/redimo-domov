[# Dĺžka sa skladá tu, aby slová aj číslice viedli k tomu istému počtu sekúnd: „osem minút“, „8 minút“, „hodinu a pol“. #]
[% set male = ["", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť", "desať", "jedenásť", "dvanásť",
               "trinásť", "štrnásť", "pätnásť", "šestnásť", "sedemnásť", "osemnásť", "devätnásť"] %]
[% set desiatky = ["", "", "dvadsať", "tridsať", "štyridsať", "päťdesiat", "šesťdesiat", "sedemdesiat", "osemdesiat",
                   "deväťdesiat"] %]
[% set ns = namespace(hodiny=[], minuty=[], sekundy=[]) %]
[% for zoznam, kolko, nasobok, jednu, dve, pat in [(ns.hodiny, 24, 3600, "hodinu", "hodiny", "hodín"),
    (ns.minuty, 120, 60, "minútu", "minúty", "minút"), (ns.sekundy, 120, 1, "sekundu", "sekundy", "sekúnd")] %]
[% set _ = zoznam.extend([{"in": jednu, "out": nasobok}, {"in": "(jednu|1) " ~ jednu, "out": nasobok}]) %]
[% for n in range(2, kolko + 1) %]
[% set d = n % 100 %]
[% set slovom = ("sto" if n >= 100 else "") ~ (male[d] if d < 20 else desiatky[d // 10] ~ male[d % 10]) %]
[% set slovom = "dve" if n == 2 else slovom %]
[% set tvar = dve if n < 5 else ("(" ~ pat ~ "|" ~ dve ~ ")") %]
[% set _ = zoznam.append({"in": "(" ~ slovom ~ "|" ~ n ~ ") " ~ tvar, "out": n * nasobok}) %]
[% endfor %]
[% endfor %]
[% set _ = ns.hodiny.extend([{"in": "(pol hodiny|polhodinu|polhodinku)", "out": 1800}, {"in": "trištvrte hodiny", "out": 2700},
    {"in": "(štvrť hodiny|štvrťhodinu|štvrťhodinku)", "out": 900}, {"in": "(hodinu a pol|poldruha hodiny)", "out": 5400},
    {"in": "(dve|2) a pol hodiny", "out": 9000}]) %]
[% set _ = ns.minuty.extend([{"in": "pol minúty", "out": 30}, {"in": "minútu a pol", "out": 90},
    {"in": "(dve|2) a pol minúty", "out": 150}, {"in": "(tri|3) a pol minúty", "out": 210},
    {"in": "(štyri|4) a pol minúty", "out": 270}]) %]
language: sk
expansion_rules:
  redimo_domov_casovac_co: "(minútku|minutku|minútka|minutka|časovač|odpočet|stopky)"
  redimo_domov_casovac_coho: "(minútke|minutke|časovači|minútky|minutky|časovača)"
  redimo_domov_casovac_povel: "(nastav|nastavte|daj|dajte|zapni|zapnite|spusti|spustite|pusti)"
  redimo_domov_casovac_dlho: "({redimo_domov_casovac_hodin:hodiny} [a] {redimo_domov_casovac_minut:minuty}|{redimo_domov_casovac_hodin:hodiny}|{redimo_domov_casovac_minut:minuty} [a] {redimo_domov_casovac_sekund:sekundy}|{redimo_domov_casovac_minut:minuty}|{redimo_domov_casovac_sekund:sekundy})"
intents:
  RedimoDomovCasovacNastav:
    data:
      - sentences:
          - "[<redimo_domov_casovac_povel>] [mi|nám] <redimo_domov_casovac_co> [na] <redimo_domov_casovac_dlho>"
          - "[<redimo_domov_casovac_povel>] [mi|nám] <redimo_domov_casovac_co> na {redimo_domov_casovac_text:nazov} na <redimo_domov_casovac_dlho>"
          - "[<redimo_domov_casovac_povel>] [mi|nám] <redimo_domov_casovac_co> [na] <redimo_domov_casovac_dlho> na {redimo_domov_casovac_text:nazov}"
          - "<redimo_domov_casovac_povel> [mi|nám] na {redimo_domov_casovac_text:nazov} <redimo_domov_casovac_co> [na] <redimo_domov_casovac_dlho>"
          - "<redimo_domov_casovac_povel> [mi|nám] <redimo_domov_casovac_co>"
          - "(odpočítaj|odpočítajte|odpočítavaj|stopni|stopnite|odmeraj) [mi|nám] <redimo_domov_casovac_dlho> [na {redimo_domov_casovac_text:nazov}]"
          - "(o|za) <redimo_domov_casovac_dlho> [mi|nám] (zazvoň|cinkni|pípni|sa ozvi)"
          - "(zazvoň|cinkni|pípni|ozvi sa) [mi|nám] (o|za) <redimo_domov_casovac_dlho>"
  RedimoDomovCasovacStav:
    data:
      - sentences:
          - "koľko [ešte] [času] (ostáva|zostáva|zostalo|ostalo) [ešte] [času]"
          - "koľko [ešte] [času] (ostáva|zostáva|zostalo|ostalo) [ešte] [času] na {redimo_domov_casovac_text:nazov}"
          - "koľko [ešte] [času] (ostáva|zostáva|má|zostalo|ostalo) [ešte] [času] [na] <redimo_domov_casovac_coho>"
          - "koľko [ešte] (mám|máme|je) [ešte] na (minútke|minutke|časovači)"
          - "(kedy|o koľko) (zazvoní|skončí) (minútka|minutka|časovač)"
          - "(aké|ktoré) (minútky|minutky|časovače) (bežia|sú|mám|máme) [teraz|spustené]"
          - "(beží|bežia|mám|máme) [nejaká|nejaké|nejakú|spustenú] (minútka|minútky|minútku|časovač|časovače)"
  RedimoDomovCasovacZrus:
    data:
      - sentences:
          - "(zruš|zrušte|vypni|vypnite|zastav|zastavte|stopni|ukonči) [mi|nám] [tú|ten] <redimo_domov_casovac_co>"
          - "(zruš|zrušte|vypni|vypnite|zastav|zastavte|stopni|ukonči) [mi|nám] [tú|ten] <redimo_domov_casovac_co> na {redimo_domov_casovac_text:nazov}"
          - "(minútku|minutku|časovač) [na {redimo_domov_casovac_text:nazov}] už (netreba|nepotrebujem|nepotrebujeme)"
      - sentences:
          - "(zruš|zrušte|vypni|vypnite|zastav|zastavte) [mi|nám] všetky (minútky|minutky|časovače)"
        slots: {vsetky: ano}
  RedimoDomovCasovacPosun:
    data:
      - sentences:
          - "(predĺž|predĺžte) [mi|nám] <redimo_domov_casovac_co> [na {redimo_domov_casovac_text:nazov}] o <redimo_domov_casovac_dlho>"
          - "(pridaj|pridajte) [mi|nám] [ešte] <redimo_domov_casovac_dlho> [k|na] [<redimo_domov_casovac_coho>|<redimo_domov_casovac_co>]"
          - "(pridaj|pridajte) [ešte] (k|na) (<redimo_domov_casovac_coho>|<redimo_domov_casovac_co>) [ešte] <redimo_domov_casovac_dlho>"
          - "(pridaj|pridajte) [mi|nám] [ešte] <redimo_domov_casovac_dlho> na {redimo_domov_casovac_text:nazov}"
          - "(pridaj|pridajte) [mi|nám] na {redimo_domov_casovac_text:nazov} [ešte] <redimo_domov_casovac_dlho>"
      - sentences:
          - "(skráť|skráťte) [mi|nám] <redimo_domov_casovac_co> [na {redimo_domov_casovac_text:nazov}] o <redimo_domov_casovac_dlho>"
          - "(uber|uberte) [mi|nám] <redimo_domov_casovac_dlho> [z] [<redimo_domov_casovac_coho>]"
        slots: {smer: menej}
  RedimoDomovCasovacPozastav:
    data:
      - sentences:
          - "(pozastav|pozastavte) [mi|nám] <redimo_domov_casovac_co>"
lists:
  redimo_domov_casovac_text:
    wildcard: true
  redimo_domov_casovac_hodin:
    values: [[ ns.hodiny | y ]]
  redimo_domov_casovac_minut:
    values: [[ ns.minuty | y ]]
  redimo_domov_casovac_sekund:
    values: [[ ns.sekundy | y ]]
