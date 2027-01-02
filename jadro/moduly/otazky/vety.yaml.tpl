[# Na čo vie odpovedať iný modul, keď je zapnutý, to sa tu vynechá: na jednu vetu odpovedá vždy len jeden. Modul pamat má vety
   s voľným textom („kedy je…“, „kto má dnes…“), tie sa vynechať nedajú, preto otázku na deň posunie sem sám. #]
[% set vykanie = profil.asistentka.oslovovanie != "tykanie" %]
[% set ns = namespace(izby=[], kde=[], kratko=[], osoby=[]) %]
[% for m in profil.miestnosti %]
[% set kde = m.kde | slova | lower %]
[% set ns.kde = ns.kde + [kde] %]
[% set _ = ns.izby.append({"in": kde, "out": m.id}) %]
[% endfor %]
[# „V detskej“ povie človek častejšie než „v detskej izbe“. #]
[% for m in profil.miestnosti %]
[% set kde = m.kde | slova | lower %]
[% if kde.endswith(" izbe") and kde.split() | length > 2 and kde[:-5] not in ns.kde %]
[% set ns.kde = ns.kde + [kde[:-5]] %]
[% set _ = ns.kratko.append({"in": kde[:-5], "out": m.id}) %]
[% endif %]
[% endfor %]
[% for o in profil.osoby %]
[% set _ = ns.osoby.append({"in": o.oslovenie | slova | lower, "out": o.id}) %]
[% endfor %]
[# Zoznam izieb pre vety, ktoré na celé meno izby vybaví iný modul. Prázdny text: niet čo pridať. #]
[% set teplo_izba = "izba" if not modul("kurenie") else ("kratko" if ns.kratko else "") %]
[% set vlhko_izba = "izba" if not modul("vzduch") else ("kratko" if ns.kratko else "") %]
[% set pamat = modul("pamat") %]
language: sk
[# Vlastné vety namiesto „nepoznám žiadne zariadenie s názvom bude zajtra počasie“. #]
responses:
  errors:
[% set skuste = "Skúste" if vykanie else "Skús" %]
    no_intent: [[ ("Tomu som nerozumela. " ~ skuste ~ " napríklad: čo vieš.") | y ]]
[% for kluc in ["no_entity", "no_entity_in_area", "no_entity_in_floor", "no_area", "no_floor"] %]
    [[ kluc ]]: [[ ("Nerozumela som, alebo to v dome nepoznám. " ~ skuste ~ " napríklad: čo vieš.") | y ]]
[% endfor %]
[# Vstavaná veta by povedala „nenašlo sa žiadne zariadenie typu window“. #]
[% for co in ["no_domain", "no_device_class"] %]
[% for kde in ["", "_in_area", "_in_floor"] %]
[% for este in ["", "_exposed"] %]
    [[ co ~ kde ~ este ]]: [[ ("To v tomto dome ovládať neviem. " ~ skuste ~ " napríklad: čo vieš.") | y ]]
[% endfor %]
[% endfor %]
[% endfor %]
intents:
  RedimoDomovOtazkyTeplota:
    data:
[% if teplo_izba %]
      - sentences:
          - "(aká|akú) [je|máme] [teraz] {redimo_domov_otazky_[[ teplo_izba ]]:kde} [je|máme] [teraz] (teplota|teplotu)"
          - "(aká|akú) [je|máme] [teraz] (teplota|teplotu) [je|máme] [teraz] {redimo_domov_otazky_[[ teplo_izba ]]:kde}"
          - "koľko [je|máme] [teraz] {redimo_domov_otazky_[[ teplo_izba ]]:kde} [je] [teraz] stupňov"
          - "koľko [je] [teraz] stupňov [je|máme] [teraz] {redimo_domov_otazky_[[ teplo_izba ]]:kde}"
[% endif %]
      - sentences:
          - "ako [je|máme] [teraz] teplo [je|máme] [teraz] {redimo_domov_otazky_izba:kde}"
          - "ako [je|máme] [teraz] {redimo_domov_otazky_izba:kde} [teraz] teplo"
          - "teplota {redimo_domov_otazky_izba:kde}"
          - "teplota {redimo_domov_otazky_chladi:kde}"
          - "(povedz|povedzte) [mi|nám] [aká je] (teplota|teplotu) {redimo_domov_otazky_izba:kde}"
          - "koľko (ukazuje|má) teplomer {redimo_domov_otazky_izba:kde}"
          - "(aká|akú) [je|má] [teraz] (teplota|teplotu) [je|má] [teraz] {redimo_domov_otazky_chladi:kde}"
          - "(aká|akú) (je|má) [teraz] {redimo_domov_otazky_chladi:kde} [teraz] (teplota|teplotu)"
          - "koľko [je|má] [teraz] {redimo_domov_otazky_chladi:kde} [je|má] [teraz] [stupňov]"
          - "koľko [je] [teraz] stupňov [je|má] [teraz] {redimo_domov_otazky_chladi:kde}"
      - sentences:
          - "je [teraz|dnes] {redimo_domov_otazky_izba:kde} [teraz|dnes] [veľmi|dosť] (zima|chladno)"
        slots: {pocit: zima}
      - sentences:
          - "je [teraz|dnes] {redimo_domov_otazky_izba:kde} [teraz|dnes] [veľmi|dosť] (teplo|horúco)"
        slots: {pocit: teplo}
      - sentences:
          - "aká [je] [teraz|dnes] vonku [je] [teraz|dnes] teplota"
          - "aká [je] [teraz|dnes] teplota [je] [teraz|dnes] vonku"
          - "aká je [teraz] vonkajšia teplota"
          - "koľko [je] [teraz|dnes] vonku [je] [teraz|dnes] [stupňov]"
          - "koľko [je] [teraz|dnes] stupňov [je|máme] [teraz|dnes] vonku"
          - "ako je [teraz|dnes] vonku teplo"
          - "teplota vonku"
        slots: {kde: vonku}
      - sentences:
          - "je [teraz|dnes] vonku [teraz|dnes] [veľmi|dosť] (zima|chladno)"
          - "(mrzne|mrzne dnes) vonku"
          - "je [dnes] vonku mráz"
        slots: {kde: vonku, pocit: zima}
      - sentences:
          - "je [teraz|dnes] vonku [teraz|dnes] [veľmi|dosť] (teplo|horúco)"
        slots: {kde: vonku, pocit: teplo}
      - sentences:
          - "aká [je] [teraz] teplota [teraz]"
          - "koľko [je|máme] [teraz] stupňov [teraz]"
          - "ako je [tu] teplo"
[% if not modul("kurenie") %]
          - "aká (je tu|tu je) [teraz] teplota"
          - "koľko (je tu|tu je|tu máme) [teraz] stupňov"
          - "koľko stupňov (je tu|tu je|tu máme)"
[% endif %]
      - sentences:
          - "aká [je|máme] [teraz] teplota [je|máme] <redimo_domov_otazky_doma>"
          - "akú [máme] [teraz] <redimo_domov_otazky_doma> [máme] teplotu"
          - "koľko [je|máme] [teraz] <redimo_domov_otazky_doma> stupňov"
          - "koľko [je|máme] [teraz] stupňov [je|máme] <redimo_domov_otazky_doma>"
          - "kde je (najteplejšie|najchladnejšie)"
        slots: {kde: dom}
  RedimoDomovOtazkyVlhkost:
    data:
      - sentences:
          - "aká je [teraz|dnes] vonku [teraz|dnes] vlhkosť [vzduchu]"
          - "aká je [teraz|dnes] vlhkosť [vzduchu] vonku"
        slots: {kde: vonku}
      - sentences:
          - "koľko [je] percent vlhkosti [je|máme] {redimo_domov_otazky_izba:kde}"
          - "koľko [je|máme] {redimo_domov_otazky_izba:kde} percent vlhkosti"
[% if vlhko_izba %]
          - "aká [je|máme] [teraz] {redimo_domov_otazky_[[ vlhko_izba ]]:kde} [teraz] vlhkosť [vzduchu]"
          - "aká je [teraz] vlhkosť [vzduchu] {redimo_domov_otazky_[[ vlhko_izba ]]:kde}"
          - "je {redimo_domov_otazky_[[ vlhko_izba ]]:kde} [dnes|teraz|príliš|veľmi] (vlhko|sucho)"
[% endif %]
[% if not modul("vzduch") %]
      - sentences:
          - "aká je tu [teraz] vlhkosť [vzduchu]"
          - "aká je [teraz] vlhkosť [vzduchu]"
          - "je tu [dnes|teraz|príliš|veľmi] (vlhko|sucho)"
      - sentences:
          - "aká je [teraz] vlhkosť [vzduchu] <redimo_domov_otazky_doma>"
        slots: {kde: dom}
[% endif %]
  RedimoDomovOtazkyOtvorene:
    data:
      - sentences:
          - "(je|sú) [teraz|ešte|už] [nejaké|všetky] {redimo_domov_otazky_otvor:co} [{redimo_domov_otazky_izba:kde}|<redimo_domov_otazky_niekde>] [ešte|už] [všetky] <redimo_domov_otazky_stav>"
          - "(je|sú) [teraz|ešte|už] [{redimo_domov_otazky_izba:kde}|<redimo_domov_otazky_niekde>] [ešte|už] <redimo_domov_otazky_stav> [nejaké|všetky] {redimo_domov_otazky_otvor:co}"
          - "(je|sú) [teraz|ešte|už] <redimo_domov_otazky_stav> [nejaké|všetky] {redimo_domov_otazky_otvor:co} ({redimo_domov_otazky_izba:kde}|<redimo_domov_otazky_niekde>)"
          - "(je|sú) [ešte|už] ({redimo_domov_otazky_izba:kde}|<redimo_domov_otazky_niekde>) [nejaké|všetky] {redimo_domov_otazky_otvor:co} <redimo_domov_otazky_stav>"
          - "(ktoré|aké|kde) (je|sú) [ešte|teraz] <redimo_domov_otazky_stav> {redimo_domov_otazky_otvor:co}"
          - "(ktoré|aké) {redimo_domov_otazky_otvor:co} (je|sú|ostalo|ostali|zostalo|zostali) [ešte|teraz] <redimo_domov_otazky_stav>"
          - "(mám|máme) [ešte|teraz] [{redimo_domov_otazky_izba:kde}|<redimo_domov_otazky_niekde>] <redimo_domov_otazky_stav> [nejaké|všetky] {redimo_domov_otazky_otvor:co}"
          - "(mám|máme) [ešte|teraz] <redimo_domov_otazky_stav> [nejaké|všetky] {redimo_domov_otazky_otvor:co} ({redimo_domov_otazky_izba:kde}|<redimo_domov_otazky_niekde>)"
          - "(ostalo|ostali|zostalo|zostali) [niekde] <redimo_domov_otazky_stav> [nejaké] {redimo_domov_otazky_otvor:co}"
      - sentences:
          - "čo [všetko] [je|ostalo|zostalo|máme|mám] [teraz|ešte] [<redimo_domov_otazky_niekde>] [ešte] (otvorené|nezatvorené|pootvárané)"
          - "čo [všetko] (je|ostalo|zostalo|máme|mám) [teraz|ešte] otvorené <redimo_domov_otazky_niekde>"
          - "(je|ostalo|zostalo|máme) [ešte] [<redimo_domov_otazky_niekde>] niečo otvorené [<redimo_domov_otazky_niekde>]"
          - "je [už] [<redimo_domov_otazky_niekde>] (všetko|dom|byt) [<redimo_domov_otazky_niekde>] (zatvorené|zavreté|pozatvárané|zatvorený|zavretý)"
          - "(máme|mám) [už] všetko (zatvorené|zavreté|pozatvárané)"
        slots: {co: vsetko}
      - sentences:
          - "(je|máme|mám) [teraz|ešte|už] [doma] (zamknuté|odomknuté)"
          - "je [teraz|ešte|už] (dom|byt|vchod|zámok) (zamknutý|odomknutý)"
          - "je [teraz|ešte|už] (zamknutý|odomknutý) (dom|byt|vchod|zámok)"
          - "(sú|máme|mám) [teraz|ešte|už] [vchodové] dvere (zamknuté|odomknuté)"
          - "(sú|máme|mám) [teraz|ešte|už] (zamknuté|odomknuté) [vchodové] dvere"
          - "(zamkol|zamkla|zamkli) (som|sme) [dom|byt|dvere|vchod]"
        slots: {co: zamok}
      - sentences:
          - "(je|sú) [teraz|ešte|už] <redimo_domov_otazky_stav_brany> {redimo_domov_otazky_brana:co}"
          - "(je|sú) [teraz|ešte|už] {redimo_domov_otazky_brana:co} [ešte|už] <redimo_domov_otazky_stav_brany>"
          - "(máme|mám) [ešte|už] <redimo_domov_otazky_stav_brany> {redimo_domov_otazky_brana:co}"
          - "(zatvoril|zatvorila|zatvorili|zavrel|zavrela|zavreli) (som|sme) {redimo_domov_otazky_brana:co}"
  RedimoDomovOtazkyPocasie:
    data:
      - sentences:
          - "aké [je|máme] [teraz|dnes] [vonku] počasie [je] [teraz|dnes] [vonku]"
          - "(aké|ako) je [teraz|dnes] vonku"
          - "ako [to] [dnes] (vyzerá|je) [dnes] vonku"
          - "(povedz|povedzte) [mi|nám] [aké je] počasie"
          - "počasie"
        slots: {den: teraz}
      - sentences:
          - "aké (bude|má byť) [vonku] {redimo_domov_otazky_den:den} [vonku] počasie"
          - "aké (bude|má byť) [vonku] počasie {redimo_domov_otazky_den:den} [vonku]"
          - "aké počasie [nás] (bude|má byť|čaká) {redimo_domov_otazky_den:den}"
          - "aké počasie (nás|ma) {redimo_domov_otazky_den:den} čaká"
          - "aké je počasie na {redimo_domov_otazky_na_den:den}"
          - "ako bude [vonku] {redimo_domov_otazky_den:den} [vonku]"
          - "počasie [na] ({redimo_domov_otazky_na_den:den}|{redimo_domov_otazky_den:den})"
          - "(aká je|povedz [mi|nám]|aká bude) predpoveď [počasia] [na] ({redimo_domov_otazky_na_den:den}|{redimo_domov_otazky_den:den})"
          - "(aká|koľko) (bude|má byť) {redimo_domov_otazky_den:den} [vonku] (teplota|stupňov)"
          - "ako [bude] {redimo_domov_otazky_den:den} [bude] teplo"
          - "bude {redimo_domov_otazky_den:den} [vonku] (teplo|zima|pekne|slnečno|škaredo)"
      - sentences:
          - "aké (bude|má byť) [vonku] počasie"
          - "(aká je|povedz [mi|nám]|čo hovorí|čo vraví) predpoveď [počasia]"
        slots: {den: dnes}
      - sentences:
          - "(bude|má) [vonku] {redimo_domov_otazky_den:den} [vonku] <redimo_domov_otazky_prsat>"
          - "(bude|má) [vonku] <redimo_domov_otazky_prsat> [vonku] {redimo_domov_otazky_den:den}"
          - "{redimo_domov_otazky_den:den} (bude|má) <redimo_domov_otazky_prsat>"
          - "(čaká nás|príde|hlásia|bude) {redimo_domov_otazky_den:den} (dážď|sneh)"
        slots: {co: dazd}
      - sentences:
          - "(bude|má) [vonku] <redimo_domov_otazky_prsat>"
          - "(prší|sneží|leje) [teraz|dnes|vonku|ešte] [vonku]"
          - "(čaká nás|príde|hlásia) dážď"
        slots: {co: dazd, den: teraz}
      - sentences:
          - "<redimo_domov_otazky_mam> [si] [so sebou] <redimo_domov_otazky_vziat> [si] {redimo_domov_otazky_den:den} [so sebou] dáždnik"
          - "<redimo_domov_otazky_mam> [si] {redimo_domov_otazky_den:den} [so sebou] <redimo_domov_otazky_vziat> [so sebou] dáždnik"
          - "(budem|budeme|potrebujem|potrebujeme|treba) {redimo_domov_otazky_den:den} [potrebovať] dáždnik"
          - "(budem|budeme|potrebujem|potrebujeme|treba) [potrebovať] dáždnik {redimo_domov_otazky_den:den}"
        slots: {co: dazdnik}
      - sentences:
          - "<redimo_domov_otazky_mam> [si] [so sebou] <redimo_domov_otazky_vziat> [si] [so sebou] dáždnik"
          - "(budem|budeme|potrebujem|potrebujeme|treba) [potrebovať] dáždnik"
          - "(vezmem|zoberiem|beriem) si dáždnik"
        slots: {co: dazdnik, den: dnes}
  RedimoDomovOtazkyKalendar:
    data:
      - sentences:
          - "čo (mám|máme|je|bude) {redimo_domov_otazky_den:den} [ešte] <redimo_domov_otazky_v_plane>"
          - "čo (mám|máme|je) [ešte] <redimo_domov_otazky_v_plane> [na] ({redimo_domov_otazky_den:den}|{redimo_domov_otazky_na_den:den})"
          - "(mám|máme|je) {redimo_domov_otazky_den:den} niečo <redimo_domov_otazky_v_plane>"
          - "(aký|akú) (mám|máme) {redimo_domov_otazky_den:den} program"
          - "aké (mám|máme|sú) {redimo_domov_otazky_den:den} (plány|udalosti|akcie|stretnutia)"
          - "aké (plány|udalosti|akcie|stretnutia) (mám|máme|sú) {redimo_domov_otazky_den:den}"
          - "aký (je|máme|mám) program na {redimo_domov_otazky_na_den:den}"
[% if not hlas.rozhovor %]
          - "čo (ma|nás) {redimo_domov_otazky_den:den} čaká"
          - "čo (ma|nás) čaká {redimo_domov_otazky_den:den}"
[% endif %]
      - sentences:
          - "čo (mám|máme|je) [ešte] <redimo_domov_otazky_v_plane>"
          - "(prečítaj|prečítajte|povedz|povedzte) [mi|nám] kalendár"
        slots: {den: dnes}
      - sentences:
          - "aká je [naša|moja] (najbližšia|ďalšia|najbližšia ďalšia) udalosť [v kalendári]"
          - "čo (mám|máme|je) (najbližšie|ako ďalšie|ďalšie) (v kalendári|v pláne|naplánované)"
          - "(kedy mám|na kedy mám|na kedy máme) [najbližšiu|ďalšiu] udalosť [v kalendári]"
          - "kedy mám niečo (v kalendári|naplánované)"
[% if not pamat %]
          - "kedy (máme|je|bude) [najbližšia|najbližšiu|ďalšia|ďalšiu] udalosť [v kalendári]"
          - "kedy máme niečo (v kalendári|naplánované)"
[% endif %]
        slots: {den: najblizsie}
  RedimoDomovOtazkyCas:
    data:
      - sentences:
          - "[a] koľko [už|teraz] (je|máme) [už|teraz|práve] hodín [teraz]"
          - "[a] (aký|koľký) je [teraz] čas"
          - "povedz [mi] [presný|aktuálny] čas"
  RedimoDomovOtazkyDatum:
    data:
      - sentences:
          - "[a] (aký|ktorý) [dnes] (je|máme) [dnes] (deň|dátum) [dnes]"
          - "[a] (aký|ktorý) (deň|dátum) [dnes] (je|máme) [dnes]"
          - "[a] (koľkého|ktorého) [dnes] (je|máme) [dnes]"
        slots: {den: dnes}
      - sentences:
          - "[a] (aký|ktorý) (je|bude|máme) zajtra (deň|dátum)"
          - "[a] (aký|ktorý) (deň|dátum) (je|bude|máme) zajtra"
          - "[a] (koľkého|ktorého) (je|bude|máme) zajtra"
        slots: {den: zajtra}
  RedimoDomovOtazkyMeniny:
    data:
      - sentences:
          - "kto {redimo_domov_otazky_den:den} (má|slávi|oslavuje) [svoje] meniny"
          - "kto (slávi|oslavuje) [svoje] (<redimo_domov_otazky_datum> meniny|meniny <redimo_domov_otazky_datum>)"
          - "(aké|čie) sú (<redimo_domov_otazky_datum> meniny|meniny <redimo_domov_otazky_datum>)"
          - "(aké|čie) meniny sú <redimo_domov_otazky_datum>"
          - "aké meno je <redimo_domov_otazky_datum> v kalendári"
[% if not pamat %]
          - "(kto|komu|čo) má (<redimo_domov_otazky_datum> meniny|meniny <redimo_domov_otazky_datum>)"
          - "aké (máme|má kto) <redimo_domov_otazky_datum> meniny"
[% endif %]
      - sentences:
          - "kto (má|slávi|oslavuje) meniny"
          - "(aké|čie) sú meniny"
        slots: {den: dnes}
      - sentences:
          - "kedy (má|majú|slávi|oslavuje) [svoje] meniny {redimo_domov_otazky_text:meno}"
          - "kedy (slávi|oslavuje) {redimo_domov_otazky_text:meno} meniny"
[% if not pamat %]
          - "kedy (má|majú) {redimo_domov_otazky_text:meno} meniny"
[% endif %]
  RedimoDomovOtazkySlnko:
    data:
      - sentences:
          - "(kedy|o koľkej) [{redimo_domov_otazky_dnes:den}] (vychádza|vyjde|vychodí) [{redimo_domov_otazky_dnes:den}] slnko [{redimo_domov_otazky_dnes:den}]"
          - "(kedy|o koľkej) slnko [{redimo_domov_otazky_dnes:den}] (vychádza|vyjde) [{redimo_domov_otazky_dnes:den}]"
          - "(kedy|o koľkej) sa [{redimo_domov_otazky_dnes:den}] (rozvidnieva|rozvidnie|rozodnie|brieždi)"
          - "o koľkej je [{redimo_domov_otazky_dnes:den}] východ slnka [{redimo_domov_otazky_dnes:den}]"
[% if not pamat %]
          - "kedy (je|bude) [{redimo_domov_otazky_dnes:den}] východ slnka [{redimo_domov_otazky_dnes:den}]"
[% endif %]
        slots: {co: vychod}
      - sentences:
          - "(kedy|o koľkej) [{redimo_domov_otazky_dnes:den}] (zapadá|zapadne|zachádza|zájde) [{redimo_domov_otazky_dnes:den}] slnko [{redimo_domov_otazky_dnes:den}]"
          - "(kedy|o koľkej) slnko [{redimo_domov_otazky_dnes:den}] (zapadá|zapadne|zájde) [{redimo_domov_otazky_dnes:den}]"
          - "(kedy|o koľkej) sa [{redimo_domov_otazky_dnes:den}] (stmieva|zotmie|stmie)"
          - "o koľkej je [{redimo_domov_otazky_dnes:den}] západ slnka [{redimo_domov_otazky_dnes:den}]"
[% if not pamat %]
          - "kedy (je|bude) [{redimo_domov_otazky_dnes:den}] západ slnka [{redimo_domov_otazky_dnes:den}]"
[% endif %]
        slots: {co: zapad}
  RedimoDomovOtazkySviatok:
    data:
      - sentences:
          - "je <redimo_domov_otazky_datum> [nejaký] [štátny|cirkevný] sviatok"
          - "aký je <redimo_domov_otazky_datum> [štátny|cirkevný] sviatok"
          - "aký [štátny|cirkevný] sviatok (je|máme) <redimo_domov_otazky_datum>"
          - "(máme|bude) <redimo_domov_otazky_datum> [nejaký] [štátny] sviatok"
      - sentences:
          - "(je|máme) [nejaký] [štátny] sviatok"
        slots: {den: dnes}
      - sentences:
          - "aký (je|máme|bude) (najbližší|ďalší) [štátny] sviatok"
          - "(ktorý|aký) [štátny] sviatok (je|máme|bude|nás čaká) (najbližšie|najbližší|najskôr|ako ďalší)"
[% if not pamat %]
          - "kedy (je|máme|bude) [najbližší|ďalší] [štátny] sviatok"
[% endif %]
        slots: {den: najblizsie}
  RedimoDomovOtazkyDoma:
    data:
      - sentences:
          - "kto [všetko] je [teraz|ešte|už|všetko] (doma|v dome|v byte)"
          - "kto [všetko] [teraz|ešte|už] je (doma|v dome|v byte)"
          - "je [teraz|ešte|už] niekto [iný] [z nás] [teraz|ešte|už] doma"
          - "je [teraz|ešte|už] doma [teraz|ešte|už] niekto [iný|z nás]"
          - "(sú|sme) [už] všetci doma"
          - "(sú|sme) [už] doma všetci"
          - "kto nie je doma"
      - sentences:
          - "je [teraz|ešte|už] {redimo_domov_otazky_osoba:kto} [teraz|ešte|už] doma"
          - "je [teraz|ešte|už] doma [teraz|ešte|už] {redimo_domov_otazky_osoba:kto}"
          - "(prišiel|prišla|vrátil sa|vrátila sa) [už] {redimo_domov_otazky_osoba:kto} [už] [domov]"
          - "{redimo_domov_otazky_osoba:kto} je [už|ešte] doma"
  RedimoDomovOtazkyBaterie:
    data:
      - sentences:
          - "(ktoré|aké|ktorá|aká) (batérie|batéria) (sú|je) [už|takmer|skoro] <redimo_domov_otazky_slaba>"
          - "(je|sú|máme|mám) [doma|v dome] [niekde] [nejaká|nejaké|nejakú] <redimo_domov_otazky_slaba> (batéria|batérie|batériu)"
          - "(čo|ktoré zariadenie|ktorý snímač) má [už|takmer|skoro] <redimo_domov_otazky_slaba> (batériu|batérie)"
          - "má niečo <redimo_domov_otazky_slaba> (batériu|batérie)"
          - "(ktoré|aké|kde) (batérie|batériu) (treba|mám|máme) [už] vymeniť"
          - "[kde|kedy] (treba|mám|máme) [už] [niekde] vymeniť [nejaké|nejakú] (batérie|batériu)"
          - "sú [všetky] batérie [ešte] (v poriadku|dobré)"
          - "(v akom stave|ako na tom|ako) sú [na tom] batérie"
          - "aký je stav batérií"
      - sentences:
          - "koľko [percent] (má|ukazuje|je|zostáva|ostáva) (batéria|batérii|v batérii) [v|vo|na|od] {redimo_domov_otazky_text:meno}"
          - "koľko [percent] batérie (má|zostáva|ostáva) [v|vo|na] {redimo_domov_otazky_text:meno}"
          - "na koľko [percent] je nabitá batéria [v|vo|na|od] {redimo_domov_otazky_text:meno}"
          - "aký je stav batérie [v|vo|na|od] {redimo_domov_otazky_text:meno}"
          - "aká je batéria [v|vo|na|od] {redimo_domov_otazky_text:meno}"
  RedimoDomovOtazkyNebezpecenstvo:
    data:
      - sentences:
          - "(uniká|uteká|tečie|preteká|vyteká) [nám|mi] [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}] voda [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}]"
          - "je [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}] [vyliata|vytečená|nejaká] voda [na (podlahe|zemi)] [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}]"
          - "je na (podlahe|zemi) [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}] voda [{redimo_domov_otazky_izba:kde}]"
          - "je [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}] (vytopené|mokrá podlaha) [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}]"
        slots: {co: voda}
      - sentences:
          - "(je|hlási niekto|hlásia snímače) [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}] (dym|požiar) [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}]"
          - "horí (<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde})"
        slots: {co: dym}
      - sentences:
          - "(uniká|je) [nám|mi] [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}] plyn [<redimo_domov_otazky_niekde>|{redimo_domov_otazky_izba:kde}]"
        slots: {co: plyn}
[% if not modul("dohlad") %]
  RedimoDomovOtazkyPoriadok:
    data:
      - sentences:
          - "[a] je [teraz] [u nás] [doma] všetko [doma] v poriadku"
          - "[a] je [doma] všetko (ok|okej)"
          - "[a] je [u nás] doma [všetko] v poriadku"
          - "[a] je v dome [všetko] v poriadku"
          - "[a] je všetko v poriadku (doma|v dome)"
          - "skontroluj [mi] [celý] (dom|byt|domácnosť)"
          - "(je|deje sa) [doma|v dome] niečo (zlé|zle)"
[% endif %]
  RedimoDomovOtazkyKtoSi:
    data:
      - sentences:
[% if not modul("hlas") %]
          - "[a] kto [to] [vlastne] si [ty|vlastne]"
          - "[a] ako sa [vlastne] (voláš|voláte)"
          - "aké (je tvoje|máš) meno"
          - "ako ťa (mám|máme) (volať|oslovovať|osloviť)"
[% endif %]
          - "[a] čo [vlastne] si [ty] [zač]"
          - "(predstav|predstavte) sa [mi|nám]"
          - "(kto|s kým) (to hovorí|hovorí)"
  RedimoDomovOtazkyCoVies:
    data:
[% for tema, tvary in [("svetla", "so svetlami|o svetlách"), ("kurenie", "s kúrením|o kúrení"),
                       ("hudba", "s hudbou|o hudbe"), ("hlas", "s hlasom|o hlase"),
                       ("ochrana", "so zámkami|s alarmom|s bránou|so zabezpečením")] %]
      - sentences:
          - "čo [všetko] (vieš|dokážeš|viete|dokážete) ([[ tvary | safe ]]) [robiť|urobiť]"
        slots: {tema: [[ tema ]]}
[% endfor %]
      - sentences:
          - "[a] čo [všetko] [ešte|ty] (vieš|dokážeš|zvládneš|umieš|viete|dokážete) [všetko|ešte] [robiť|urobiť|spraviť]"
          - "(povedz|povedzte) [mi|nám] čo [všetko] (vieš|dokážeš|viete)"
          - "ako (ťa|vás) (mám|máme|môžem) [správne] (používať|ovládať)"
          - "ako sa (používaš|ovládaš)"
          - "ako funguješ"
          - "s čím [mi|nám] (vieš|dokážeš|viete) (pomôcť|pomáhať)"
          - "na čo sa ťa (mám|máme|môžem|môžeme) (pýtať|opýtať|spýtať)"
          - "čo ti (mám|máme|môžem|môžeme) (povedať|hovoriť)"
          - "aké [hlasové] povely (poznáš|vieš)"
          - "nápoveda"
  RedimoDomovOtazkyNudza:
    data:
      - sentences: [[ tiesen | list | y ]]
  RedimoDomovOtazkyDakujem:
    data:
      - sentences:
          - "[veľmi|veľká|dobre|super] (ďakujem|ďakujeme|vďaka|dík|díky) [ti|vám] [veľmi] [pekne|krásne|za pomoc]"
          - "(ďakujem|ďakujeme) [ti|vám] {redimo_domov_otazky_meno_domu}"
[% if not hlas.rozhovor %]
  # S účtom AI patrí pozdrav rozhovoru. Bez neho by dom na „ahoj“ povedal, že nerozumie.
  RedimoDomovOtazkyPozdrav:
    data:
      - sentences:
          - "(ahoj|ahojte|čau|čauko|servus|nazdar) [{redimo_domov_otazky_meno_domu}]"
        slots: {pozdrav: Ahoj}
      - sentences:
          - "dobrý deň [{redimo_domov_otazky_meno_domu}]"
        slots: {pozdrav: Dobrý deň}
      - sentences:
          - "dobrý večer [{redimo_domov_otazky_meno_domu}]"
        slots: {pozdrav: Dobrý večer}
[% if not modul("rano_vecer") %]
      - sentences:
          - "dobré ráno [{redimo_domov_otazky_meno_domu}]"
        slots: {pozdrav: Dobré ráno}
[% endif %]
[% endif %]
expansion_rules:
  redimo_domov_otazky_doma: "(doma|v dome|v byte|u nás)"
  redimo_domov_otazky_niekde: "(niekde|doma|v dome|v byte|všade)"
  redimo_domov_otazky_stav: "(zatvorené|zavreté|otvorené|pozatvárané|pootvárané|nezatvorené)"
  redimo_domov_otazky_stav_brany: "(zatvorená|zavretá|otvorená|zatvorené|zavreté|otvorené|zatvorenú|zavretú|otvorenú|zamknutá)"
  redimo_domov_otazky_prsat: "(pršať|liať|snežiť|dážď)"
  redimo_domov_otazky_mam: "(mám|máme|musím|musíme|treba|mal by som|mala by som)"
  redimo_domov_otazky_vziat: "(vziať|zobrať|brať|nosiť)"
  redimo_domov_otazky_v_plane: "(v kalendári|v pláne|naplánované|v programe)"
  redimo_domov_otazky_slaba: "(slabé|slabá|slabú|vybité|vybitá|vybitú|na výmenu)"
  redimo_domov_otazky_datum: "({redimo_domov_otazky_den:den}|{redimo_domov_otazky_den_mesiaca:den_mesiaca} {redimo_domov_otazky_mesiac:mesiac})"
lists:
  redimo_domov_otazky_text:
    wildcard: true
  redimo_domov_otazky_izba:
    values: [[ (ns.izby + ns.kratko) | y ]]
[% if "kratko" in [teplo_izba, vlhko_izba] %]
  redimo_domov_otazky_kratko:
    values: [[ ns.kratko | y ]]
[% endif %]
  redimo_domov_otazky_osoba:
    values: [[ ns.osoby | y ]]
  redimo_domov_otazky_meno_domu:
    values: [[ [profil.asistentka.meno | slova | lower] | y ]]
  redimo_domov_otazky_chladi:
    values:
      - {in: "(v mrazničke|v mrazáku|v mraziaku|mraznička|mrazák)", out: mraznicka}
      - {in: "(v chladničke|v ľadničke|chladnička|ľadnička)", out: chladnicka}
  redimo_domov_otazky_otvor:
    values:
      - {in: "(okno|okná)", out: okno}
      - {in: "[balkónové] dvere", out: dvere}
      - {in: "(vchodové dvere|dvere na vchode|vchod)", out: vchod}
  redimo_domov_otazky_brana:
    values:
      - {in: "(garáž|garážová brána|garážové dvere|garážové vráta|garážovú bránu)", out: garaz}
      - {in: "(brána|bránu|bránka|bránku|vráta)", out: brana}
  redimo_domov_otazky_dnes:
    values:
      - {in: "dnes", out: dnes}
      - {in: "zajtra", out: zajtra}
      - {in: "pozajtra", out: pozajtra}
  redimo_domov_otazky_den:
    values:
      - {in: "(dnes|dneska)", out: dnes}
      - {in: "zajtra", out: zajtra}
      - {in: "pozajtra", out: pozajtra}
      - {in: "(cez víkend|cez tento víkend|tento víkend)", out: vikend}
      - {in: "v pondelok", out: pondelok}
      - {in: "v utorok", out: utorok}
      - {in: "v stredu", out: streda}
      - {in: "vo štvrtok", out: stvrtok}
      - {in: "v piatok", out: piatok}
      - {in: "v sobotu", out: sobota}
      - {in: "v nedeľu", out: nedela}
  redimo_domov_otazky_na_den:
    values:
      - {in: "(dnešok|dnešný deň)", out: dnes}
      - {in: "(zajtrajšok|zajtrajší deň)", out: zajtra}
      - {in: "[tento] víkend", out: vikend}
      - {in: "pondelok", out: pondelok}
      - {in: "utorok", out: utorok}
      - {in: "stredu", out: streda}
      - {in: "štvrtok", out: stvrtok}
      - {in: "piatok", out: piatok}
      - {in: "sobotu", out: sobota}
      - {in: "nedeľu", out: nedela}
  redimo_domov_otazky_den_mesiaca:
    values:
[% set dna = ["prvého", "druhého", "tretieho", "štvrtého", "piateho", "šiesteho", "siedmeho", "ôsmeho", "deviateho", "desiateho",
              "jedenásteho", "dvanásteho", "trinásteho", "štrnásteho", "pätnásteho", "šestnásteho", "sedemnásteho",
              "osemnásteho", "devätnásteho", "dvadsiateho"] %]
[% for d in range(1, 32) %]
[% set slovom = dna[d - 1] if d <= 20 else ("tridsiateho" if d == 30 else ("tridsiateho " if d > 30 else "dvadsiateho ") ~ dna[d % 10 - 1]) %]
      - {in: [[ slovom | y ]], out: [[ d ]]}
      - {in: "[[ d ]][.]", out: [[ d ]]}
[% endfor %]
  redimo_domov_otazky_mesiac:
    values:
[% for m in ["januára", "februára", "marca", "apríla", "mája", "júna", "júla", "augusta", "septembra", "októbra", "novembra", "decembra"] %]
      - {in: [[ m | y ]], out: [[ loop.index ]]}
[% endfor %]
