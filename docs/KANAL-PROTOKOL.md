# Protokol kanála

Verzia 1.4 z 24. 12. 2026, profil `domov/1` rozhrania Redimo ID Agent API v1. Účel a zásady sú v
[KANAL.md](KANAL.md). Tento popis je pre klienta domácnosti záväzný.

Oproti 1.3 domácnosť z `GET /me` zistí a povie, prečo kanál stojí (kapitola Prečo kanál stojí). Tvar správ sa
nemení.

Vo verzii 1.3 bola spresnená odpoveď `GET /peers` podľa skutočného portálu: zneplatnené kľúče sú v samostatnom zozname
`revoked` a náhradný kľúč v nej do svojej aktivácie nie je (kapitola Kľúče podpory). Správanie portálu sa nemení.
Spoločné vzorky pre obe strany sú v `testy/data/kanal_vzorky.json`, odpovede `peers` v časti `obnova`.

## Adresy a mená
- Rozhranie: `https://id.redimo.sk/zona/api/agent/v1`
- Prihlásenie: `https://id.redimo.sk/auth/realms/redimo-agents/protocol/openid-connect/token`

Len HTTPS s overeným certifikátom verejnej autority, bez presmerovania. JSON v UTF-8, časy v UTC.

| Vec | Hodnota |
|---|---|
| kód domácnosti | `dom-` a 10 malých písmen bez samohlások a bez `y`, pridelí ho Redimo ID |
| brána, `client_id`, projekt | rovnaký kód domácnosti |
| agent domácnosti | kód a `-agent` |
| druhá strana | jediná brána `redimo-podpora`, jej dva verejné kľúče sú v podpísanom vydaní |

## Kľúče domácnosti
| Kľúč | Algoritmus | Účel |
|---|---|---|
| prihlasovací | ES256 (P-256) | prihlásenie do Redimo ID |
| podpisový | Ed25519 | podpis správ |

`kid` je odtlačok podľa RFC 7638: SHA-256 z JSON s povinnými poľami v abecednom poradí (EC `crv`, `kty`, `x`, `y`;
OKP `crv`, `kty`, `x`), base64url bez výplne. Oba kľúče vzniknú v domácnosti a neopustia jej trezor. Von ide len
verejná časť.

## Kľúče podpory
Podpísané vydanie prináša dva verejné kľúče brány `redimo-podpora`, hlavný a náhradný. Domácnosť neverí žiadnemu inému.
Sú v `instalacia/kanal_kluce_redima.json` ako zoznam:

```json
[{"kty": "OKP", "crv": "Ed25519", "x": "<hlavný>", "kid": "<odtlačok>"},
 {"kty": "OKP", "crv": "Ed25519", "x": "<náhradný>", "kid": "<odtlačok>"}]
```
- **Hlavný je prvý, náhradný druhý.** Inak sa nelíšia, domácnosť prijme podpis ktorýmkoľvek z nich. Hlavným Redimo
  podpisuje bežne, náhradný čaká, kým hlavný prestane platiť. Prázdny zoznam znamená, že kanál sa ešte nedá pripojiť.
- `kid` si domácnosť z kľúča vypočíta sama, ten v súbore je na porovnanie pre človeka.
- Náhradný je v portáli `pending`, kým ho správca neaktivuje. Dovtedy portál správu ním podpísanú neprijme a
  v `GET /peers` ho neukáže. Je to bežný stav, nie chyba.
- `GET /peers` kľúč nikdy nepridá, iba uberie: `kid` v zozname `revoked` pri bráne `redimo-podpora` neplatí.
- Zneplatnený kľúč si domácnosť zapíše natrvalo. Nevráti ho stará odpoveď `/peers` ani nové vydanie, to len pridá nové.
  Správu ním podpísanú odmietne ako `unknown_key`.

Odpoveď `GET /peers`, keď je hlavný zneužitý a náhradný už aktívny (`kty`, `crv`, `x` a ďalšie polia sú vynechané):

```json
{"peers": [{"gateway": "redimo-podpora", "keys": [{"kid": "<náhradný>", "status": "active"}]}],
 "revoked": [{"gateway": "redimo-podpora", "kid": "<hlavný>", "status": "compromised"}]}
```

| Kde | `status` | Význam |
|---|---|---|
| `peers[].keys[]` | `active` | platí, podpisuje sa ním |
| `peers[].keys[]` | `previous` | nahradený pri plánovanej výmene, stále platí a neuberá sa |
| `revoked[]` | `compromised` | zneužitý, neplatí |
| `revoked[]` | `retired` | vyradený, neplatí |

- Brána je v poli `gateway`. Položky iných brán sa vynechajú.
- Odpoveď je čitateľná, keď je v nej aspoň jeden kľúč vydania, v `peers` alebo v `revoked`. Brána bez platného kľúča
  v `peers` nie je: keď je hlavný zneplatnený a náhradný ešte neaktívny, `peers` je prázdny a hlavný je len v `revoked`.
- `{"peers": [], "revoked": []}` znamená, že súhlas chýba alebo je pozastavený. O kľúčoch nič nehovorí, preto sa ráta
  za nečitateľnú: nič sa neuberie ani nevráti. Dôvod povie `GET /me` (kapitola Prečo kanál stojí).
- Odpoveď, v ktorej zoznam `revoked` celkom chýba, je nečitateľná. Redimo ID ho posiela vždy.

`GET /peers` domácnosť číta:
1. Po každom spustení programu, skôr než niečo prijme. Databáza totiž môže byť zo zálohy, v ktorej zápis o
   zneplatnení ešte nie je.
2. Každých 12 hodín. Keď odpoveď nepríde, skúša znova a kľúč, ktorým Redimo podpisovalo doteraz, zatiaľ platí ďalej.
3. Keď príde správa podpísaná druhým kľúčom než doteraz. Pred úplne prvou správou sa čaká hlavný.

Kým odpoveď v prípade 1 alebo 3 nepríde, správa sa nepotvrdí ani nespracuje. Redimo ID ju doručí znova, nič sa nestratí.

Keď sú zneplatnené oba kľúče, kanál stojí v oboch smeroch a človek dostane jednu vetu, že treba aktualizovať domácnosť.
Po vydaní s novým kľúčom sa rozbehne sám.

## Prečo kanál stojí
`GET /me` funguje aj pri pozastavenom súhlase. Klient ho číta, keď `GET /peers` vráti oba zoznamy prázdne alebo keď
ktorékoľvek volanie vráti 403 `channel_paused`, `role_forbidden`, `gateway_inactive` alebo `agent_inactive`. Pozerá položku zoznamu `projects`, ktorá nesie
kód domácnosti, a z nej `grants[].status` a `channel_open`. Platí prvý riadok, ktorý sedí:

| Odpoveď `GET /me` | Čo sa povie človeku |
|---|---|
| 403 `gateway_inactive` | celá brána domácnosti je pozastavená |
| `projects` je `[]` | súhlas domácnosti bol odvolaný alebo ešte nebol udelený |
| niektorý `grants[].status` = `suspended` | súhlas domácnosti je pozastavený |
| niektorý `grants[].status` = `pending` | súhlas čaká na potvrdenie v portáli |
| `channel_open` = `false` | kanál je vypnutý; kľúč podpory v `/peers` ostáva, správy vrátia 403 `channel_paused` |
| všetky `active`, `channel_open` = `true`, `/peers` je prázdny | chýba alebo je pozastavený súhlas pre podporu Redimo |

- Iný stav súhlasu, chýbajúce pole, chýbajúca alebo dvojitá položka domácnosti: odpovedi nerozumieme. Klient vtedy
  dôvod netvrdí a správa sa ako doteraz (nečitateľná odpoveď `/peers`, pri 403 všeobecná veta).
- `/me` sa pre ten istý príznak (prázdne `/peers` alebo jeden z kódov 403 vyššie) číta najviac raz za hodinu.
  Po obnovení sa počítadlo vynuluje.
- Dôvod si klient zapíše, povie ho raz (znova až pri zmene) a ukazuje ho v `stav` a v kontrole kroku `11-kanal`,
  z ktorej ho berie aj nočný dohľad.
- Správy počkajú v rade a po obnovení odídu samy. Zvyšok domácnosti to neobmedzí.
- Dôvod sa zruší, keď prekážka zmizne. Dôvod z prázdneho `/peers` zruší len `/peers`, ktorý už prázdne zoznamy
  nevracia. Po `channel_paused` ho zruší úspešný `POST /messages` alebo `/me` bez prekážky, po `gateway_inactive`
  ktorékoľvek úspešné volanie alebo `/me` bez prekážky.

## Prihlásenie
`POST` ako formulár: `grant_type=client_credentials`, `client_id`,
`client_assertion_type=urn:ietf:params:oauth:client-assertion-type:jwt-bearer`, `client_assertion`.
Tvrdenie je JWT s hlavičkou `{"alg":"ES256","typ":"JWT","kid":…}` a poľami `iss` = `sub` = `client_id`,
`aud` = `https://id.redimo.sk/auth/realms/redimo-agents`, `jti` náhodné 128-bitové, `iat` teraz, `exp` = `iat` + 60 s.
Podpis je r‖s (64 bajtov). Token platí 300 s, drží sa len v pamäti a obnoví sa 30 s pred koncom. Po odmietnutom
prihlásení ďalší pokus najskôr o 60 sekúnd, po troch za sebou upozorniť človeka.

## Obálka správy
```json
{"v": 3, "id": "<uuid4>", "ts": "2027-01-10T08:15:00+00:00", "from": "dom-bkrtzmwqfh", "kid": "<podpisový kľúč>",
 "agent": "dom-bkrtzmwqfh-agent", "human": null, "to": "side:redimo", "project": "dom-bkrtzmwqfh",
 "thread": "<uuid vlákna>", "type": "request", "priority": "info", "reply_to": null, "seq": 42,
 "body_sha256": "<hex>", "body": {"subject": "…"}, "sig": "<base64>"}
```
- Všetky polia sú vždy prítomné, iné sa odmietnu. `human` je vždy `null`; že správu schválil človek, eviduje domácnosť
  len u seba.
- `ts` má presne tvar `RRRR-MM-DDThh:mm:ss+00:00`, bez zlomkov sekundy, a dopĺňa sa až tesne pred odoslaním.
- `id` dostane správa raz. Nemení sa ani vtedy, keď ju klient podpisuje znova, a iná správa ho nikdy nepoužije.
- `canonical(x)` = JSON s kľúčmi v abecednom poradí, oddeľovače `,` a `:`, bez únikov pre diakritiku, UTF-8.
- `body_sha256` = SHA-256 z `canonical(body)`.
- `sig` = Ed25519 nad `b"redimo-agent-link/v3\n" + canonical(obálka bez sig a body)`, štandardné base64 s výplňou.
- Len celé čísla do 2^53 − 1. Desatinné číslo, `-0`, duplicitný kľúč a osamotený surrogate znak sú chyba.
- `seq` je súvislé od 1 pre celý projekt. Odmietnutá obálka číslo nespotrebuje. Naraz sa odosiela jedna.
- Odoslaná správa ostáva v domácnosti aspoň 35 dní, aby sa po obnove Redima dala poslať znova.
- Pri nejasnom výsledku (čas vypršal, 503) sa opakuje tá istá obálka, kým nepríde 200, 201 alebo 4xx.

## Volania
| Volanie | Načo |
|---|---|
| `GET /me` | prečo kanál stojí (kapitola Prečo kanál stojí), limity |
| `GET /peers` | ktorý z dvoch kľúčov podpory už neplatí; nový kľúč z neho nikdy nepribudne |
| `POST /projects/{kód}/threads` | založenie vlákna |
| `POST /messages` | odoslanie obálky; 201 prijaté, 200 už prijaté |
| `GET /inbox?limit=50` | čakajúce správy, prenajaté na 300 s |
| `POST /inbox/{delivery_id}/receipts` | potvrdenie doručenia |
| `GET /gaps?project={kód}&from=redimo-podpora&after={n}&before={m}` | vysvetlenie chýbajúcich čísel |
| `PUT /packages/{odtlačok}` | nahratie balíka po prijatej ponuke |

## Vlákna
Každá správa patrí do vlákna, ktoré klient najprv založí. Telo má presne polia `slug`, `subject`, `kind`, `agent`,
`task_id` (`null`) a `milestone_id` (`null`). Odpoveď 201 alebo 200 je `{"thread": {"id": "<uuid>", …}}`; rovnaký
`slug` a `subject` vráti to isté vlákno.

| Účel | `slug` | `subject` | `kind` |
|---|---|---|---|
| jedna otázka podpory | `podpora-<uuid4>` | `Podpora` | `incident` |
| vydania | `vydania` | `Vydania` | `discussion` |
| technický stav | `stav` | `Technický stav` | `discussion` |
| jeden návrh | `navrh-<uuid4>` | `Návrh` | `discussion` |
| jeden poznatok | `poznatok-<uuid4>` | `Poznatok` | `discussion` |
| jeden balík | `balik-<uuid4>` | `Balík` | `discussion` |

Predmet vlákna je vždy text z tabuľky. Nedá sa vymazať, preto do neho nikdy nepatrí obsah otázky.

Vlákna `vydania` a `stav` sa neuzatvárajú nikdy. Ostatné sa po 30 dňoch bez správy označia za vyriešené a znova sa
otvoriť nedajú. Správa do vyriešeného vlákna vráti 409 `thread_closed`; klient vtedy založí nové vlákno s novým `slug`,
pôvodný `slug` by vrátil to isté uzavreté.

## Obsah tela
- `request` má presne `subject`, `action`, `params`, `needs_approval` (vždy `false`) a `text`.
- `response` má presne `subject`, `status` (`ok`, `error`, `denied`), `result` a `text`; `reply_to` je povinné.
- `subject` má 1 až 200 znakov, `text` najviac 32 768 bajtov alebo je `null`. Prílohy nie sú.

Všetky polia v tabuľke sú povinné, kde je dovolené `null`, posiela sa `null`. Neznáme, chýbajúce alebo nesprávne pole
Redimo ID odmietne (422 `params_invalid`, meno poľa je v `field`).

| Tvar | Pravidlo |
|---|---|
| `verzia`, `z_verzie`, `najstarsia`, `pre_verziu`, `vo_verzii` | `^20[0-9]{2}\.(1[0-2]\|[1-9])\.[0-9]{1,4}$`, vývojová verzia sa neposiela |
| `kod` | `^[a-z0-9._-]{1,64}$` |
| `modul`, `krok`, `zostava` | `^[a-z0-9-]{1,40}$` |
| `cas` | `RRRR-MM-DDThh:mm:ssZ` |
| `odtlacok`, `odtlacok_supisu` | `^[0-9a-f]{64}$` |

| Akcia | Odosiela | Vlákno | Polia (`params`, pri odpovedi `result`) |
|---|---|---|---|
| `podpora.otazka` | domácnosť | `podpora-…` | `verzia`; `modul`; `krok` alebo `null`; `kod` alebo `null`; `zavaznost`: `nefunguje`, `obmedzene`, `otazka`; `skusane`: 0 až 10 viet po 1 až 200 znakov; `zaznam`: 0 až 50 položiek presne `{cas, modul, kod}` |
| `podpora.odpoved` | Redimo, `response` na otázku | to isté | `stav`: `vyriesene`, `treba_viac`, `prevzal_clovek`; `navod`: názov súboru `^[A-Z0-9-]{1,60}\.md$` alebo `null`; `verzia` alebo `null` |
| `vydanie.oznam` | Redimo | `vydania` | `verzia`; `zavaznost`: `bezna`, `dolezita`, `bezpecnostna`; `najstarsia`; `odtlacok_supisu`; `zmeny`: 1 až 10 viet po 1 až 300 znakov |
| `vydanie.vysledok` | domácnosť | `vydania` | `verzia`; `z_verzie`; `vysledok`: `nasadena`, `vratena`, `odmietnuta`; `kod` alebo `null`; `trvanie_s`: 0 až 86 400 |
| `stav.technicky` | domácnosť | `stav` | `verzia`; `zostava`; `moduly`: 0 až 40 položiek; `kontroly`: 0 až 60 položiek presne `{krok, ok, kod}`, `kod` smie byť `null`; `miestnosti`: 0 až 200; `zariadenia`: 0 až 5 000 |
| `poznatok.ponuka` | obe strany | `poznatok-…` | `nazov`: 1 až 120 znakov; `modul`; `verzia`; `druh`: `navod`, `skusenost`. Poznatok je v `text`. |
| `navrh.novy` | domácnosť | `navrh-…` | `nazov`: 1 až 120 znakov; `modul`; `komu_pomoze`: 1 až 300 znakov |
| `balik.ponuka` | domácnosť | `balik-…` | `nazov`: 1 až 120 znakov; `modul`; `verzia`: `^[0-9]{1,4}(\.[0-9]{1,4}){2}$`; `pre_verziu`; `odtlacok`; `velkost`: 1 až 2 097 152; `suhlas`: verzia podmienok `^[0-9]{1,3}(\.[0-9]{1,3})?$`; `uviest_meno`: áno alebo nie, nikdy meno |
| `balik.stav` | Redimo | `balik-…` | `odtlacok`; `stav`: `karantena`, `posudenie`, `vrateny`, `zaradeny`; `kod` alebo `null`; `vo_verzii` alebo `null` |
| `ping` | obe strany | ktorékoľvek | `{}`; odpoveď `{"pong": true, "last_seq": <posledné súvislé prijaté číslo>}`, celé číslo od 0 do 2^53 − 1 |

- Odpoveď nemá pole `action`. Druh určuje tvar `result`: s `pong` je to odpoveď na `ping`, inak odpoveď podpory.
- Na jednu otázku smie prísť viac odpovedí, napríklad `prevzal_clovek` a neskôr `vyriesene`. Doplnenie otázky ide do
  toho istého vlákna.
- Na `ping` odpovie klient sám, s `agent` = `null`, najviac raz za 10 minút. Odpoveď nenesie žiadny údaj o domácnosti.

## Kontrola pred odoslaním
1. Tvar a polia podľa tejto kapitoly.
2. Osobné údaje a tajomstvá. Zachytí aj mená ľudí, miestností a strojov z profilu, každý názov entity
   (`druh.nazov`) a každé meno končiace na `.local`, `.lan` alebo `.home`.
3. Polia `odtlacok` a `odtlacok_supisu` s presným tvarom sa z kontroly vynechajú, náhodné číslice v nich vyzerajú ako
   telefón. Do `subject` ani `text` odtlačok nepatrí a klient ho tam odmietne.
4. Záznam chyby je len čas, modul a kód. Hlásenia programov, adresy, cesty a názvy zariadení neodchádzajú.
5. Schválenie človekom presne v tom znení, ktoré odíde.

## Prijatie správy
`GET /inbox` vráti `{"deliveries": [{"delivery_id", "project", "accepted_at", "attempt", "lease_until", "meta",
"envelope"}], "more": true}`. `meta` nie je podpísané a nič sa z neho nepoužije. Potvrdenie sa posiela na `delivery_id`.

Overenie v tomto poradí, prvý neúspech končí:
1. Obálka má presne svoje polia, inak `rejected` s dôvodom `schema`.
2. `from` je `redimo-podpora`, inak `unknown_sender`. Zneplatnený `kid`: `unknown_key`. `kid` mimo vydania: nič
   nepotvrdiť, upozorniť človeka.
3. `project` je kód domácnosti a `to` je `side:client` alebo `agent:<jej agent>`, inak `unknown_recipient`.
4. `body_sha256` a podpis sedia, inak `body_hash` alebo `signature`.
5. Známe `id` s rovnakými `from`, `to`, `type`, `reply_to` a `body_sha256`: znova potvrdiť, druhýkrát nespracovať,
   číslo rátať za prijaté. Iné `ts`, `thread`, `seq`, `kid` a podpis nevadia. Známe `id` s iným obsahom: `replay`.
6. `ts` najviac 10 minút v budúcnosti a 30 dní dozadu, inak `too_old`.
7. `seq` nadväzuje. Vyššie číslo je medzera, už prijaté číslo s novým `id` je `replay`.
8. Telo a polia podľa kapitoly Obsah tela, inak `schema`. Číslo sa tým spotrebuje.
9. Uložiť, až potom potvrdiť `{"state": "delivered"}`. Odmietnutie je `{"state": "rejected", "reason_code": "…"}`.

Povolené dôvody: `signature`, `body_hash`, `schema`, `replay`, `too_old`, `unknown_sender`, `unknown_key`,
`unknown_recipient`, `policy`, `dlp`, `paused`, `other`. Rovnaké potvrdenie sa dá zopakovať. Chyba jednej správy
nezastaví ostatné v dávke.

## Medzery v číslovaní
1. Správu za medzerou uložiť a potvrdiť, ale nespracovať.
2. Spýtať sa `GET /gaps?project={kód}&from=redimo-podpora&after={n}&before={m}`. `n` je posledné spracované číslo
   (0, ak žiadne), `m` prvé prijaté za medzerou, rozsah najviac 10 000 čísel. Odpoveď:
   `{"from": "redimo-podpora", "after": 16, "before": 40, "gaps": [{"first": 17, "last": 18, "reason": "expired"}]}`.
   Rozsahy sú vrátane krajných čísel, zoradené a neprekrývajú sa.
3. Vysvetlené čísla preskočiť a pokračovať, človek nemusí nič robiť:

   | Dôvod | Význam |
   |---|---|
   | `expired` | 30 dní nevyzdvihnutá |
   | `erased` | text vymazaný pred doručením |
   | `quarantined` | podpísaná zneplatneným kľúčom |
   | `delivered` | domácnosť ju už potvrdila; po obnove zo zálohy jej obsah nemá a zapíše si to do denníka |
   | `rejected` | domácnosť ju už odmietla |
   | `skipped` | číslo sa po obnove zo zálohy nepoužilo a už sa nepoužije |

4. Číslo, ktoré v odpovedi chýba, ešte môže prísť. Podržať ho a po hodine upozorniť človeka. Preskočiť ho smie len on.

Oznam o vydaní, ktorý sa stratil, nahradí denné čítanie zoznamu vydaní.

## Obnova zo zálohy
Zo zálohy sa môže vrátiť domácnosť, Redimo ID aj obe strany naraz. Zosúladia sa samy, ukáže to odpoveď
409 `seq_conflict` a číslo `expected_seq` v nej.

**Obnovená bola domácnosť** (`expected_seq` je vyššie než naše). Klient číslo prevezme a pokračuje. Správy od Redima,
ktoré už raz potvrdila, sa preskočia podľa kapitoly Medzery v číslovaní.

**Obnovené bolo Redimo ID** (`expected_seq` je nižšie než naše):
1. Klient pošle znova uložené správy od tohto čísla, po jednej a v pôvodnom poradí. `id`, `seq` a telo sa nemenia,
   nový je len `ts`, podpis a prípadne vlákno. Človek ich znova neschvaľuje, znenie je to isté.
2. Nové správy počkajú, kým sa to neskončí. Postup je v databáze, reštart ani výpadok ho nezruší. Keď Redimo ID počas
   toho obnovia ešte raz, klient sa vráti k nižšiemu číslu.
3. 200 `duplicate` aj 409 `duplicate_conflict` znamenajú, že správa tam už je. Pokračuje sa ďalšou.
4. Ak text správy už nemáme alebo ho Redimo ID teraz odmietne, jej číslo obsadí `ping` s novým `id`. Ak podpora pôvodnú
   správu pozná, odmietne ho ako `replay` a je to v poriadku.
5. Ak je `expected_seq` nižšie než najstaršia uložená správa, klient zastaví rad a upozorní človeka. Číslo posunie
   človek na strane Redimo ID. Keď číslovanie posunie uprostred posielania, zvyšné správy idú s tým istým `id` pod
   vyššími číslami.
6. Limity platia aj tu, pri 429 klient počká podľa `retry_after`. Výnimka je hodinový limit `stav.technicky`, ten Redimo
   ID 72 hodín po obnove nepoužije.
7. Na konci dostane človek jednu vetu, že sa kanál zosúladil. Robiť nemusí nič.
8. Stratu zistí aj strana, ktorá mlčí: keď 24 hodín nič neposlala, pošle raz poslednú odoslanú obálku bez zmeny. 200 znamená, že ju Redimo
   ID má. `ts_out_of_window`, `seq_conflict`, `thread_unknown`, `thread_closed` alebo `reply_invalid` znamená, že nie, a pokračuje sa bodom 1.

Po znova prijatej `balik.ponuka` beží nových 24 hodín na nahratie balíka.

## Čo robiť pri chybe
Tvar chyby je `{"error", "message", "field"?, "rules"?, "retry_after"?, "expected_seq"?, "request_id"}`.

| Odpoveď | Čo spraví klient |
|---|---|
| 401 `invalid_token` | raz si vyžiada nový token |
| 403, 404 | podrží rad, skúša s odstupom do 15 minút, človeku to povie raz |
| 403 `channel_paused`, `role_forbidden`, `gateway_inactive`, `agent_inactive` | to isté, ale človeku povie dôvod z `GET /me` |
| 409 `seq_conflict`, `expected_seq` je vyššie než naše | domácnosť bola obnovená zo zálohy: prevezme číslo, podpíše nanovo s tým istým `id`, povie to človeku |
| 409 `seq_conflict`, `expected_seq` je nižšie | obnovené bolo Redimo ID: pošle znova uložené správy od tohto čísla, nové počkajú; po skončení to povie človeku |
| 409 `seq_conflict`, `expected_seq` je nižšie než najstaršia uložená správa | zastaví rad a upozorní človeka |
| 200 `duplicate`, 409 `duplicate_conflict` | správa s týmto `id` tam už je: označí ju za odoslanú a pokračuje ďalšou |
| 409 `thread_closed` | založí nové vlákno s novým `slug` a podpíše obálku znova s tým istým `id` a `seq`, raz |
| 422 `thread_unknown` | založí to isté vlákno znova a podpíše obálku s tým istým `id` a `seq`, raz |
| 422 `ts_out_of_window` | správa čakala viac než 10 minút: podpíše znova s novým `ts`, tým istým `id` a `seq`; druhýkrát za sebou upozorní na hodiny počítača |
| 422 `reply_invalid` | druhá strana ešte nemá správu, na ktorú odpovedáme: skúša znova s odstupom do 15 minút, číslo ani poradie nemení, po hodine to raz povie človeku |
| 422 `params_invalid`, `dlp_rejected`, `action_unknown`, 413 | správu označí za odmietnutú, číslo použije ďalšia; dôvod ukáže človeku |
| 422 `signature_invalid`, `body_hash_mismatch`, `key_invalid`, 507 | zastaví rad a upozorní človeka |
| 429 | počká podľa `retry_after` |
| 503 alebo žiadna odpoveď | opakuje tú istú obálku s odstupom do 15 minút |

## Limity
| Čo | Limit |
|---|---|
| pokusy o správy a vlákna spolu | 240 za hodinu |
| prijaté správy agenta | 30 za hodinu |
| správy v projekte oboma smermi | 200 za deň |
| nové vlákna | 20 za deň, otvorených najviac 200 |
| `stav.technicky` | 1 za hodinu |
| balíky | 3 za deň, najviac 5 naraz v karanténe |
| `GET /inbox` | 1 za 10 s; klient sa pýta každých 30 s s náhodným posunom do 5 s |
| `GET /gaps` | 1 za 60 s |

Prekročenie vráti 429 a `retry_after` v sekundách. Limity platia aj pri opätovnom posielaní po obnove zo zálohy.

## Balík s kódom
1. Klient pošle `balik.ponuka` s odtlačkom a veľkosťou. Podpis správy tým kryje aj obsah balíka.
2. Do 24 hodín nahrá archív: `PUT /packages/{odtlačok}`, `Content-Type: application/gzip`, povinná `Content-Length`.
   Balík je jeden `.tar.gz` do 2 MiB, najviac 200 súborov, bez odkazov.
3. Odpoveď je 201 alebo 200 so stavom, inak 404 (chýba prijatá ponuka), 413, 422 `package_invalid` alebo 429.

Redimo ID balík nerozbalí a nespustí. Obsah sa kontroluje v izolovanom stroji bez siete, výsledok má prísť ako `balik.stav`, program podpory ho zatiaľ neposiela.

## Výmaz
Výmaz spúšťa majiteľ v portáli. Zmaže sa text správ v oboch smeroch, ostane čas, číslo, druh, odtlačok a podpis.
Nedoručená vymazaná správa sa objaví medzi medzerami ako `erased`. Výmaz platí aj po obnove zo zálohy: vymazanú správu
poslanú znova Redimo ID prijme bez textu a nedoručí.
