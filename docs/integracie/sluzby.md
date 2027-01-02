# Služby v domácej sieti

## Na čo to je
Ďalší server alebo zariadenie v domácej sieti, napríklad televízna služba, sa môže pripojiť k domu. Dom potom vie, čo robí, stráži,
či beží, smie jej dať povel a povie vám, keď vás na niečo upozorní. Služba dom nikdy neovláda.

## Čo potrebujete
- Službu, ktorá vie pripojenie k Redimo Domov ([SLUZBY.md](../SLUZBY.md)).
- Dokončený krok `17-sluzby` a telefón správcu na potvrdenie.

## Postup pre človeka
1. Na službe otvorte pripojenie k Redimo Domov. Ukáže adresu a kód s 12 znakmi.
2. V Proxmoxe na svojom počítači, Shell: `cd /opt/redimo-domov` a `bin/domov sluzba pridaj <adresa>`.
3. Pri každej veci, ktorú chce služba o dome vedieť, rozhodnite, či smie. Potom opíšte kód.
4. Správca pripojenie do piatich minút potvrdí vo svojom telefóne.

## Postup pre agenta
- Smie: `bin/domov sluzba stav` a `bin/domov sluzba odober <meno>`.
- Musí urobiť človek: `bin/domov sluzba pridaj <adresa>` vo svojom termináli a potvrdenie v telefóne. Agent to urobiť nemôže.

## Nastavenie v Redimo Domov
Nič sa nezapisuje do profilu. Ak službu v Home Assistante zaradíte do izby, smie jej dať povel aj člen s právom len na tú izbu.

## Ako overíte, že to funguje
`bin/domov sluzba stav` ukáže službu a čo smie vedieť. V Home Assistante má zariadenie s entitou
`binary_sensor.redimo_domov_sluzba_<meno>_spojenie`.

## Časté chyby
- **Služba sa neozýva:** dom funguje ďalej, napíše vám to raz a hľadá ju sám.
- **Hlási sa iný kľúč:** ak ste službu preinštalovali, pripojte ju znova.

## Ako to odpojiť a vymazať
`bin/domov sluzba odober <meno>`. Dom službe už nič nepovie a zabudne jej kľúč.

## Súkromie a čo odchádza von
Služba sa dozvie len áno alebo nie o veciach, ktoré jej dovolíte: či zvoní budík, či je tichý režim, či znie poplach a či asistentka
hovorí. Mená, miestnosti, zariadenia ani rozhovory nie. Citlivý povel vždy čaká na potvrdenie v telefóne.

## Oficiálna dokumentácia
- [SLUZBY.md](../SLUZBY.md), rozhranie pre autorov služieb
- [skusky/sluzba_vzor.py](../../skusky/sluzba_vzor.py), vzorová služba

## Overené
Krok `17-sluzby` prešiel na virtuálnom počítači. So skutočnou službou: zatiaľ neoverené na zariadení.
