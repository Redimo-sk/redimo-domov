[% set sumy = {1: "jeden", 2: "dva", 3: "tri", 4: "štyri", 5: "päť", 6: "šesť", 7: "sedem", 8: "osem", 9: "deväť", 10: "desať",
               12: "dvanásť", 15: "pätnásť", 20: "dvadsať", 25: "dvadsaťpäť", 30: "tridsať", 40: "štyridsať", 50: "päťdesiat",
               60: "šesťdesiat", 70: "sedemdesiat", 80: "osemdesiat", 90: "deväťdesiat", 100: "sto", 150: "stopäťdesiat",
               200: "dvesto"} %]
[# Čin, na ktorý sa človek pýta: dom hovorí o sebe v ženskom rode, o veciach v strednom. #]
[% set ns = namespace(sumy=[], ciny=[]) %]
[% for slovesa, veci, co in [
     (["zhasla", "zhaslo", "zhasli"], ["", "svetlo", "svetlá"], "light off"),
     (["rozsvietila", "rozsvietilo", "rozsvietili"], ["", "svetlo", "svetlá"], "light on"),
     (["vypla", "vyplo", "vypli"], ["svetlo", "svetlá"], "light off"),
     (["zapla", "zaplo", "zapli"], ["svetlo", "svetlá"], "light on"),
     (["vypla", "vyplo", "vypol"], ["", "zariadenie"], "off"), (["zapla", "zaplo", "zapol"], ["", "zariadenie"], "on"),
     (["vypla", "vypol"], ["televízor", "telku"], "media_player off"),
     (["vypla", "zastavila"], ["hudbu", "rádio"], "media_player off"),
     (["vypla", "vyplo"], ["kúrenie"], "climate off"), (["zapla", "zaplo"], ["kúrenie"], "climate on"),
     (["ubrala", "znížila"], ["kúrenie", "teplotu", "teplo"], "climate down"),
     (["pridala", "zvýšila"], ["kúrenie", "teplotu", "teplo"], "climate up"),
     (["zatiahla", "zatiahli"], ["", "rolety", "roletu", "žalúzie"], "cover off"),
     (["vytiahla", "vytiahli"], ["", "rolety", "roletu", "žalúzie"], "cover on")] %]
[% for sloveso in slovesa %][% for vec in veci %]
[% set _ = ns.ciny.append({"in": (sloveso ~ " " ~ vec) | trim, "out": co}) %]
[% endfor %][% endfor %]
[% endfor %]
[% for n in range(1, 201) %]
[% for tvar in [n ~ "", sumy.get(n)] if tvar %]
[% set _ = ns.sumy.append({"in": tvar, "out": n}) %]
[% endfor %]
[% endfor %]
language: sk
expansion_rules:
  redimo_domov_samokontrola_robila: "(robil|robila|robili|urobil|urobila|urobili|spravil|spravila|spravili)"
  redimo_domov_samokontrola_ai: "(umelá inteligencia|umelú inteligenciu|AI|ej aj|rozhovor|rozhovory)"
  redimo_domov_samokontrola_kedy: "[dnes|tento mesiac]"
  redimo_domov_samokontrola_dolare: "{redimo_domov_samokontrola_suma:suma} (dolár|doláre|dolárov)"
lists:
  redimo_domov_samokontrola_cin:
    values: [[ ns.ciny | y ]]
  redimo_domov_samokontrola_suma:
    values: [[ ns.sumy | y ]]
intents:
  RedimoDomovSamokontrolaStav:
    data:
      - sentences:
          - "čo [ti|nám|mi] [doma|v dome] (nejde|nefunguje)"
          - "čo je [doma|v dome] (v neporiadku|pokazené)"
          - "(ide|funguje) [ti|nám|mi] [vôbec] hlas"
          - "(ide|funguje) [ti|nám] [všetko|dom] [tak] ako (má|treba)"
  RedimoDomovSamokontrolaDnes:
    data:
      - sentences:
          - "čo (dom|si|ste) [ty|sám|sama] dnes [sám|sama] [všetko] <redimo_domov_samokontrola_robila>"
          - "čo (dom|si|ste) [ty|sám|sama] [všetko] <redimo_domov_samokontrola_robila> dnes [sám|sama]"
          - "čo sa [doma|v dome] dnes [doma|v dome] dialo"
  RedimoDomovSamokontrolaPreco:
    data:
      - sentences:
          - "prečo si [to] [teraz|práve] [sama] (urobila|spravila) [to]"
          - "čo si [to] (teraz|práve|naposledy) [sama] (urobila|spravila)"
          - "prečo (si|sa) [teraz|práve] [samo|samé|sama] {redimo_domov_samokontrola_cin:co}"
          - "prečo [teraz|práve] [samo|samé] {redimo_domov_samokontrola_cin:co}"
  RedimoDomovSamokontrolaNaklady:
    data:
      - sentences:
          - "koľko [nás|ma|ťa] <redimo_domov_samokontrola_kedy> (stojí|stála) <redimo_domov_samokontrola_ai>"
          - "koľko [nás|ma|ťa] (stojí|stála) (dnes|tento mesiac) <redimo_domov_samokontrola_ai>"
          - "aké (sú|máme|mám) náklady na <redimo_domov_samokontrola_ai>"
          - "koľko (sme|som) <redimo_domov_samokontrola_kedy> (minuli|minul|minula) na <redimo_domov_samokontrola_ai>"
  RedimoDomovSamokontrolaStrop:
    data:
      - sentences:
          - "(nastav|daj) [mesačný] strop na <redimo_domov_samokontrola_ai> [na] <redimo_domov_samokontrola_dolare>"
          - "<redimo_domov_samokontrola_ai> smie [mesačne] stáť najviac <redimo_domov_samokontrola_dolare> [mesačne]"
      - sentences:
          - "(zruš|vypni) [mesačný] strop na <redimo_domov_samokontrola_ai>"
          - "nestráž [už] náklady na <redimo_domov_samokontrola_ai>"
        slots: {suma: 0}
  RedimoDomovSamokontrolaStrazZapni:
    data:
      - sentences:
          - "(stráž|kontroluj|skúšaj) [si] hlas"
          - "(stráž|kontroluj|skúšaj) [si] či (ti|nám) (ide|funguje) hlas"
          - "(zapni|spusti) (stráženie|kontrolu|skúšanie) hlasu"
  RedimoDomovSamokontrolaStrazVypni:
    data:
      - sentences:
          - "(nestráž|nekontroluj|neskúšaj) [si] [už] hlas"
          - "prestaň (strážiť|kontrolovať|skúšať) hlas"
          - "(vypni|zruš|skonči|ukonči) (stráženie|kontrolu|skúšanie) hlasu"
  RedimoDomovSamokontrolaAiZapni:
    data:
      - sentences:
          - "(stráž|kontroluj|skúšaj) [si] [aj] rozhovor"
          - "(zapni|spusti) (stráženie|kontrolu|skúšanie) rozhovoru"
  RedimoDomovSamokontrolaAiVypni:
    data:
      - sentences:
          - "(nestráž|nekontroluj|neskúšaj) [si] [už] rozhovor"
          - "prestaň (strážiť|kontrolovať|skúšať) rozhovor"
          - "(vypni|zruš|skonči|ukonči) (stráženie|kontrolu|skúšanie) rozhovoru"
