# Odkazy

## Čo to robí
Dom uloží súkromný odkaz pre člena domácnosti.
Príjemca s vlastným účtom napíše v rozhovore v telefóne „prehraj odkaz“. Prečíta si ho iba on.
Hlasová jednotka nerozpoznáva ľudí, preto ani na požiadanie neprečíta súkromný text.

## Čo povedať
„Odkáž mame, že prídem neskôr.“ Použite meno alebo oslovenie z profilu.

## Čo nastaviť
Na upozornenie nastavte v spoločnej izbe snímač prítomnosti v role `odkazy.pohyb_{miestnost}`.
Príjemca s nastavenou prítomnosťou napíše „zapni upozornenie na odkazy“ alebo „vypni upozornenie na odkazy“.
Dom oznámi iba čakajúci odkaz, najviac trikrát. Po 30 dňoch správu vymaže.

Modul povoľte cez `bin/domov suhlas odkazy ano`. Vypnete ho príkazom `bin/domov modul vypni odkazy`.
Potom použite `bin/domov sprav 09-moduly`. Odkaz sa k modelu rozhovoru neposiela.
Ak na prepis reči používate internetový účet, zvuk dostane poskytovateľ prepisu. Vtedy radšej píšte do telefónu.
