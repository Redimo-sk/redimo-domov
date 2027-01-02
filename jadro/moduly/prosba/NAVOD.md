# Prosba o pomoc

Prosby sú vypnuté. Ak chcete, aby dom vyberal adresáta podľa prítomnosti a písal mu do telefónu, použite
`bin/domov suhlas prosba ano` a potom `bin/domov sprav 09-moduly`.

## Čo povedať
„Hotovo.“ „Neskôr.“ „Nejde to.“ „Teraz ma nepros.“ „O čo si ma dnes poprosila?“

## Čo to robí
- **Keď dom potrebuje ruky, poprosí jedného človeka, ktorý je doma.** Napríklad vymeniť batériu, vybrať bielizeň z práčky,
  pripraviť odpad na vývoz, vyprázdniť kôš vysávača, zavrieť okno, keď prší, alebo pozrieť zariadenie, ktoré sa neozýva. Povie čo, kde a prečo.
- Hovorí iba v izbe, kde osobný snímač práve potvrdil adresáta a všetci hostia z profilu sú preč. Inak napíše do telefónu toho, koho prosí, s tlačidlami
  Hotovo, Neskôr a Nejde to.
- **Hotovo:** keď to vie overiť snímačom, overí to a poďakuje. Keď snímač ešte nič neukazuje, povie to a ešte hodinu ho sleduje.
- **Neskôr:** pripomenie to o hodinu, najviac dvakrát. Potom poprosí niekoho iného.
- **Nejde to:** poprosí iného dospelého. Keď nie je koho, nechá to v správe o údržbe domu.
- **Bez odpovede** čaká dve hodiny a znova sa nepýta. Vec potom nájdete v správe o údržbe.
- **Neotravuje:** najviac jedna prosba naraz a tri prosby za deň, aj keď je to tá istá vec po odklade. Nie v noci, v tichom režime, keď všetci spia, počas filmu ani keď
  sa s ňou práve rozprávate. „Teraz ma nepros“ platí tri hodiny.
- **Hosťa nikdy neprosí.** Dieťa len o drobnosti, a len keď to rodič zapne na stránke Domov.
- Nebezpečenstvo, teda vodu, dym a plyn, hlási Dohľad hneď a všetkým, cez prosbu nikdy.
- Keď je Prosba zapnutá, Dohľad a Spotrebiče jej tieto veci odovzdajú a sami ich už nehovoria. Pamäť pri vývoze odpadu vynechá pripomienku až po potvrdení prijatia prosby.

## Čo nastaviť
| Na stránke Domov | Čo |
|---|---|
| Prosiť aj deti o drobnosti | vypnuté; zatvoriť okno, vybrať bielizeň alebo vyprázdniť kôš vysávača, nič viac |

Telefóny sú tie isté, do ktorých dom píše, rola `oznamenia.telefony`. Do telefónu napíše len tomu, komu ho Home Assistant priradil
podľa polohy.

## Dobré vedieť
- Pohyb v izbe nestačí. Osobný snímač prítomnosti musí hlásiť id izby v atribúte `redimo_domov_izba` a čas merania
  v `redimo_domov_izba_cas` (sekundy od začiatku roka 1970, najviac 90 sekúnd staré). Inak dom píše len do osobného
  telefónu alebo počká. Odpovedať hlasom môžete zo svojho účtu v aplikácii v ktorejkoľvek izbe.
- Na prosbu v telefóne odpovedá len ten, koho dom prosil, tlačidlom alebo z aplikácie. Na „O čo si ma dnes poprosila?“ povie
  každému len jeho prosby, a len v aplikácii, kde vás pozná podľa účtu.
- Kto je doma, vie dom z polohy telefónov. Bez potvrdenej prítomnosti dom počká.
- Dom vyberá adresáta aj bez internetu a bez účtu AI. Doručenie do telefónu môže vyžadovať internet.

## Ako to vypnúť
`bin/domov suhlas prosba nie` a potom `bin/domov sprav 09-moduly`. Dohľad a Spotrebiče potom hovoria ako predtým.
Prosby vypnete aj príkazom `bin/domov modul vypni prosba` a potom `bin/domov sprav 09-moduly`.
