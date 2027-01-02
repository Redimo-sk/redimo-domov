# Kópia doplnkov u hostiteľa Gitu (GitHub, GitLab, Codeberg)

## Na čo to je
Dom si históriu svojich doplnkov vedie sám v Gite na stroji `mozog`, bez internetu a bez účtu. Ak chcete, pripojíte k nemu kópiu u
hostiteľa: máte tak zálohu doplnkov mimo domu a pracovať na nich môže aj priateľ alebo váš agent. Povinné to nie je.

## Čo potrebujete
- Účet u hostiteľa (GitHub, GitLab, Codeberg alebo vlastný server) a **súkromný**, prázdny sklad.
- Dokončený krok `16-git`.

## Postup pre človeka
1. U hostiteľa si založte súkromný a prázdny sklad.
2. V Proxmoxe na svojom počítači, Shell: `cd /opt/redimo-domov` a `bin/domov git pripoj <adresa>` s adresou skladu.
3. Dom povie, čo odíde, a opýta sa na token alebo ukáže kľúč, ktorý u hostiteľa pridáte. Potom vyberiete, či má zmeny posielať sám.
4. Čo u hostiteľa pribudne, prinesie `bin/domov git stiahni` ako návrh. Nasadí ho až `bin/domov schval 3`.

## Postup pre agenta
- Smie: `bin/domov git stav`, `bin/domov git odpoj`, `bin/domov git stiahni`, `bin/domov git ponukni` a `bin/domov git prijmi <súbor>`.
  `bin/domov git posli` pošle zmeny len hostiteľom, pri ktorých to človek zapol.
- Musí urobiť človek: `bin/domov git pripoj <adresa>` vo svojom termináli. Token ani kľúč agent nepýta a adresu s heslom neprijme.

## Nastavenie v Redimo Domov
Nič sa nezapisuje do profilu. Podrobnosti v [NAVOD-CLOVEK.md](../NAVOD-CLOVEK.md), časť Kópia mimo domu a zmeny od priateľov: Git.

## Ako overíte, že to funguje
`bin/domov git stav` ukáže hostiteľa a kedy naposledy prijal zmeny. U hostiteľa vidíte vetvy domu.

## Časté chyby
- **Hostiteľ vypadol:** dom ani ostatné kópie to nezdrží, `bin/domov git stav` povie dôvod.
- **Zmena sa bije s novou hlavnou verziou:** `bin/domov git stav` to povie; spojenie vetiev opisuje [NAVOD-AGENT.md](../NAVOD-AGENT.md),
  Git domu v kroku 16.

## Ako to odpojiť a vymazať
`bin/domov git odpoj` a meno hostiteľa. Dom mu už nič nepošle a zabudne jeho kľúč. Čo už odišlo, zmažte u hostiteľa sami.

## Súkromie a čo odchádza von
Hostiteľ a každý, komu dáte k skladu prístup, uvidí doplnky: názvy izieb a zariadení, zvyky domácnosti a časy zmien. Vo verejnom
sklade každý na svete. Heslá, domáce adresy ani profil domácnosti dom neposiela.

## Oficiálna dokumentácia
- https://docs.github.com/
- https://docs.gitlab.com/
- https://docs.codeberg.org/

## Overené
Krok `16-git` prešiel na virtuálnom počítači. So skutočným hostiteľom: zatiaľ neoverené na zariadení.
