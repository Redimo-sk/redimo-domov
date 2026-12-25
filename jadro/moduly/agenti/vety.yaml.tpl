language: sk
intents:
  RedimoDomovAgentiZelanie:
    data:
      - sentences:
          - "(povedz|povedzte|odkáž|odkážte|zapíš|zapíšte) agentovi [že] {redimo_domov_agenti_text:co}"
          - "(zapíš|zapíšte|poznač|poznačte) pre agenta [že] {redimo_domov_agenti_text:co}"
          - "(chcem|chceme|chcel by som|chcela by som) od agenta {redimo_domov_agenti_text:co}"
          - "[nové] želanie pre agenta {redimo_domov_agenti_text:co}"
  RedimoDomovAgentiZoznam:
    data:
      - sentences:
          - "čo (som|sme) [všetko] (chcel|chcela|chceli) od agenta"
          - "čo (som|sme) [všetko] (povedal|povedala|povedali|zapísal|zapísala|zapísali) agentovi"
          - "čo má [ešte] agent (urobiť|spraviť|zlepšiť)"
          - "(aké|ktoré) (mám|máme|sú) želania pre agenta"
          - "(prečítaj|vymenuj|povedz) [mi|nám] želania pre agenta"
  RedimoDomovAgentiNavrhy:
    data:
      - sentences:
          - "(čakajú|čaká) [na mňa|na nás] [nejaké|nejaký] (návrhy|návrh) [od agenta]"
          - "(má|pripravil|poslal) agent [pre mňa|pre nás] [nejaké|nejaký] (návrhy|návrh)"
          - "(navrhol|navrhuje) agent niečo"
          - "čo (navrhol|navrhuje) agent"
          - "koľko návrhov [od agenta] čaká"
lists:
  redimo_domov_agenti_text:
    wildcard: true
