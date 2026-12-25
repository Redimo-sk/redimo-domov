[# Izba má prednosť: pevný tvar, ktorý už patrí izbe, sa vynechá, inak by jedna veta mala dva významy.
   Tvar „z dvora“ sa dá odvodiť len z „do dvora“. Pri „na terasu“ ostáva „z kamery terasa“. #]
[% set ns = namespace(kde=[], odkial=[], kamera=[]) %]
[% for m in profil.miestnosti %]
[% if roly("kamery.osoba_" ~ m.id) %]
[% set _ = ns.kde.append((m.kde | slova | lower, m.id)) %]
[% endif %]
[% set _ = ns.kamera.extend([(m.kde | slova | lower, m.id), (m.nazov | slova | lower, m.id)]) %]
[% set _ = ns.odkial.append(("z kamery " ~ (m.nazov | slova | lower), m.id)) %]
[% set kam = m.kam | slova | lower %]
[% if kam[:3] == "do " %]
[% set _ = ns.odkial.extend([("z " ~ kam[3:], m.id), ("zo " ~ kam[3:], m.id)]) %]
[% endif %]
[% endfor %]
[% set izby_kde = ns.kde | map("first") | list %]
[% set izby_kamera = ns.kamera | map("first") | list %]
[% set izby_odkial = ns.odkial | map("first") | list %]
[% set pevne_kde = [("pri bráne", "brana"), ("pred bránou", "brana"), ("pri dverách", "dvere"), ("pred dverami", "dvere"),
                    ("pri vchode", "dvere"), ("na dvore", "dvor"), ("v záhrade", "zahrada"), ("na záhrade", "zahrada"),
                    ("pri garáži", "garaz"), ("pred garážou", "garaz")] %]
[% set pevne_odkial = [("z dvora", "dvor"), ("od brány", "brana"), ("spred brány", "brana"), ("od dverí", "dvere"),
                       ("spred dverí", "dvere"), ("zo záhrady", "zahrada"), ("z garáže", "garaz"), ("spred garáže", "garaz")] %]
language: sk
intents:
  RedimoDomovKameryKto:
    data:
      - sentences:
          - "je [teraz] niekto (vonku|{redimo_domov_kamery_miesto:miesto})"
          - "je [teraz] vonku niekto"
          - "vidíš niekoho (vonku|{redimo_domov_kamery_miesto:miesto})"
          - "[kedy] bol [dnes|naposledy] niekto (vonku|{redimo_domov_kamery_miesto:miesto})"
          - "kto (je|bol) vonku"
  RedimoDomovKameryPosli:
    data:
      - sentences:
          - "(pošli|ukáž) [mi|nám] (snímku|fotku|obrázok) [{redimo_domov_kamery_odkial:miesto}]"
          - "(pošli|ukáž|zobraz) [mi|nám] kameru [{redimo_domov_kamery_kamera:miesto}]"
          # Izby sem nepatria, „kto je v kuchyni“ sa pýta na ľudí doma.
          - "(kto|čo) [to] [teraz] je [to] [teraz] {redimo_domov_kamery_von:miesto}"
          - "čo sa [teraz] deje {redimo_domov_kamery_von:miesto}"
lists:
  redimo_domov_kamery_miesto:
    values:
[% for tvar, id in ns.kde %]
      - {in: [[ tvar | y ]], out: [[ id ]]}
[% endfor %]
[% for tvar, co in pevne_kde if tvar not in izby_kde %]
      - {in: [[ tvar | y ]], out: [[ co ]]}
[% endfor %]
  redimo_domov_kamery_von:
    values:
[% for tvar, co in pevne_kde %]
      - {in: [[ tvar | y ]], out: [[ dict(ns.kamera).get(tvar, co) ]]}
[% endfor %]
  redimo_domov_kamery_kamera:
    values:
[% for tvar, id in ns.kamera | unique %]
      - {in: [[ tvar | y ]], out: [[ id ]]}
[% endfor %]
[% for tvar, co in pevne_kde if tvar not in izby_kamera %]
      - {in: [[ tvar | y ]], out: [[ co ]]}
[% endfor %]
  redimo_domov_kamery_odkial:
    values:
[% for tvar, id in ns.odkial %]
      - {in: [[ tvar | y ]], out: [[ id ]]}
[% endfor %]
[% for tvar, co in pevne_odkial if tvar not in izby_odkial %]
      - {in: [[ tvar | y ]], out: [[ co ]]}
[% endfor %]
