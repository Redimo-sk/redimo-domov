# Počasie

## Čo to robí
Dom využíva predpoveď, ktorú už máte v Home Assistante. Novú službu nepripája.

## Čo povedať
„Koľko včera napršalo?“ „Mrzlo v noci?“ „Aký bol včera vietor?“

## Čo nastaviť
Zapnite modul príkazom `bin/domov modul zapni pocasie` a použite `bin/domov sprav 09-moduly`.

- V `roly.json` vyberte predpoveď `pocasie.domov`, prípadne snímače `pocasie.teplota` v °C,
  `pocasie.dazd` a vchodové dvere `dvere.vchod`.
- Pre vlastnú stanicu sú voliteľné `pocasie.vietor` a `pocasie.naraz` v km/h, `pocasie.tlak` v hPa,
  `pocasie.uv`, `pocasie.vlhkost` a `pocasie.bateria` v percentách.
- Pre `pocasie.zrazky` vyberte dnešný úhrn v milimetroch, ktorý sa o polnoci vynuluje.
- Po vynesení čidla zapnite pomocníka „Čidlo meteostanice je vonku“. Pre výstrahy sa musí teplota
  zhodovať s predpoveďou do 6 °C. Meranie staršie ako pol hodiny sa nepoužije.
- V `moduly/pocasie.json` môžete zmeniť hranice `naraz` (60 km/h), `mraz` (0 °C),
  `lad_mm` (0,3 mm za posledných 24 hodín) a `bateria` (20 %).

## Čo sa dozviete
Výstrahy prídu písomne. Silný vietor aj v noci, mráz popoludní a večer, poľadovica o siedmej ráno.
Pri daždi dom pripomenie otvorené vchodové dvere. Bez zrážkomera používa na výstrahu hodinové odhady.
Ak predpoveď neuvádza nárazy, dom to oznámi.

Dom si pamätá dnešok, včerajšok
a poslednú noc. Odpovedá iba z meraní stanice a upozorní na medzery.

## Ako to vypnúť
`bin/domov modul vypni pocasie` a potom `bin/domov sprav 09-moduly`.
