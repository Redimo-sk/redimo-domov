# MQTT

## Na čo to je
MQTT je zbernica správ v domácej sieti. Zariadenia s vlastným programom (Zigbee2MQTT, Tasmota, Shelly, meteostanice, merače)
cez ňu posielajú stav a prijímajú povely. Dom pridá doplnok Mosquitto a integráciu MQTT sám v kroku `04-ha`. Vy k nemu len
pripojíte ďalšie zariadenia.

## Čo potrebujete
- Dokončený krok `04-ha`.
- Zariadenie alebo program, ktorý vie MQTT, a jeho vlastné prihlásenie do Mosquitta.

## Postup pre človeka
1. Každému zariadeniu vytvorte vlastné prihlásenie: v Home Assistante v nastavení doplnku Mosquitto, časť logins, alebo ako
   používateľa Home Assistanta. Účet domu nepoužívajte, jeho heslo je v trezore a dom ho pri každom kroku `04-ha` nastaví znova.
2. V zariadení zadajte adresu stroja `ha`, napríklad `192.0.2.51`, port 1883 a prihlásenie.
3. Ak zariadenie vie objavovanie Home Assistanta (discovery), zapnite ho. Zariadenie sa objaví v Nastaveniach, Zariadenia a
   služby, MQTT a dom sa do piatich minút opýta na miestnosť.
4. Spustite `bin/domov sprav 09-moduly`.

**Bezpečnostné hranice:** Mosquitto nesprístupňujte z internetu a nepovoľujte prihlásenie bez hesla. Kto by doň mohol písať,
ovládol by každé zariadenie na zbernici. Zámok, bránu, ventil a ohrev na MQTT zapíšte do `citlive.zariadenia`, ak to z mena
nevidno. Povel na citlivé zariadenie neposielajte priamo akciou `mqtt.publish` z automatizácie: strážca hlasu do nej nevidí
([PROFIL.md](../PROFIL.md), Citlivé zariadenia).

**Odborník:** zariadenie, ktoré spína 230 V, kotol, bránu alebo zámok, zapája elektrikár alebo servisný technik s oprávnením.

## Postup pre agenta
- Smie: prečítať zariadenia ([NAVOD-AGENT.md](../NAVOD-AGENT.md), Označenia zariadení), navrhnúť roly
  (`bin/domov navrh-profilu`) a spustiť `bin/domov sprav 09-moduly`.
- Prihlásenia do Mosquitta nevytvára ani nečíta, na zbernicu nič neposiela a `mqtt.publish` do zmien nedáva.
- Zámky, brány, alarm, uzávery, kotol a ohrev neovláda ([README.md](README.md), Bezpečnosť vo všetkých integráciách).

## Nastavenie v Redimo Domov
Zariadenia z MQTT sú bežné entity Home Assistanta, roly ako pri [zariadenia.md](zariadenia.md). Prihlásenie zariadenia ostáva v
doplnku Mosquitto a v zariadení, do profilu sa nepíše.

## Ako overíte, že to funguje
V Home Assistante v časti MQTT je zariadenie a jeho stav sa mení. `bin/domov over 04-ha` má všade ✓.

## Časté chyby
- **Zariadenie sa nepripojí:** nesedí prihlásenie alebo adresa. Pozrite záznam doplnku Mosquitto.
- **Zariadenie je pripojené, ale v Home Assistante chýba:** nemá zapnuté objavovanie, alebo posiela do inej predpony ako
  `homeassistant`.
- **Po kroku `04-ha` nejde zariadenie s účtom domu:** dom heslo svojho účtu obnovil. Dajte zariadeniu vlastné prihlásenie.

## Ako to odpojiť a vymazať
V zariadení MQTT vypnite, jeho prihlásenie v Mosquitte zmažte a zariadenie odstráňte v Home Assistante. Vlastný doplnok Mosquitto
a integráciu MQTT nemažte, dom ich potrebuje.

## Súkromie a čo odchádza von
Nič. Správy idú len v domácej sieti medzi zariadeniami a strojom `ha`. Zariadenie môže mať vlastné spojenie s výrobcom, to určuje
ono, nie MQTT.

## Oficiálna dokumentácia
- https://www.home-assistant.io/integrations/mqtt/
- https://github.com/home-assistant/addons/blob/master/mosquitto/DOCS.md

## Overené
Krok `04-ha` s doplnkom Mosquitto a integráciou MQTT prešiel na virtuálnom počítači ([NAVOD-AGENT.md](../NAVOD-AGENT.md),
tabuľka krokov). Pripojenie ďalších zariadení: zatiaľ neoverené na zariadení.
