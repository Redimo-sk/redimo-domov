[# Obsah odkazu ani totožnosť príjemcu nejdú cez služby či automatizácie. #]
[% set ns = namespace(mena={}, izby={}) %]
[% for o in profil.osoby if o.rola != "host" %]
[% set _ = ns.mena.update({o.id: (o.oslovenie | pady).tvary + (o.meno | pady).tvary}) %]
[% endfor %]
[% for m in profil.miestnosti if m.hlasenia and (m.satelit or m.reproduktor) and roly("odkazy.pohyb_" ~ m.id) %]
[% set _ = ns.izby.update({m.id: roly("odkazy.pohyb_" ~ m.id)}) %]
[% endfor %]
template:
  - sensor:
      - name: "Redimo Domov odkazy"
        unique_id: redimo_domov_odkazy
        state: "miestne"
        attributes:
          mena: >-
            {{ [[ ns.mena | y ]] }}
          izby: >-
            {{ [[ ns.izby | y ]] }}
          pokoj: >-
            {% from 'redimo_domov.jinja' import je_ticho, nerusit, poplach_prehravaca %}
            {{ je_ticho() != 'true' and nerusit() != 'true' and poplach_prehravaca() != 'true'
               and not states.assist_satellite | rejectattr('state', 'in', ['idle', 'unavailable']) | list }}
