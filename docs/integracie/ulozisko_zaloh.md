# Miesto na zálohy

## Na čo to je
Každý deň o 03:30 sa celé zálohujú všetky tri stroje domácnosti na iný disk v počítači, sieťový disk alebo USB disk. Keď sa pokazí
disk, dom sa dá obnoviť aj s heslami a pamäťou.

## Čo potrebujete
- Iný disk, sieťový disk (NFS alebo SMB/CIFS) alebo USB disk. Nikdy nie disk, na ktorom stroje bežia.
- Pri sieťovom disku jeho adresu a prihlásenie.
- 4 GB voľnej pamäte na skúšku obnovy.

## Postup pre človeka
1. V Proxmoxe otvorte Datacenter, Storage, Add. Sieťový disk je NFS alebo SMB/CIFS, pripojený disk je Directory. Pri Content
   zvoľte Backup a zapamätajte si názov (ID), napríklad `zalohy`. Nový disk sa najprv formátuje, čím sa všetko na ňom zmaže.
2. Pri USB disku a inom priečinku napíšte v Shell `pvesm set zalohy --is_mountpoint yes`.
3. Názov zapíšte do `/etc/redimo-domov/instalacia.json`. Presný postup s editorom je v [NAVOD-SAM.md](../NAVOD-SAM.md), krok `12-zalohy`.
4. `bin/domov sprav 12-zalohy`. Skončí kódom 3, lebo chýba prvá záloha.
5. Prvú zálohu spustite v Proxmoxe: Datacenter, Backup, označte úlohu, Run now. Keď skončí, `bin/domov skus-obnovu`.

## Postup pre agenta
- Smie: zapísať názov úložiska do `instalacia.json`, `bin/domov sprav 12-zalohy`, `bin/domov skus-obnovu`, a keď ho človek požiada,
  spustiť prvú zálohu.
- Musí potvrdiť človek: výber disku a jeho vymazanie. `bin/domov zalohy odlozit` smie agent spustiť, len keď človek berie na vedomie,
  čo mu bez zálohy hrozí.

## Nastavenie v Redimo Domov
V `/etc/redimo-domov/instalacia.json` časť `"zalohy": {"ulozisko": "zalohy"}`, nepovinne `cas` a `drz` ([ZALOHY.md](../ZALOHY.md)).

## Ako overíte, že to funguje
`bin/domov over 12-zalohy` má všade ✓. V Proxmoxe je v úložisku zálohy každý deň nový súbor.

## Časté chyby
- **Krok odmietne disk:** je to disk, na ktorom bežia stroje.
- **Skúške obnovy chýba pamäť:** na ten čas v Proxmoxe vypnite stroj `redimo-domov-agenti` a potom ho zapnite.
- **Stroj ostal po výpadku prúdu zamknutý:** `bin/domov zalohy zdvihni`.

## Ako to odpojiť a vymazať
Zálohu odložíte `bin/domov zalohy odlozit` (doklad aj nočná kontrola to budú pripomínať). Zálohy zmažete v Proxmoxe na úložisku,
úložisko v Datacenter, Storage, Remove. Skúšku obnovy treba zopakovať aspoň raz za 90 dní.

## Súkromie a čo odchádza von
Nič neodchádza mimo miesta, ktoré vyberiete. V zálohe je aj trezor s heslami domácnosti, preto k nej nepúšťajte nikoho cudzieho
([ZALOHY.md](../ZALOHY.md), Kto má zálohu, má aj heslá).

## Oficiálna dokumentácia
- https://pve.proxmox.com/wiki/Backup_and_Restore
- https://pve.proxmox.com/wiki/Storage

## Overené
Záloha, skúška obnovy a návrat po výpadku prúdu prešli na virtuálnom počítači ([README.md](../../README.md)). Sieťový a USB disk:
zatiaľ neoverené na zariadení.
