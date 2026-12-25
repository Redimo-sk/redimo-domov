# Agent domácnosti

## Čo povedať
„Povedz agentovi, nech sa svetlo na chodbe zhasína skôr.“ „Čo som chcel od agenta?“ „Čakajú nejaké návrhy?“

## Čo to robí
- **Želanie** len zapíše do zoznamu **Želania pre agenta**. Nič sa tým nezmení a agent sa sám nespustí.
- Zoznam vidíte aj v aplikácii Home Assistant medzi zoznamami úloh. Môžete doň písať, upravovať ho a odškrtnúť, čo už netreba.
- Povie, koľko návrhov agenta čaká na vaše rozhodnutie.

## Ako to ide ďalej
1. **Agenta spustíte vy.** V Proxmoxe otvorte stroj `redimo-domov-agenti`, záložku Console, a napíšte `domov-agent`. Prvý raz sa
   v ňom prihlásite vlastným účtom, napríklad Claude alebo ChatGPT.
2. Povedzte mu, ktoré želanie má vybaviť. Agent zmenu pripraví, vyskúša a odovzdá. Dom ju skontroluje.
3. Na počítači s Proxmoxom v priečinku `/opt/redimo-domov` si pozriete `bin/domov navrhy` a `bin/domov ukaz 3`. Najprv je tam
   slovami, čo sa zmení.
4. `bin/domov schval 3` zmenu nasadí. Keď po nej niečo nefunguje, vráti sa sama. `bin/domov zamietni 3` ju odmietne.
5. Keď sa vám zmena neskôr nepáči, `bin/domov vrat 3` ju vráti.

## Čo agent smie a nesmie
- Pracuje na oddelenom stroji. Je v domácej sieti ako každý iný počítač, ale k domu sa nedostane, lebo nemá jeho heslá.
- Vidí zoznam zariadení, izby, zapnuté moduly, chyby zariadení a vaše želania tak, ako ste ich povedali. Nevidí mená ľudí z profilu,
  adresy, heslá, rozhovory, zvuk ani obraz, ani kto je doma. Zariadenie s menom v označení, napríklad „Janina lampa“, nepozná.
- **Čo vidí, spracúva účet AI, v ktorom ste sa prihlásili.** Do želania preto nepíšte heslá ani telefónne čísla.
- Zámky, brány, alarm, kamery, uzávery a kotol jeho zmena ovládať nemôže. Dom taký návrh neprijme a schválený doplnok sa pri
  každom povele posúdi znova. Smie len na to, čo smie ovládať aj hlas.
- Môže sa mýliť. Čomu v návrhu nerozumiete, na to sa ho spýtajte skôr, než ho schválite.
- Jeho prihlásenie ostáva na jeho stroji a je aj v zálohách domu. Chráňte ich ako kľúč od domu.

## Keď to nejde
- **„Zoznam pre agenta sa mi neozýva“:** spustite `bin/domov sprav 10-agenti`.
- **Agent nevie odovzdať zmenu:** spustite `bin/domov over 10-agenti`, povie prečo.
- **Nasadenie sa prerušilo,** napríklad vypadol prúd: `bin/domov navrhy` povie, ktorý návrh treba vrátiť.

## Ako to vypnúť
`bin/domov modul vypni agenti`. Agentovi sa hneď zavrie cesta do domu. Vety zmiznú po `bin/domov sprav 09-moduly`. Čo je schválené,
beží ďalej a návrhy aj želania ostanú. Prihlásenie agenta zrušíte v jeho účte u výrobcu.
