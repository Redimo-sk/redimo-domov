language: sk
intents:
  RedimoDomovPocasieMinule:
    data:
      - sentences:
          - "koľko včera (napršalo|spadlo zrážok)"
          - "koľko (napršalo|spadlo zrážok) včera"
        slots: {druh: dazd}
      - sentences:
          - "(mrzlo|bol mráz) [dnes] v noci"
          - "[dnes] v noci (mrzlo|bol mráz)"
        slots: {druh: noc}
      - sentences:
          - "aký bol včera vietor"
          - "aký bol vietor včera"
          - "ako silno [včera] fúkalo [včera]"
        slots: {druh: vietor}
