# Proxmox VE

## Na čo to je
Proxmox VE je bezplatný systém, ktorý sa nainštaluje priamo na počítač domácnosti. Bežia v ňom tri oddelené stroje: `ha`
(Home Assistant), `mozog` (asistentka, pamäť, trezor) a `agenti`. Cez jeho stránku v prehliadači otvárate konzolu strojov,
príkazový riadok počítača (Shell) aj zálohy.

## Čo potrebujete
- Počítač podľa [POZIADAVKY.md](../POZIADAVKY.md) so zapnutou virtualizáciou, pripojený káblom k routeru.
- USB kľúč a druhý počítač s prehliadačom.
- Inštalačný súbor Proxmox VE 9 (`.iso`) z proxmox.com. Kontrola inštalácie prijme Proxmox VE 8 a novší.

## Postup pre človeka
Celý postup aj s tým, čo máte na obrazovke vidieť, je v [NAVOD-SAM.md](../NAVOD-SAM.md), časť Príprava. Stručne:
1. Súbor `.iso` zapíšte na USB kľúč programom, ktorý zapisuje obrazy diskov, napríklad balenaEtcher.
2. Spustite počítač z kľúča a zvoľte inštaláciu. Celý vybraný disk sa vymaže.
3. Zadajte heslo správcu, e-mail a pri sieti názov `redimo-domov.home.arpa`. Ponúknutú adresu si zapíšte a v routeri ju
   počítaču rezervujte.
4. Na druhom počítači otvorte `https://ADRESA:8006`, napríklad `https://192.0.2.50:8006`, a prihláste sa menom `root`.

## Postup pre agenta
- Proxmox inštaluje len človek. Agent sa pripája kľúčom, ktorý mu človek raz pošle na počítač ([NAVOD-AGENT.md](../NAVOD-AGENT.md),
  Začiatok). Heslo správcu agent nepozná.
- Smie: `bin/domov over 00-pripravenost`, `bin/domov sprav 01-stroje` a ďalšie kroky podľa `bin/domov dalsi`.
- Musí potvrdiť človek: že počítač je skúšobný a nič na ňom netreba, rezerváciu adries v routeri, vymazanie disku pre zálohy.
  Vlastný účet ani token si agent v Proxmoxe nezakladá.

## Nastavenie v Redimo Domov
Nič sa nezapisuje do profilu domácnosti. Voliteľné nastavenie inštalácie je v `/etc/redimo-domov/instalacia.json` (veľkosti
strojov, úložisko, zálohy). Čísla vytvorených strojov sú v `/var/lib/redimo-domov/stroje.json`.

## Ako overíte, že to funguje
V Proxmoxe vyberte svoj počítač, potom Shell, a napíšte `cd /opt/redimo-domov` a `bin/domov over 00-pripravenost`. Každý riadok
má mať znak ✓. Po kroku `01-stroje` vidíte vľavo stroje `redimo-domov-ha`, `redimo-domov-mozog` a `redimo-domov-agenti`.

## Časté chyby
- **Málo pamäte, hoci ju počítač má:** časť si berie grafika. V nastavení počítača (BIOS alebo UEFI) znížte pamäť pre grafiku.
- **Chýba virtualizácia:** zapnite v nastavení počítača Intel VT-x, AMD-V alebo SVM.
- **Chýba most `vmbr0`:** pri inštalácii ste vynechali sieť. Opravíte to v Proxmoxe: váš počítač, System, Network.
- **Hodiny nie sú synchronizované:** v Shell napíšte `timedatectl set-ntp true`.

## Ako to odpojiť a vymazať
Proxmox je základ domu, bez neho dom nebeží. Celý dom zmažete novou inštaláciou Proxmoxu, ktorá prepíše disk. Pred tým si
vyberte údaje príkazom `bin/domov udaje vyber`.

## Súkromie a čo odchádza von
Proxmox pri inštalácii a aktualizácii sťahuje balíky zo serverov výrobcu, ktoré vidia internetovú adresu domácnosti. Údaje
domácnosti doň neodchádzajú. E-mail, ktorý zadáte pri inštalácii, zostáva v počítači pre jeho správy.

## Oficiálna dokumentácia
- https://pve.proxmox.com/pve-docs/
- https://www.proxmox.com/en/downloads

## Overené
Inštalácia od pripraveného Proxmox VE 9 po odovzdanie prešla na virtuálnom počítači (tabuľka krokov v
[NAVOD-AGENT.md](../NAVOD-AGENT.md)). Samotnú inštaláciu Proxmoxu z USB kľúča a názvy v jeho ponukách tento repozitár neoveruje:
zatiaľ neoverené na zariadení.
