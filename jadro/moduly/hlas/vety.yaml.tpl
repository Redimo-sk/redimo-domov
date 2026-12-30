language: sk
expansion_rules:
  redimo_domov_hlas_chcem: "[chcem|chceme|nechaj|nechajte|nastav|nastavte|vyber|vyberám|vyberáme|beriem|berieme|dobre] [si] [ten]"
  redimo_domov_kto: "(človek|žena|robot|stroj|počítač|umelá inteligencia)"
  redimo_domov_nove: "[to|tú|ten|tie|tá] [všetky] (nové|novú|nový|nová) {redimo_domov_nove_ktore:ktore}"
intents:
  RedimoDomovHlasKtoSom:
    data:
      - sentences:
          - "[a] [ty] si [ty] [naozaj|skutočne|vôbec] [skutočný|skutočná|živý|živá|ozajstný|ozajstná] <redimo_domov_kto> [(alebo|či) <redimo_domov_kto>]"
          - "[a] kto [vlastne] (si|ste) [ty|vy]"
          - "[a] s kým [to] (sa [to] rozprávam|hovorím) [to]"
          - "[a] (hovorím|rozprávam sa) [to] s (človekom|robotom|strojom|počítačom|umelou inteligenciou)"
  # Na meno a na to, na čo jednotka naozaj počúva, odpovedá integrácia redimo_domov. V intent_script to nie je.
  RedimoDomovHlasAkoSaVolas:
    data:
      - sentences:
          - "[a] ako sa [vlastne] (voláš|voláte)"
          - "aké (je (tvoje|vaše)|máš|máte) meno"
          - "ako (ťa|vás) (mám|máme) (volať|oslovovať|osloviť)"
          - "na (aké|ktoré) (slovo|meno|oslovenie) (počúvaš|počúvate|reaguješ|reagujete)"
        slots: {meno: [[ profil.asistentka.meno | y ]], sama: [[ ("ano" if profil.asistentka.vybrala_sama else "nie") | y ]]}
  # Nové meno potvrdí správca v telefóne. Aj toto vybavuje integrácia redimo_domov.
  RedimoDomovHlasNoveMeno:
    data:
      - sentences:
          - "(odteraz|od dnes) [už] sa [už] (voláš|voláte|budeš volať|budete volať) {redimo_domov_hlas_meno:meno}"
          - "(budeš|budete) sa [odteraz|teraz] volať {redimo_domov_hlas_meno:meno}"
          - "(volaj|volajte) sa [odteraz] {redimo_domov_hlas_meno:meno}"
          - "(tvoje|vaše) nové meno (je|bude) {redimo_domov_hlas_meno:meno}"
      - sentences:
          - "(vyber|vyberte|vymysli|vymyslite) si [sama] [nejaké|iné|nové|svoje|vlastné] meno [sama]"
          - "(vyber|vyberte|vymysli|vymyslite) si [sama] ako sa (budeš|budete|chceš|chcete) volať"
          - "(zmeň|zmeňte) si (sama meno|meno sama)"
  RedimoDomovHlasSukromie:
    data:
      - sentences:
          - "[a] [ty] (nahrávaš|nahrávate|odpočúvaš|odpočúvate) [ma|nás] [teraz|stále|tu]"
          - "[a] (počúvaš|počúvate) [ma|nás] (stále|celý čas|aj teraz)"
          - "[a] (kam|komu) (idú|posielaš|posielate) (moje|naše) (slová|rozhovory|nahrávky)"
          - "[a] (ukladáš|ukladáte) si (moje|naše) (slová|rozhovory|nahrávky)"
[# Na otázku „kde sú …“ odpovedá modul pamat, tieto slová z nej pozná sám. #]
[% if not modul("pamat") %]
          - "[a] kde (sú|máš|máte) (moje|naše) (slová|rozhovory|nahrávky)"
[% endif %]
  RedimoDomovHlasSomHore:
    data:
      - sentences:
          - "[ja|my] [ešte|stále] (som|sme) [ešte|stále] (hore|vzhôru)"
          - "[ja|my] [ešte|stále] (nespím|nespíme)"
          - "nechaj [to|svetlo|svetlá|všetko] [ešte] svietiť"
          - "(nezhasínaj|nezhasni) [mi|nám] [ešte|zatiaľ|teraz] [to|svetlo|svetlá|nič]"
[# Celý večerný povel má modul rano_vecer. Bez neho dom aspoň vie, že sa ide spať. #]
[% if not modul("rano_vecer") %]
  RedimoDomovHlasDobruNoc:
    data:
      - sentences:
          - "dobrú noc [všetkým|dom]"
          - "[už] (ideme|idem) [už] (spať|do postele)"
[% endif %]
  RedimoDomovHlasTichoZapni:
    data:
      - sentences:
          - "(zapni|spusti|nastav) tichý režim"
          - "buď [už|teraz|chvíľu] ticho"
          - "(nehovor|nerozprávaj) [už|teraz] nahlas"
          - "(nevyrušuj|neruš) [nás|ma] [teraz]"
          - "odteraz [len|iba] píš"
  RedimoDomovHlasTichoVypni:
    data:
      - sentences:
          - "(vypni|zruš|skonči|ukonči) tichý režim"
          - "[už] (hovor|rozprávaj) [zase|znova|zas|opäť] nahlas"
          - "[už] nemusíš byť ticho"
  RedimoDomovHlasDovolenkaZapni:
    data:
      - sentences:
          - "zapni [režim] (dovolenku|dovolenka)"
          - "(ideme|idem|odchádzame|odchádzam) na dovolenku"
          - "(sme|som) na dovolenke"
  RedimoDomovHlasDovolenkaVypni:
    data:
      - sentences:
          - "(vypni|zruš|skonči|ukonči) [režim] (dovolenku|dovolenka)"
          - "(vrátili sme sa|vrátil som sa|vrátila som sa) z dovolenky"
          - "(sme|som) [už] (späť|naspäť) z dovolenky"
          - "dovolenka (sa skončila|skončila|je za nami)"
  # Odpoveď na otázku, v ktorej miestnosti je nové zariadenie. Vybavuje ju integrácia redimo_domov, preto v intent_script nie je.
  RedimoDomovNoveKde:
    data:
      - sentences:
          - "<redimo_domov_nove> (je|sú|patrí|patria|bude|budú|máme|mám) {redimo_domov_nove_kde:izba}"
          - "<redimo_domov_nove> (som dal|som dala|sme dali) {redimo_domov_nove_kam:izba}"
          - "(zaraď|daj|pridaj) <redimo_domov_nove> {redimo_domov_nove_kam:izba}"
      - sentences:
          - "<redimo_domov_nove> (nepoužívaj|nezaraďuj|nechcem|nechceme)"
          - "(nepoužívaj|nezaraďuj|nechcem|nechceme) <redimo_domov_nove>"
        slots: {izba: "-"}
  # Čo v miestnosti naposledy zaznelo, vie len integrácia redimo_domov. V intent_script to nie je.
  RedimoDomovHlasZnova:
    data:
      - sentences:
          - "(zopakuj|zopakujte) [mi|nám] [to] [ešte raz|znova|znovu]"
          - "(povedz|povedzte) [mi|nám] to (znova|znovu|ešte raz)"
          - "čo si [mi|nám] [to] [teraz|práve] (povedala|hovorila|vravela)"
          - "čo ste [mi|nám] [to] [teraz|práve] (povedali|hovorili)"
          - "(nerozumel|nerozumela|neporozumel|neporozumela) som [ti|vám|tomu]"
          - "(nepočul|nepočula) som [ťa|vás|to]"
  # Povely na neskôr ukladá integrácia redimo_domov, odpovedá aj bez účtu AI. V intent_script to nie je.
  RedimoDomovHlasNeskorCo:
    data:
      - sentences:
          - "čo [všetko] (máš|máte) [ešte] [teraz] (naplánované|v pláne) [na neskôr]"
          - "čo [všetko] (máš|máte) [ešte] (urobiť|spraviť) neskôr"
          - "čo [všetko] (urobíš|spravíš|urobíte|spravíte) neskôr"
          - "(aké|ktoré) povely (máš|máte) [odložené] na neskôr"
  RedimoDomovHlasNeskorZrus:
    data:
      - sentences:
          - "(zruš|zrušte) [mi|nám] [to|všetko] čo (si mala|si mal|ste mali|máš|máte) (urobiť|spraviť) neskôr"
          - "(zruš|zrušte) [mi|nám] [všetko] (naplánované|odložené) [na neskôr]"
          - "(zruš|zrušte) [mi|nám] [ten|tie|všetky] (povel|povely) na neskôr"
          - "neskôr [už] nič (nerob|nerobte|nespravíš)"
  # Slovo „nič“ pozná Home Assistant sám.
  RedimoDomovHlasKoniec:
    data:
      - sentences:
          - "[už] (ticho|stačí|dosť|koniec)"
          - "to je [už] všetko"
          - "[už] nič viac"
          - "nechaj [to] tak"
          - "(ďakujem|vďaka) (to je [už] všetko|[už] nič [viac]|stačí)"
  RedimoDomovHlasPocuvanie:
    data:
      - sentences:
          - "(počúvaj|počúvajte) [ma|nás] [ešte] [ďalej] (aj|vždy) po odpovedi"
          - "po [každej] odpovedi [ma|nás] [ešte] (počúvaj|počúvajte) [ďalej]"
        slots: {rezim: "vždy"}
      - sentences:
          - "(počúvaj|počúvajte) [ma|nás] [ďalej] (len|iba) (po otázke|keď sa (opýtaš|pýtaš|opýtate|pýtate))"
          - "po odpovedi [ma|nás] [už] (nepočúvaj|nepočúvajte) [ďalej]"
        slots: {rezim: "po otázke"}
      - sentences:
          - "[už] (nepočúvaj|nepočúvajte) [ma|nás] [ďalej] (bez oslovenia|ani po otázke)"
        slots: {rezim: "nikdy"}
  RedimoDomovHlasUkazky:
    data:
      - sentences:
          - "(predstav|predstavte|predveď|predveďte|ukáž|ukážte|pusti|pustite) [mi|nám] [všetky|svoje|tri] hlasy"
          - "(aké|ktoré) (máš|máte) hlasy"
          - "[chcem|chceme|nastav|nastavte|zapni|zapnite] [ten] (iný|prirodzený|prirodzenejší|krajší) hlas"
          - "(zmeň|zmeňte) [mi|nám|si] hlas"
  RedimoDomovHlasVyber:
    data:
      - sentences:
          - "<redimo_domov_hlas_chcem> prvý hlas"
          - "(hovor|hovorte) [už] prvým hlasom"
        slots: {ktory: 1}
      - sentences:
          - "<redimo_domov_hlas_chcem> druhý hlas"
          - "(hovor|hovorte) [už] druhým hlasom"
        slots: {ktory: 2}
      - sentences:
          - "<redimo_domov_hlas_chcem> tretí hlas"
          - "(hovor|hovorte) [už] tretím hlasom"
        slots: {ktory: 3}
      - sentences:
          - "<redimo_domov_hlas_chcem> [naspäť|späť] (miestny|pôvodný) hlas"
          - "(hovor|hovorte) [už] [zase|zas|znova] (miestnym|pôvodným) hlasom"
          - "(vypni|vypnite|zruš|zrušte) (prirodzený|prirodzenejší) hlas"
        slots: {ktory: 0}
  RedimoDomovHlasDnesZapni:
    data:
      - sentences:
          - "(zapni|povoľ|pridaj) súhrn dňa [(do|v|pre) (rozhovoru|rozhovore|rozhovor)]"
          - "(zapni|zapnite) rozhovor o dnešku"
  RedimoDomovHlasDnesVypni:
    data:
      - sentences:
          - "(vypni|zruš|zakáž) súhrn dňa [(do|v|pre) (rozhovoru|rozhovore|rozhovor)]"
          - "neposielaj súhrn dňa [do rozhovoru]"
          - "(vypni|vypnite) rozhovor o dnešku"
  # Žiadosť o citlivé zariadenie potvrdzuje človek. Odpoveď dáva integrácia redimo_domov, preto v intent_script nie je.
  # Čo človek povedal pred druhom zariadenia, napríklad „zadnú“, posúdi podľa mien z Home Assistanta tiež integrácia.
  RedimoDomovPoziadaj:
    data:
      - sentences:
          - "(odomkni|odomknite|odomknúť)"
          - "(odomkni|odomknite|odomknúť) {redimo_domov_ktore:zariadenie}"
        slots: {co: odomkni}
      - sentences:
          - "(otvor|otvorte|otvoriť) {redimo_domov_na_otvorenie:zariadenie}"
          - "(otvor|otvorte|otvoriť) {redimo_domov_ktore:ktore} {redimo_domov_na_otvorenie:zariadenie}"
        slots: {co: otvor}
      - sentences:
          - "(vypni|vypnite|deaktivuj|odkóduj) [domový] (alarm|poplach|stráženie|zabezpečenie)"
          - "odkóduj (dom|byt)"
        slots: {co: vypni_alarm}
      - sentences:
          - "(zapni|zapnite) {redimo_domov_na_ohrev:zariadenie}"
          - "(zapni|zapnite) {redimo_domov_ktore:ktore} {redimo_domov_na_ohrev:zariadenie}"
        slots: {co: zapni_ohrev}
  RedimoDomovZabezpec:
    data:
      - sentences:
          - "(zamkni|zamknite|zamknúť)"
          - "(zamkni|zamknite|zamknúť) {redimo_domov_ktore:zariadenie}"
        slots: {co: zamkni}
      - sentences:
          - "(zatvor|zatvorte|zavri|zavrite) {redimo_domov_na_zatvorenie:zariadenie}"
          - "(zatvor|zatvorte|zavri|zavrite) {redimo_domov_ktore:ktore} {redimo_domov_na_zatvorenie:zariadenie}"
          - "(zastav|vypni) [hlavnú] {redimo_domov_na_zastavenie:zariadenie}"
        slots: {co: zatvor}
      - sentences:
          - "(zapni|zapnite|aktivuj|zakóduj) [domový] (alarm|stráženie|zabezpečenie)"
          - "zakóduj (dom|byt)"
        slots: {co: zapni_alarm}
      - sentences:
          - "(vypni|vypnite) {redimo_domov_na_ohrev:zariadenie}"
          - "(vypni|vypnite) {redimo_domov_ktore:ktore} {redimo_domov_na_ohrev:zariadenie}"
        slots: {co: vypni_ohrev}
lists:
  redimo_domov_ktore:
    wildcard: true
  redimo_domov_hlas_meno:
    wildcard: true
  redimo_domov_nove_ktore:
    values: ["zariadenie", "zariadenia", "svetlo", "svetlá", "lampa", "lampu", "lampy", "zásuvka", "zásuvku", "zásuvky",
             "vypínač", "vypínače", "snímač", "snímače", "teplomer", "teplomery", "roleta", "roletu", "rolety", "vysávač",
             "kosačka", "kosačku", "ventilátor", "zvlhčovač", "televízor", "reproduktor", "reproduktory", "prehrávač", "tlačidlo",
             "tlačidlá", "hlasová jednotka", "hlasovú jednotku"]
  redimo_domov_nove_kde:
    values:
[% for m in profil.miestnosti %]
      - {in: [[ m.kde | slova | lower | y ]], out: [[ m.id ]]}
[% endfor %]
  redimo_domov_nove_kam:
    values:
[% for m in profil.miestnosti %]
      - {in: [[ m.kam | slova | lower | y ]], out: [[ m.id ]]}
[% endfor %]
  redimo_domov_na_otvorenie:
    values: ["dvere", "bránu", "bránku", "garáž", "vráta", "závoru", "vchod", "zámok", "vodu", "plyn", "prívod vody",
             "prívod plynu", "uzáver vody", "uzáver plynu"]
  redimo_domov_na_zatvorenie:
    values: ["bránu", "bránku", "garáž", "vráta", "závoru", "vodu", "plyn", "prívod vody", "prívod plynu", "uzáver vody",
             "uzáver plynu"]
  redimo_domov_na_zastavenie:
    values: ["vodu", "plyn", "prívod vody", "prívod plynu"]
  redimo_domov_na_ohrev:
    values: ["bojler", "kotol", "saunu", "ohrievač vody", "ohrev vody"]
