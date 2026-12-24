language: sk
expansion_rules:
  redimo_domov_kto: "(človek|žena|robot|stroj|počítač|umelá inteligencia)"
intents:
  RedimoDomovHlasKtoSom:
    data:
      - sentences:
          - "[a] [ty] si [ty] [naozaj|skutočne|vôbec] [skutočný|skutočná|živý|živá|ozajstný|ozajstná] <redimo_domov_kto> [(alebo|či) <redimo_domov_kto>]"
          - "[a] s kým [to] (sa [to] rozprávam|hovorím) [to]"
          - "[a] (hovorím|rozprávam sa) [to] s (človekom|robotom|strojom|počítačom|umelou inteligenciou)"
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
