language: sk
expansion_rules:
  redimo_domov_dohlad_dvere: "(dvere|okná|dvere a okná|okná a dvere|či je zatvorené|čo ostalo otvorené)"
intents:
  RedimoDomovDohladStav:
    data:
      - sentences:
          - "[a] je [teraz] [u nás] [doma] všetko [doma] v poriadku"
          - "[a] je [doma] všetko (ok|okej)"
          - "[a] je [u nás] doma [všetko] v poriadku"
          - "[a] je v dome [všetko] v poriadku"
          - "[a] je všetko v poriadku (doma|v dome)"
          - "skontroluj [mi] [celý] (dom|byt|domácnosť)"
          - "(je|deje sa) [doma|v dome] niečo (zlé|zle)"
  RedimoDomovDohladViem:
    data:
      - sentences:
          - "[áno|dobre|ok] [už] viem o tom [už] [ďakujem]"
          - "[áno|dobre|ok] [už] o tom [už] viem [ďakujem]"
          - "[áno|dobre|ok] beriem [to] na vedomie"
          - "[áno|dobre|ok] už to riešim"
  RedimoDomovDohladBaterie:
    data:
      - sentences:
          - "(ktoré|aké) batérie sa [už] (čoskoro|skoro|onedlho|najskôr) minú"
          - "(ktoré|aké) batérie sa [už] minú (čoskoro|skoro|onedlho|najskôr)"
          - "(ktorá|aká) batéria sa [už] (čoskoro|skoro|onedlho|najskôr) minie"
          - "(ktorá|aká) batéria sa [už] minie (čoskoro|skoro|onedlho|najskôr|ako prvá)"
          - "minie sa [už] (čoskoro|skoro|onedlho) [niekde] [nejaká] batéria"
          - "kedy sa [nám|mi] minú batérie"
          - "dokedy vydržia batérie"
          - "(ktoré|aké) batérie (treba|budem musieť|budeme musieť) (čoskoro|onedlho) vymeniť"
  RedimoDomovDohladNocZapni:
    data:
      - sentences:
          - "(kontroluj|stráž|skontroluj) [mi|nám] [každý] [večer|na noc|pred spaním] <redimo_domov_dohlad_dvere> (večer|na noc|pred spaním)"
          - "(kontroluj|stráž) [mi|nám] (večer|na noc|pred spaním) <redimo_domov_dohlad_dvere>"
          - "píš [mi|nám] [každý] (večer|na noc) čo ostalo otvorené"
          - "(zapni|spusti) (večernú|nočnú) kontrolu (dverí|okien|dverí a okien)"
  RedimoDomovDohladNocVypni:
    data:
      - sentences:
          - "(nekontroluj|nestráž) [mi|nám] [už] [večer|na noc|pred spaním] <redimo_domov_dohlad_dvere> [večer|na noc|pred spaním]"
          - "nepíš [mi|nám] [už] [večer|na noc] čo ostalo otvorené"
          - "(vypni|zruš|skonči) (večernú|nočnú) kontrolu (dverí|okien|dverí a okien)"
