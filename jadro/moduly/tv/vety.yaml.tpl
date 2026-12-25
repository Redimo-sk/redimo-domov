[# Čísla sa skladajú tu, aby slovo aj číslica viedli k tej istej hodnote. #]
[% set male = ["nula", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť", "desať", "jedenásť", "dvanásť",
               "trinásť", "štrnásť", "pätnásť", "šestnásť", "sedemnásť", "osemnásť", "devätnásť"] %]
[% set desiatky = ["", "", "dvadsať", "tridsať", "štyridsať", "päťdesiat", "šesťdesiat", "sedemdesiat", "osemdesiat",
                   "deväťdesiat", "sto"] %]
[% set ns = namespace(hlasitost=[], minuty=[], znamy=[]) %]
[% for n in range(101) %]
[% set slovom = [male[n]] if n < 20 else ([desiatky[n // 10]] if n % 10 == 0
                else [desiatky[n // 10] ~ male[n % 10], desiatky[n // 10] ~ " " ~ male[n % 10]]) %]
[% for tvar in slovom + [n ~ ""] %]
[% set _ = ns.hlasitost.append({"in": tvar, "out": n}) %]
[% endfor %]
[% if n %]
[% set jednotka = "minútu" if n == 1 else ("minúty" if n < 5 else "minút") %]
[% for tvar in {1: ["jednu", "1"], 2: ["dve", "2"]}.get(n) or slovom + [n ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ " " ~ jednotka, "out": n}) %]
[% endfor %]
[% endif %]
[% endfor %]
[% for h in range(2, 13) %]
[% for tvar in [male[h] if h > 2 else "dve", h ~ ""] %]
[% set _ = ns.minuty.append({"in": tvar ~ (" hodiny" if h < 5 else " hodín"), "out": h * 60}) %]
[% endfor %]
[% endfor %]
[% set _ = ns.minuty.extend([{"in": "minútu", "out": 1}, {"in": "hodinu", "out": 60}, {"in": "jednu hodinu", "out": 60},
                             {"in": "1 hodinu", "out": 60}, {"in": "pol hodiny", "out": 30}, {"in": "polhodinu", "out": 30},
                             {"in": "štvrť hodiny", "out": 15}, {"in": "štvrťhodinu", "out": 15},
                             {"in": "trištvrte hodiny", "out": 45}, {"in": "hodinu a pol", "out": 90},
                             {"in": "poldruha hodiny", "out": 90}]) %]
[% for cislo, tvary in [(1, ["jeden", "jedna", "jednotka", "jednotku"]), (2, ["dva", "dvojka", "dvojku"]),
                        (3, ["tri", "trojka", "trojku"]), (4, ["štyri", "štvorka", "štvorku"])] %]
[% for tvar in tvary + [cislo ~ ""] %]
[% set _ = ns.znamy.append({"in": "HDMI " ~ tvar, "out": "HDMI " ~ cislo}) %]
[% endfor %]
[% set _ = ns.znamy.append({"in": "HDMI" ~ cislo, "out": "HDMI " ~ cislo}) %]
[% endfor %]
[% for nazov in ["Netflix", "Disney Plus", "HBO Max", "Prime Video"] %]
[% set _ = ns.znamy.append({"in": nazov, "out": nazov}) %]
[% endfor %]
language: sk
intents:
  RedimoDomovTvZapni:
    data:
      - sentences:
          - "(zapni|zapnite|pusti|pustite) [mi|nám] [už] <redimo_domov_tv_ho>"
          - "<redimo_domov_tv_ho> (zapni|zapnite)"
  RedimoDomovTvVypni:
    data:
      - sentences:
          - "(vypni|vypnite) [mi|nám] [už] <redimo_domov_tv_ho>"
          - "<redimo_domov_tv_ho> (vypni|vypnite)"
[% if not profil.modul("hudba") %]
          - "(vypni|vypnite) to"
[% endif %]
  RedimoDomovTvVypniO:
    data:
      - sentences:
          - "(vypni|vypnite) [mi|nám] <redimo_domov_tv_ho> (o|za) {redimo_domov_tv_minuty:minuty}"
          - "(vypni|vypnite) [mi|nám] (o|za) {redimo_domov_tv_minuty:minuty} <redimo_domov_tv_ho>"
          - "(o|za) {redimo_domov_tv_minuty:minuty} [mi|nám] (vypni|vypnite) <redimo_domov_tv_ho>"
  RedimoDomovTvStis:
    data:
      - sentences:
          - "(stíš|stíšte|stlm|stlmte) [mi|nám] [trochu] [zvuk] (<redimo_domov_tv_ho>|<redimo_domov_tv_jeho>)"
          - "(zníž|znížte|uber|uberte) [trochu] (hlasitosť|zvuk) <redimo_domov_tv_jeho>"
          - "(daj|dajte) <redimo_domov_tv_ho> [trochu] (tichšie|potichšie)"
[# Modul Hudba, ktorému chýba rola, ostáva v dome nasadený aj so svojimi vetami. Preto rozhoduje profil, nie modul("hudba").
   Keď v profile je, holé vety patria jemu a televízor v izbe si nájde sám. #]
[% if not profil.modul("hudba") %]
          - "(stíš|stíšte) [to|zvuk] [trochu]"
          - "[daj|dajte] [to] [trochu] (tichšie|potichšie)"
          - "(zníž|znížte|uber|uberte) [trochu] hlasitosť"
[% endif %]
  RedimoDomovTvZosilni:
    data:
      - sentences:
          - "(zosilni|zosilnite) [mi|nám] [trochu] [zvuk] (<redimo_domov_tv_ho>|<redimo_domov_tv_jeho>)"
          - "(zvýš|zvýšte|pridaj|pridajte) [trochu] (hlasitosť|zvuk) <redimo_domov_tv_jeho>"
          - "(daj|dajte) <redimo_domov_tv_ho> [trochu] hlasnejšie"
[% if not profil.modul("hudba") %]
          - "(zosilni|zosilnite) [to|zvuk] [trochu]"
          - "[daj|dajte] [to] [trochu] hlasnejšie"
          - "(zvýš|zvýšte|pridaj|pridajte) [trochu] hlasitosť"
[% endif %]
  RedimoDomovTvHlasitost:
    data:
      - sentences:
          - "[<redimo_domov_tv_nastav>] hlasitosť <redimo_domov_tv_jeho> [na] <redimo_domov_tv_kolko>"
          - "(nastav|nastavte|daj|dajte) <redimo_domov_tv_ho> na hlasitosť <redimo_domov_tv_kolko>"
          - "(stíš|stíšte|zosilni|zosilnite) <redimo_domov_tv_ho> na <redimo_domov_tv_kolko>"
  RedimoDomovTvZastav:
    data:
      - sentences:
          - "(zastav|zastavte|pozastav|pozastavte) <redimo_domov_tv_ho>"
          - "(zastav|zastavte|pozastav|pozastavte) [to] (v|na) <redimo_domov_tv_nom>"
          - "(zastav|zastavte|pozastav|pozastavte) [ten] (film|seriál)"
[% if not profil.modul("hudba") %]
          - "(zastav|zastavte|pozastav|pozastavte) [to]"
[% endif %]
  RedimoDomovTvPokracuj:
    data:
      - sentences:
          - "(pokračuj|pokračujte) [ďalej] [v prehrávaní] (v|na) <redimo_domov_tv_nom>"
          - "(pokračuj|pokračujte) [ďalej] (vo filme|v seriáli)"
[% if not profil.modul("hudba") %]
          - "(pokračuj|pokračujte) [ďalej] [v prehrávaní]"
[% endif %]
  RedimoDomovTvZdroj:
    data:
      - sentences:
          - "(prepni|prepnite) [to] na [vstup|zdroj] {redimo_domov_tv_znamy:zdroj} [(v|na) <redimo_domov_tv_nom>]"
          - "(prepni|prepnite) <redimo_domov_tv_ho> na [vstup|zdroj] {redimo_domov_tv_znamy:zdroj}"
          - "(prepni|prepnite) <redimo_domov_tv_ho> na {redimo_domov_tv_zdroj:zdroj}"
  RedimoDomovTvStav:
    data:
      - sentences:
          - "čo [to] [teraz|práve] (beží|ide|hrá|je) [teraz|práve] (v|na) <redimo_domov_tv_nom> [teraz|práve]"
          - "čo [teraz|práve] (v|na) <redimo_domov_tv_nom> [teraz|práve] (beží|ide|hrá|je)"
expansion_rules:
  redimo_domov_tv_ho: "[ten|náš] (televízor|telku|televíziu|TV)"
  redimo_domov_tv_jeho: "(televízora|telky|televízie|TV)"
  redimo_domov_tv_nom: "(televízore|telke|televízii|TV)"
  redimo_domov_tv_nastav: "(nastav|nastavte|daj|dajte|zníž|znížte|zvýš|zvýšte|zmeň|zmeňte)"
  redimo_domov_tv_kolko: "{redimo_domov_tv_hlasitost:hlasitost}[( percent| percentá| percento| %|%)]"
lists:
  redimo_domov_tv_hlasitost:
    values: [[ ns.hlasitost | y ]]
  redimo_domov_tv_minuty:
    values: [[ ns.minuty | y ]]
  # Bez slova televízor sa prepína len na tieto názvy, iné by mohli patriť hudbe alebo svetlu.
  redimo_domov_tv_znamy:
    values: [[ ns.znamy | y ]]
  redimo_domov_tv_zdroj:
    wildcard: true
