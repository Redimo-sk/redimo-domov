[% set cisticky = roly("vzduch.cisticky") %]
[% set ns = namespace(fuka=[]) %]
[% for m in profil.miestnosti if m.oblast_ha and rola("vzduch.ventilator_" ~ m.id) %]
[% set ns.fuka = ns.fuka + [m] %]
[% endfor %]
language: sk
intents:
  RedimoDomovVzduchStav:
    data:
      - sentences:
          - "aký je [teraz] vonku vzduch"
          - "aký je vzduch vonku"
        slots: {izba: vonku}
      - sentences:
          - "aký (je|máme) [teraz] tu [teraz] vzduch"
          - "aký [teraz] (je|máme) vzduch tu"
          - "(je|máme) tu [dnes|teraz|príliš|veľmi|nejaký] (dobrý|čerstvý|zlý|vydýchaný|vlhký|suchý) vzduch"
          - "je tu [dnes|teraz|príliš|veľmi|nejako] (vlhko|sucho|dusno|vydýchané)"
          - "aká (je|máme) [teraz] tu [teraz] vlhkosť [vzduchu]"
          - "(mám|máme) tu [teraz] vyvetrať"
          - "treba tu [teraz] vyvetrať"
        slots: {tu: ano}
      - sentences:
          - "aký (je|máme) [teraz] vzduch [v dome|doma]"
          - "aký [teraz] (je|máme) [v dome|doma] vzduch"
          - "aká je [teraz] vlhkosť [vzduchu] [v dome|doma]"
          - "[ne]treba [teraz] vyvetrať"
          - "(mám|máme) [teraz] vyvetrať"
      - sentences:
          - "aký (je|máme) [teraz] {redimo_domov_vzduch_izba:izba} [teraz] vzduch"
          - "aký (je|máme) [teraz] vzduch {redimo_domov_vzduch_izba:izba}"
          - "aká je [teraz] {redimo_domov_vzduch_izba:izba} [teraz] vlhkosť [vzduchu]"
          - "aká je [teraz] vlhkosť [vzduchu] {redimo_domov_vzduch_izba:izba}"
          - "je {redimo_domov_vzduch_izba:izba} [dnes|teraz|príliš|veľmi|nejako] (vlhko|sucho|dusno|vydýchané)"
          - "treba {redimo_domov_vzduch_izba:izba} [teraz] vyvetrať"
          - "(mám|máme) {redimo_domov_vzduch_izba:izba} [teraz] vyvetrať"
[% if ns.fuka %]
  RedimoDomovVzduchOdsavanie:
    data:
      - sentences:
          - "(zapni|zapnite|pusti|pustite|spusti|spustite) odsávanie [{redimo_domov_vzduch_izba:izba}]"
          - "(zapni|zapnite|pusti|pustite|spusti|spustite) {redimo_domov_vzduch_izba:izba} odsávanie"
          - "(odsávaj|odsávajte|odsaj|odsajte) [vlhkosť|vzduch] [{redimo_domov_vzduch_izba:izba}]"
          - "(zapni|zapnite|pusti|pustite|spusti|spustite) ventilátor {redimo_domov_vzduch_fuka:izba}"
          - "(zapni|zapnite|pusti|pustite|spusti|spustite) {redimo_domov_vzduch_fuka:izba} ventilátor"
        slots: {zapnut: ano}
      - sentences:
          - "(vypni|vypnite|zastav|zastavte) odsávanie [{redimo_domov_vzduch_izba:izba}]"
          - "(vypni|vypnite|zastav|zastavte) {redimo_domov_vzduch_izba:izba} odsávanie"
          - "(neodsávaj|neodsávajte) [vlhkosť|vzduch] [{redimo_domov_vzduch_izba:izba}]"
          - "(vypni|vypnite|zastav|zastavte) ventilátor {redimo_domov_vzduch_fuka:izba}"
          - "(vypni|vypnite|zastav|zastavte) {redimo_domov_vzduch_fuka:izba} ventilátor"
        slots: {zapnut: nie}
[% endif %]
[% if cisticky %]
  RedimoDomovVzduchCisticka:
    data:
      - sentences:
          - "(zapni|zapnite|pusti|pustite|spusti|spustite) čističku [vzduchu] [{redimo_domov_vzduch_izba:izba}]"
          - "(čisti|čistite) vzduch [{redimo_domov_vzduch_izba:izba}]"
        slots: {povel: zapni}
      - sentences:
          - "(vypni|vypnite|zastav|zastavte) čističku [vzduchu] [{redimo_domov_vzduch_izba:izba}]"
          - "(nečisti|nečistite) vzduch [{redimo_domov_vzduch_izba:izba}]"
        slots: {povel: vypni}
      - sentences:
          - "[daj|dajte|pusti|pustite|zapni|zapnite] (čistička|čističku) [vzduchu] [{redimo_domov_vzduch_izba:izba}] (naplno|na maximum|na (plný|najvyšší) výkon)"
        slots: {povel: naplno}
      - sentences:
          - "(stíš|stíšte|utíš|utíšte) čističku [vzduchu] [{redimo_domov_vzduch_izba:izba}]"
          - "[daj|dajte|pusti|pustite|zapni|zapnite] (čistička|čističku) [vzduchu] [{redimo_domov_vzduch_izba:izba}] (potichu|na minimum|na (tichý|nočný) režim)"
        slots: {povel: ticho}
[% endif %]
  RedimoDomovVzduchSam:
    data:
      - sentences:
          - "(pripomínaj|pripomínajte) [mi|nám] (vetranie|vyvetranie|vyvetrať)"
        slots: {co: vetranie, zapnut: ano}
      - sentences:
          - "(nepripomínaj|nepripomínajte) [mi|nám] (vetranie|vyvetranie|vyvetrať)"
        slots: {co: vetranie, zapnut: nie}
[% if ns.fuka %]
      - sentences:
          - "(zapínaj|zapínajte|púšťaj|púšťajte) (ventilátor|odsávanie) [sám|sama|samo] [podľa vlhkosti]"
        slots: {co: ventilator, zapnut: ano}
      - sentences:
          - "(nezapínaj|nezapínajte|nepúšťaj|nepúšťajte) (ventilátor|odsávanie) [sám|sama|samo] [podľa vlhkosti]"
        slots: {co: ventilator, zapnut: nie}
[% endif %]
[% if cisticky %]
      - sentences:
          - "(riaď|riaďte|nastavuj|nastavujte) čističku [vzduchu] [sám|sama]"
        slots: {co: cisticka, zapnut: ano}
      - sentences:
          - "(neriaď|neriaďte|nenastavuj|nenastavujte) čističku [vzduchu] [sám|sama]"
        slots: {co: cisticka, zapnut: nie}
[% endif %]
lists:
  redimo_domov_vzduch_izba:
    values:
[% for m in profil.miestnosti %]
      - {in: [[ m.kde | slova | lower | y ]], out: [[ m.id ]]}
[% endfor %]
[% if ns.fuka %]
  redimo_domov_vzduch_fuka:
    values:
[% for m in ns.fuka %]
      - {in: [[ m.kde | slova | lower | y ]], out: [[ m.id ]]}
[% endfor %]
[% endif %]
