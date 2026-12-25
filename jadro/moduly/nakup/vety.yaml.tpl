language: sk
expansion_rules:
  redimo_domov_nakup_povel: "(pridaj|pridajte|pridať|dopíš|dopíšte|zapíš|zapíšte|napíš|napíšte|daj|dajte|hoď|prihoď|vráť)"
  redimo_domov_nakup_kam: "((na|do) (nákup|nákupu|nákupný zoznam|nákupného zoznamu|zoznam|zoznamu|nákupný lístok)|na zoznam nákupu)"
  redimo_domov_nakup_odkial: "(z|zo) (nákupu|nákupného zoznamu|zoznamu|zoznamu nákupu)"
  redimo_domov_nakup_treba: "(treba|musím|musíme|potrebujem|potrebujeme|chcem|chceme|nezabudni)"
  redimo_domov_nakup_ano: "(kúpené|kúpený|kúpená|kúpenú|nakúpené|nakúpený|nakúpená)"
intents:
  RedimoDomovNakupPridaj:
    data:
      - sentences:
          - "<redimo_domov_nakup_povel> [mi|nám] {redimo_domov_nakup_text:veci} <redimo_domov_nakup_kam>"
          - "<redimo_domov_nakup_povel> [mi|nám] <redimo_domov_nakup_kam> {redimo_domov_nakup_text:veci}"
          - "<redimo_domov_nakup_kam> [mi|nám] <redimo_domov_nakup_povel> {redimo_domov_nakup_text:veci}"
          - "[ešte] <redimo_domov_nakup_treba> [ešte] kúpiť {redimo_domov_nakup_text:veci}"
  RedimoDomovNakupZoznam:
    data:
      - sentences:
          - "čo [všetko] [ešte] (mám|máme|treba|musím|musíme|potrebujeme) [ešte|dnes] [všetko] kúpiť"
          - "čo [všetko] (je|mám|máme) [ešte] na (nákupe|zozname|nákupnom zozname|zozname nákupu)"
          - "(prečítaj|prečítajte|povedz|povedzte|vymenuj|ukáž) [mi|nám] [náš] nákupný zoznam"
          - "(treba|mám|máme) [ešte] niečo kúpiť"
  RedimoDomovNakupKupene:
    data:
      - sentences:
          - "{redimo_domov_nakup_text:veci} (je|sú|mám|máme) [už] <redimo_domov_nakup_ano>"
          - "[už] (mám|máme|je|sú) [už] <redimo_domov_nakup_ano> {redimo_domov_nakup_text:veci}"
          - "[už] (kúpil|kúpila|kúpili) (som|sme) [už] {redimo_domov_nakup_text:veci}"
          - "[už] (som|sme) [už] (kúpil|kúpila|kúpili) {redimo_domov_nakup_text:veci}"
          - "(odškrtni|odškrtnite|vyškrtni|vyškrtnite|škrtni) {redimo_domov_nakup_text:veci} [<redimo_domov_nakup_odkial>]"
          - "(zmaž|zmažte|vymaž|vymažte|odstráň|odstráňte|vyhoď|zruš) {redimo_domov_nakup_text:veci} <redimo_domov_nakup_odkial>"
          - "{redimo_domov_nakup_text:veci} už (netreba|nepotrebujem|nepotrebujeme) kúpiť"
      - sentences:
          - "(zmaž|zmažte|vymaž|vymažte|vyčisti|vyčistite|vyprázdni|zruš) [celý] (nákupný zoznam|nákup|zoznam nákupu)"
          - "(mám|máme) [už] nakúpené"
        slots: {veci: "všetko"}
lists:
  redimo_domov_nakup_text:
    wildcard: true
