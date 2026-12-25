[% set vysavac = rola("spotrebice.vysavac") %]
[% set stroje = [rola("spotrebice.pracka"), rola("spotrebice.susicka"), rola("spotrebice.umyvacka")] | select | list %]
language: sk
intents:
  RedimoDomovSpotrebiceStav:
    data:
      - sentences:
          - "[už] (skončila|doprala|dosušila|doumývala|dobehla) [už|nám|mi] {redimo_domov_spotrebice_stroj:ktory}"
          - "{redimo_domov_spotrebice_stroj:ktory} [už] (skončila|doprala|dosušila|doumývala|dobehla)"
          - "je [už] {redimo_domov_spotrebice_stroj:ktory} [už] hotová"
          - "(perie|suší|umýva|beží|pracuje|ide) [ešte] {redimo_domov_spotrebice_stroj:ktory} [ešte]"
          - "{redimo_domov_spotrebice_stroj:ktory} [ešte] (perie|suší|umýva|beží|pracuje|ide)"
          - "(čo robí|ako je na tom|kedy skončila) {redimo_domov_spotrebice_stroj:ktory}"
      - sentences:
          - "je [už] (vyprané|doprané)"
        slots: {ktory: pracka}
      - sentences:
          - "je [už] umytý riad"
        slots: {ktory: umyvacka}
[% if vysavac %]
      - sentences:
          - "prečo [dnes] (vysávač [dnes] (neupratal|neupratoval|nevysával|nepovysával)|(neupratal|neupratoval|nevysával|nepovysával) [dnes] vysávač)"
          - "(upratal|upratoval|vysával|povysával) [už] [dnes] [už] vysávač"
          - "kedy [naposledy] (upratoval|vysával) vysávač"
          - "(čo robí|kde je|čo je s) (vysávač|vysávačom)"
          - "je [dnes|už] (povysávané|vysaté)"
        slots: {ktory: vysavac}
  RedimoDomovSpotrebiceVysavac:
    data:
      - sentences:
          - "[choď] (povysávaj|povysávajte|vysávaj|vysávajte|povysávať|vysávať)"
          - "(spusti|spustite|zapni|zapnite|pusti|pustite) [mi|nám] [robotický] vysávač"
          - "(pošli|pošlite) [robotický] vysávač (upratovať|vysávať)"
          - "nech vysávač (upratuje|vysáva|upratá)"
        slots: {povel: vysavaj}
      - sentences:
          - "(zastav|zastavte|vypni|vypnite|stopni|pozastav) [robotický] vysávač"
          - "(prestaň|prestaňte) vysávať"
        slots: {povel: zastav}
      - sentences:
          - "[robotický] vysávač (domov|na nabíjačku|do doku|na základňu)"
          - "(pošli|pošlite|vráť|vráťte) [robotický] vysávač (domov|na nabíjačku|do doku|na základňu)"
          - "nech (ide|sa vráti) vysávač (domov|na nabíjačku|do doku|na základňu)"
        slots: {povel: domov}
  RedimoDomovSpotrebiceVysavacSam:
    data:
      - sentences:
          - "(vysávaj|vysávajte|povysávaj) [vždy] keď (nie sme|nie som|nikto nie je|nikto nebude|nebudeme) doma"
          - "(zapni|zapnite) samočinné vysávanie"
        slots: {zapnut: ano}
      - sentences:
          - "(nevysávaj|nevysávajte) [sám|sama] [keď (nie sme|nie som|nikto nie je|nebudeme) doma]"
          - "(vypni|vypnite) samočinné vysávanie"
        slots: {zapnut: nie}
  RedimoDomovSpotrebiceVysavacHlasit:
    data:
      - sentences:
          - "(upozorňuj|upozorňujte|upozorni|upozornite) [ma|nás] na (vysávač|plný kôš [vysávača])"
        slots: {zapnut: ano}
      - sentences:
          - "(neupozorňuj|neupozorňujte) [ma|nás] na (vysávač|plný kôš [vysávača])"
        slots: {zapnut: nie}
[% endif %]
[% if stroje %]
  RedimoDomovSpotrebiceHlasit:
    data:
      - sentences:
          - "(oznamuj|oznamujte|hlás|hláste|hovor) [mi|nám] (koniec prania|keď (skončí|doperie) práčka|keď skončí (spotrebič|umývačka|sušička))"
        slots: {zapnut: ano}
      - sentences:
          - "(neoznamuj|neoznamujte|nehlás|nehláste|nehovor) [mi|nám] (koniec prania|keď (skončí|doperie) práčka|keď skončí (spotrebič|umývačka|sušička))"
        slots: {zapnut: nie}
[% endif %]
lists:
  redimo_domov_spotrebice_stroj:
    values:
      - {in: "práčka", out: pracka}
      - {in: "sušička", out: susicka}
      - {in: "umývačka [riadu]", out: umyvacka}
