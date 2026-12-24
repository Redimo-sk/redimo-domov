[# Poschodie, ktoré je v tejto domácnosti izbou, patrí vetám o izbách. #]
[% set ns = namespace(izby=[]) %]
[% for m in profil.miestnosti %]
[% set _ = ns.izby.append(m.kde | slova | lower) %]
[% endfor %]
[% set poschodia = [("na prízemí", "prizemie"), ("dole", "dole"), ("na poschodí", "poschodie"),
                    ("na prvom poschodí", "poschodie"), ("na druhom poschodí", "druhe_poschodie"), ("hore", "hore"),
                    ("v podkroví", "podkrovie"), ("v suteréne", "suteren"), ("v pivnici", "suteren")] %]
language: sk
intents:
  RedimoDomovSvetlaZhasniVsetky:
    data:
      - sentences:
          - "(zhasni|vypni|pozhasínaj|povypínaj) [úplne] všetky svetlá [<redimo_domov_svetla_dom>]"
          - "(zhasni|vypni|pozhasínaj|povypínaj) svetlá <redimo_domov_svetla_dom>"
          - "(zhasni|pozhasínaj) [úplne] všetko [<redimo_domov_svetla_dom>]"
          - "(zhasni|pozhasínaj) <redimo_domov_svetla_dom>"
          - "zhasni celý (dom|byt)"
  RedimoDomovSvetlaZhasniPoschodie:
    data:
      - sentences:
          - "(zhasni|vypni|pozhasínaj|povypínaj) [všetky] (svetlá|svetlo) {redimo_domov_svetla_poschodie:poschodie}"
          - "(zhasni|pozhasínaj) [všetko] {redimo_domov_svetla_poschodie:poschodie}"
          - "{redimo_domov_svetla_poschodie:poschodie} (zhasni|vypni|pozhasínaj|povypínaj) [všetky] (svetlá|svetlo)"
  RedimoDomovSvetlaZapniPoschodie:
    data:
      - sentences:
          - "(zapni|rozsvieť|zažni|zasvieť) [všetky] (svetlá|svetlo) {redimo_domov_svetla_poschodie:poschodie}"
          - "(rozsvieť|zasvieť) {redimo_domov_svetla_poschodie:poschodie}"
          - "{redimo_domov_svetla_poschodie:poschodie} (zapni|rozsvieť|zažni|zasvieť) [všetky] (svetlá|svetlo)"
  RedimoDomovSvetlaStavIzby:
    data:
      - sentences:
          - "(je|ostalo|zostalo) [ešte] (zapnuté|rozsvietené) [nejaké] svetlo {redimo_domov_svetla_izba:izba}"
          - "(je|ostalo|zostalo) [ešte] [nejaké] svetlo {redimo_domov_svetla_izba:izba} [ešte] (zapnuté|rozsvietené)"
          - "(je|ostalo|zostalo) [ešte] {redimo_domov_svetla_izba:izba} [ešte] (zapnuté|rozsvietené) [svetlo]"
          - "(je|ostalo|zostalo) [ešte] {redimo_domov_svetla_izba:izba} [ešte] (zasvietené|rozsvietené|zhasnuté)"
          - "(sú|ostali|zostali) [ešte] (zapnuté|rozsvietené) [nejaké] svetlá {redimo_domov_svetla_izba:izba}"
          - "(svieti|svietia) [sa] [ešte] [niečo|nejaké] [svetlo|svetlá] {redimo_domov_svetla_izba:izba} [ešte] [svetlo|svetlá]"
  RedimoDomovSvetlaKtoreSvietia:
    data:
      - sentences:
          - "(ktoré|aké) svetlá [teraz|ešte|práve] svietia [<redimo_domov_svetla_dom>]"
          - "(ktoré|aké) svetlá sú [teraz|ešte|práve] (zapnuté|rozsvietené) [<redimo_domov_svetla_dom>]"
          - "čo [všetko|všade] [teraz|ešte|práve] svieti [<redimo_domov_svetla_dom>]"
          - "kde [všade] [sa] [teraz|ešte|práve] svieti [svetlo]"
          - "kde [všade] [teraz|ešte|práve] (svietia svetlá|je zapnuté svetlo|sú zapnuté svetlá)"
          - "(svieti|svietia) [sa] [ešte|teraz] niekde [ešte] [svetlo|svetlá]"
          - "(je|ostalo|zostalo) [ešte] niekde [ešte] (zapnuté|rozsvietené) svetlo"
          - "(je|ostalo|zostalo) [ešte] niekde [ešte] svetlo (zapnuté|rozsvietené)"
          - "(sú|ostali|zostali) [ešte] niekde [ešte] (zapnuté|rozsvietené) svetlá"
expansion_rules:
  redimo_domov_svetla_dom: "(všade|v [celom] dome|v [celom] byte|doma|po celom (dome|byte))"
lists:
  redimo_domov_svetla_poschodie:
    values:
[% for veta, kluc in poschodia if veta not in ns.izby %]
      - {in: [[ veta | y ]], out: [[ kluc ]]}
[% endfor %]
  redimo_domov_svetla_izba:
    values:
[% for m in profil.miestnosti %]
      - {in: [[ m.kde | slova | lower | y ]], out: [[ m.id ]]}
[% endfor %]
