# Čo budete potrebovať

Spotrebu sme merali týždeň v skutočnej prevádzke a potom na novej, prázdnej domácnosti.

**Pred kúpou počítača si prečítajte, [čo je vyskúšané](../README.md#v-akom-stave-sú-časti).** Inštalácia od pripraveného Proxmoxu prešla na virtuálnom
počítači s najmenšou zostavou (4 jadrá, 16 GB pamäte, SSD 256 GB) asi za hodinu a aj na skutočnom mieste mimo nášho servera.

## Počítač
Stačí jeden bežný stolný alebo malý počítač. Server do racku netreba.

| | Najmenšia | Odporúčaná | S kamerami |
|---|---|---|---|
| Procesor | 4 jadrá, 64-bitový Intel alebo AMD s virtualizáciou (VT-x alebo AMD-V) | 6 a viac jadier | 8 a viac jadier, grafika Intel na rozpoznávanie obrazu |
| Pamäť | 16 GB | 32 GB | 32 GB |
| Disk | SSD 256 GB | SSD 1 TB | SSD 1 TB a miesto na záznamy: asi 1 GB na kameru a deň |
| Sieť | kábel do routera | kábel do routera | kábel do routera |

Počítač beží nepretržite a jeho disk sa pri inštalácii celý prepíše. Časť pamäte si berie grafika, preto počítač so 16 GB
hlási systému o niečo menej. Krok 00 prijme aspoň 14,3 GiB. Ak už máte 16 GB, ale kontrola hlási málo pamäte,
v nastavení počítača (BIOS alebo UEFI) znížte pamäť pre grafiku (UMA Frame Buffer alebo iGPU Memory) a kontrolu zopakujte.

Po inštalácii Proxmoxu sa všetky tri disky musia zmestiť na jedno aktívne úložisko pre obrazy aj kontajnery
(zvyčajne `local-lvm`). Voľné miesto na iných úložiskách sa nepripočíta. Najmenšia zostava potrebuje 112 GiB.
Inštalácia automaticky vyberie odporúčanú zostavu len pri aspoň 30 GiB dostupnej pamäte a 264 GiB voľného miesta.
Keď na ňu miesto nestačí, oznámi výber najmenšej zostavy. Pri vlastných veľkostiach diskov počíta s ich súčtom.

## Tri oddelené stroje na ňom
Vytvorí ich inštalácia. Čísla v prvých dvoch stĺpcoch hovoria, koľko najviac smie stroj použiť. Pevne pridelenú
pamäť má len `ha`. Posledný stĺpec je to, čo sme naozaj namerali.

| Stroj | Najmenšia zostava | Odporúčaná zostava | Zmerané: bežne / vo vrchole |
|---|---|---|---|
| `ha` bez kamier | 4 GB, 2 jadrá, 32 GB | 6 GB, 4 jadrá, 64 GB | 2,9 GB, menej ako 1 jadro |
| `mozog` | 5 GB, 4 jadrá, 40 GB | 8 GB, 4 jadrá, 100 GB | 3,7 / 5,4 GB, 0,6 / 1,5 jadra |
| `agenti` | 4 GB, 4 jadrá, 40 GB | 8 GB, 4 jadrá, 100 GB | 1,0 / 2,8 GB, 1,3 / 3,1 jadra |
| Proxmox VE | 2 GB | 2 GB | najmenej podľa výrobcu |

**Nová domácnosť na najmenšej zostave**, zmerané 25. 12. 2026 na celom počítači, s miestnym prepisom aj hlasom a bez kamier:

| Kedy | Pamäť | Procesor | Disk |
|---|---|---|---|
| v pokoji | 6,4 GB | 0,6 jadra | asi 22 GB |
| pri inštalácii najviac | 6,9 GB | 2,9 jadra | asi 26 GB |

Prvá záloha mala asi 6 GB. Po reštarte počítača sa dom ozval do desiatich minút.

„Bežne“ je priemer. „Vo vrchole“ je hodnota, ktorú stroj prekročil len v piatich meraniach zo sto. K stroju `ha` pripočítajte:
- **prepis reči a hlas bez internetu:** 1,2 GB pamäte;
- **kamery:** 4 GB pamäte a pri piatich kamerách bez využitia grafiky tri až štyri jadrá.

## Príslušenstvo
| Čo | Načo | Povinné |
|---|---|---|
| Hlasová jednotka Home Assistant Voice Preview Edition | mikrofón v miestnosti | nie, povely sa dajú hovoriť aj písať v aplikácii |
| Reproduktor, ktorý pozná Home Assistant (napríklad Google Cast) | odpovede a hudba | na hlas a hudbu |
| Iný disk v počítači, sieťový disk alebo USB disk | denná záloha domácnosti | odporúčané; bez neho sa dá záloha odložiť, pri poruche disku potom prídete o nastavenie domu aj o heslá |
| USB prijímač Zigbee podporovaný Home Assistantom | svetlá, senzory a zásuvky Zigbee | ak máte zariadenia Zigbee |
| Telefón s aplikáciou Home Assistant | upozornenia, prítomnosť, potvrdenie odomknutia, ktoré niekto žiadal hlasom, a každej zmeny členov či domácej skupiny | správca ho potrebuje, ostatným odporúčané |
| Tlačidlo na stene vnútri, ktoré pozná Home Assistant | potvrdenie odomknutia bez telefónu a bez internetu | len ak chcete hlasom požiadať o odomknutie a nemáte telefón |

Zariadenia, ktoré už máte, budú fungovať, ak ich Home Assistant podporuje. Značku a model si pred nákupom nájdite
v zozname na home-assistant.io/integrations.

## Účty
| Účet | Načo | Bez neho |
|---|---|---|
| Kľúč API od poskytovateľa AI: Google, Mistral, OpenAI alebo Anthropic | voľný rozhovor s asistentkou; samotné predplatné Gemini, Claude alebo ChatGPT naň nestačí | ostanú jednoduché povely |
| Prirodzený hlas u toho istého poskytovateľa, len Google alebo Mistral | asistentka hovorí prirodzenejšie; hlasy Mistralu majú po slovensky prízvuk; zapne sa, len keď ho povolíte | miestny hlas |
| Prepis reči u toho istého poskytovateľa, nie Anthropic | spoľahlivejšie rozpoznanie slovenčiny; zapne sa, len keď ho povolíte, a zvuk povelov potom ide k poskytovateľovi | miestny prepis, ktorý si pomýli asi každé desiate slovo; písané povely fungujú vždy |
| Predplatné Claude alebo ChatGPT pre agenta | agent, ktorý domácnosť postaví a neskôr ju môže zlepšovať | úpravy robíte ručne |
| Redimo ID | podpora, zatiaľ nebeží: agent má odpovedať nepretržite, zložité otázky prevezme človek v pracovné dni | domácnosť beží ďalej, bez podpory |

Účty sú vaše a platíte ich priamo poskytovateľovi, ceny si pozrite u neho. Agenta, napríklad Claude Code alebo Codex,
si nainštalujete a prihlásite sami.
