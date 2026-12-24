[# Rozpoznaná reč píše čísla raz slovom, raz číslicou. Oboje vedie na tú istú hodnotu, aj „a pol“. #]
[% set jednotky = ["", "jeden", "dva", "tri", "štyri", "päť", "šesť", "sedem", "osem", "deväť"] %]
[% set nastoky = ["desať", "jedenásť", "dvanásť", "trinásť", "štrnásť", "pätnásť", "šestnásť", "sedemnásť", "osemnásť", "devätnásť"] %]
[% set ns = namespace(cisla=[]) %]
[% for n in range(5, 31) %]
[% set slovom = jednotky[n] if n < 10 else nastoky[n - 10] if n < 20 else ("dvadsať" if n < 30 else "tridsať") ~ jednotky[n % 10] %]
[% set _ = ns.cisla.append((slovom, n)) %]
[% set _ = ns.cisla.append((n | string, n)) %]
[% if n < 30 %]
[% set _ = ns.cisla.append((n ~ ",5", n + 0.5)) %]
[% set _ = ns.cisla.append((n ~ ".5", n + 0.5)) %]
[% endif %]
[% if n in [21, 22] %]
[% set _ = ns.cisla.append(("dvadsať" ~ ("jedna" if n == 21 else "dve"), n)) %]
[% endif %]
[% endfor %]
language: sk
intents:
  RedimoDomovKurenieNastav:
    data:
      - sentences:
          - "nastav {redimo_domov_kurenie_izba:izba} [<redimo_domov_kurenie_co>] [na] {redimo_domov_kurenie_stupne:stupne} [<redimo_domov_kurenie_st>]"
          - "nastav <redimo_domov_kurenie_co> {redimo_domov_kurenie_izba:izba} [na] {redimo_domov_kurenie_stupne:stupne} [<redimo_domov_kurenie_st>]"
          - "{redimo_domov_kurenie_izba:izba} nastav [<redimo_domov_kurenie_co>] [na] {redimo_domov_kurenie_stupne:stupne} [<redimo_domov_kurenie_st>]"
          - "nastav <redimo_domov_kurenie_co> [na] {redimo_domov_kurenie_stupne:stupne} [<redimo_domov_kurenie_st>]"
          - "(zvýš|zníž|daj) <redimo_domov_kurenie_co> [{redimo_domov_kurenie_izba:izba}] na {redimo_domov_kurenie_stupne:stupne} [<redimo_domov_kurenie_st>]"
          - "(zvýš|zníž|daj) {redimo_domov_kurenie_izba:izba} <redimo_domov_kurenie_co> na {redimo_domov_kurenie_stupne:stupne} [<redimo_domov_kurenie_st>]"
          - "[ja] (chcem|daj) {redimo_domov_kurenie_izba:izba} {redimo_domov_kurenie_stupne:stupne} <redimo_domov_kurenie_st>"
          - "{redimo_domov_kurenie_izba:izba} (chcem|daj) {redimo_domov_kurenie_stupne:stupne} <redimo_domov_kurenie_st>"
  RedimoDomovKurenieZmen:
    data:
      - sentences:
          - "je (mi|nám) [<redimo_domov_kurenie_ako>] (zima|chladno) [{redimo_domov_kurenie_izba:izba}]"
          - "je (mi|nám) {redimo_domov_kurenie_izba:izba} [<redimo_domov_kurenie_ako>] (zima|chladno)"
          - "{redimo_domov_kurenie_izba:izba} (je (mi|nám)|mi je|nám je) [<redimo_domov_kurenie_ako>] (zima|chladno)"
          - "je tu [<redimo_domov_kurenie_ako>] (zima|chladno)"
          - "{redimo_domov_kurenie_izba:izba} je [<redimo_domov_kurenie_ako>] (zima|chladno)"
          - "(zima|chladno) (mi|nám) je [{redimo_domov_kurenie_izba:izba}]"
        slots: {pocit: zima}
      - sentences:
          - "je (mi|nám) [<redimo_domov_kurenie_ako>] (teplo|horúco) [{redimo_domov_kurenie_izba:izba}]"
          - "je (mi|nám) {redimo_domov_kurenie_izba:izba} [<redimo_domov_kurenie_ako>] (teplo|horúco)"
          - "{redimo_domov_kurenie_izba:izba} (je (mi|nám)|mi je|nám je) [<redimo_domov_kurenie_ako>] (teplo|horúco)"
          - "je tu (horúco|<redimo_domov_kurenie_ako> (teplo|horúco))"
          - "{redimo_domov_kurenie_izba:izba} je (horúco|(príliš|veľmi|strašne) teplo)"
          - "(teplo|horúco) (mi|nám) je [{redimo_domov_kurenie_izba:izba}]"
        slots: {pocit: teplo}
      - sentences:
          - "[nastav|daj] {redimo_domov_kurenie_izba:izba} [nastav|daj|pridaj] o {redimo_domov_kurenie_kolko:o_kolko} <redimo_domov_kurenie_viac>"
          - "[nastav|daj] o {redimo_domov_kurenie_kolko:o_kolko} <redimo_domov_kurenie_viac> [{redimo_domov_kurenie_izba:izba}]"
          - "(zvýš|pridaj) <redimo_domov_kurenie_co> [{redimo_domov_kurenie_izba:izba}] [o {redimo_domov_kurenie_kolko:o_kolko}]"
          - "(zvýš|pridaj) {redimo_domov_kurenie_izba:izba} <redimo_domov_kurenie_co> [o {redimo_domov_kurenie_kolko:o_kolko}]"
          - "(zvýš|pridaj) {redimo_domov_kurenie_izba:izba} [o] {redimo_domov_kurenie_kolko:o_kolko}"
        slots: {smer: viac}
      - sentences:
          - "[nastav|daj] {redimo_domov_kurenie_izba:izba} [nastav|daj|uber] o {redimo_domov_kurenie_kolko:o_kolko} <redimo_domov_kurenie_menej>"
          - "[nastav|daj] o {redimo_domov_kurenie_kolko:o_kolko} <redimo_domov_kurenie_menej> [{redimo_domov_kurenie_izba:izba}]"
          - "(zníž|uber|stiahni) <redimo_domov_kurenie_co> [{redimo_domov_kurenie_izba:izba}] [o {redimo_domov_kurenie_kolko:o_kolko}]"
          - "(zníž|uber|stiahni) {redimo_domov_kurenie_izba:izba} <redimo_domov_kurenie_co> [o {redimo_domov_kurenie_kolko:o_kolko}]"
          - "(zníž|uber) {redimo_domov_kurenie_izba:izba} [o] {redimo_domov_kurenie_kolko:o_kolko}"
        slots: {smer: menej}
  RedimoDomovKurenieStupne:
    data:
      - sentences:
          - "koľko [je] [teraz] {redimo_domov_kurenie_izba:izba} [je] [teraz] stupňov"
          - "koľko [je] [teraz] stupňov [je|máme] [teraz] {redimo_domov_kurenie_izba:izba}"
          - "koľko (je tu|tu je) [teraz] stupňov"
          - "koľko stupňov (je tu|tu je|tu máme)"
          - "(aká|akú) [je|máme] [teraz] {redimo_domov_kurenie_izba:izba} [je|máme] [teraz] (teplota|teplotu)"
          - "(aká|akú) [je|máme] [teraz] (teplota|teplotu) [je|máme] [teraz] {redimo_domov_kurenie_izba:izba}"
          - "aká (je tu|tu je) teplota"
  RedimoDomovKureniePreco:
    data:
      - sentences:
          - "prečo <redimo_domov_kurenie_nehreje> [{redimo_domov_kurenie_izba:izba}]"
          - "prečo {redimo_domov_kurenie_izba:izba} <redimo_domov_kurenie_nehreje>"
          - "prečo je {redimo_domov_kurenie_izba:izba} [<redimo_domov_kurenie_ako>] (zima|chladno|teplo|horúco)"
          - "prečo je [mi|nám] [<redimo_domov_kurenie_ako>] (zima|chladno) {redimo_domov_kurenie_izba:izba}"
          - "(kúri sa|kúrime) [teraz|už|ešte] [{redimo_domov_kurenie_izba:izba}]"
      # „Prečo je tu zima“ sa pýta na izbu, kde to človek povedal. „Prečo sa nekúri“ na celý dom.
      - sentences:
          - "prečo (je (tu|mi|nám)|tu je|mi je|nám je) [<redimo_domov_kurenie_ako>] (zima|chladno)"
          - "prečo (sa tu nekúri|tu nekúri|tu nekúrime)"
          - "(kúri sa tu|kúrime tu) [teraz|už|ešte]"
        slots: {tu: ano}
expansion_rules:
  redimo_domov_kurenie_co: "(teplotu|kúrenie|teplo)"
  redimo_domov_kurenie_st: "(stupňov|stupne|stupeň|stupňa)"
  redimo_domov_kurenie_ako: "(tu|trochu|dosť|stále|veľmi|strašne|príliš|teraz|ešte|strašná|poriadna|taká|také|tak) [trochu|dosť|stále|veľmi|strašne|príliš]"
  redimo_domov_kurenie_viac: "(viac|teplejšie|vyššie)"
  redimo_domov_kurenie_menej: "(menej|chladnejšie|nižšie)"
  redimo_domov_kurenie_nehreje: "(sa nekúri|nekúri [sa|kúrenie|radiátor]|nekúrime|nehreje [kúrenie|radiátor]|nehrejú radiátory|nejde kúrenie|kúrenie (nejde|nekúri|nehreje)|radiátor nehreje|sa kúri|kúrime)"
lists:
  redimo_domov_kurenie_stupne:
    values:
[% for slovom, n in ns.cisla %]
      - {in: [[ slovom | y ]], out: [[ n ]]}
[% if n < 30 and n is integer %]
      - {in: [[ (slovom ~ " a pol") | y ]], out: [[ n + 0.5 ]]}
[% endif %]
[% endfor %]
  redimo_domov_kurenie_kolko:
    values:
      - {in: "[jeden|1] stupeň", out: 1}
      - {in: "pol stupňa", out: 0.5}
      - {in: "(jeden a pol|1 a pol) stupňa", out: 1.5}
      - {in: "(dva|2) stupne", out: 2}
      - {in: "(tri|3) stupne", out: 3}
  redimo_domov_kurenie_izba:
    values:
[% for m in profil.miestnosti %]
      - {in: [[ m.kde | slova | lower | y ]], out: [[ m.id ]]}
[% endfor %]
