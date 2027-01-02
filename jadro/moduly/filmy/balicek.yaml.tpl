[% set volby = profil.udaje("filmy") %]
template:
  - sensor:
      - name: "Redimo Domov filmy"
        unique_id: redimo_domov_filmy
        state: [[ (rola("filmy.kniznica") if suhlas("filmy") else none) | default("vypnuté", true) | y ]]
        attributes:
          tv: [[ rola("tv.televizory") | y ]]
          udaje: [[ (rola("filmy.udaje") or "") | y ]]
          vyber: [[ ((rola("filmy.vyber") or "") if suhlas("filmy_ai") else "") | y ]]
          historia: >-
            {{ [[ (roly("filmy.historia") if suhlas("filmy_historia") else []) | y ]] }}
          bezpecne: >-
            {% from 'redimo_domov.jinja' import poplach_svetiel %}
            {{ poplach_svetiel(true) != 'true' }}
[% for pole in ["oblubene", "neoblubene"] %]
          [[ pole ]]: >-
            {{ [[ volby.get(pole, []) | list | y ]] }}
[% endfor %]
