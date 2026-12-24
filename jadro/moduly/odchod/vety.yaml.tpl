language: sk
intents:
  # „Na dovolenku“ a „z dovolenky“ patrí modulu hlas.
  RedimoDomovOdchodOdchadzame:
    data:
      - sentences:
          - "(odchádzame|odchádzam) [už] [preč]"
          - "[už] (odchádzame|odchádzam) z (domu|bytu)"
          - "(ideme|idem) [už] preč [z (domu|bytu)]"
          - "[už] (ideme|idem) z (domu|bytu)"
  RedimoDomovOdchodPrisli:
    data:
      - sentences:
          - "(prišli sme|prišiel som|prišla som) [už] [domov]"
          - "[už] (sme|som) [už] doma"
          - "[už] (sme|som) [už] (späť|naspäť) [doma]"
          - "(vrátili sme sa|vrátil som sa|vrátila som sa) [už] [domov]"
          - "ešte (sme|som) doma"
          - "niekto je [ešte] doma"
