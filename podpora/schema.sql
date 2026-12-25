-- Sklad strany Redima (SQLite): jeden súbor na domácnosť a jeden na bránu, všetky s rovnakými tabuľkami.
-- Tabuľky kanal_* majú tie isté stĺpce ako schema/002_kanal.sql, lebo s nimi pracuje ten istý program. Zhodu stráži
-- testy/test_podpora.py. Časy sú v UTC ako text RRRR-MM-DD hh:mm:ss. Prázdny text '{}' znamená, že bol vymazaný.
CREATE TABLE IF NOT EXISTS kanal_vlakna (
  slug TEXT PRIMARY KEY,
  id TEXT,
  predmet TEXT NOT NULL,
  druh TEXT NOT NULL,
  zalozene TEXT
);
CREATE INDEX IF NOT EXISTS ix_vlakna_id ON kanal_vlakna (id);

CREATE TABLE IF NOT EXISTS kanal_odchadzajuce (
  id TEXT PRIMARY KEY,
  akcia TEXT NOT NULL,
  telo TEXT NOT NULL CHECK (json_valid(telo)),
  telo_sha256 TEXT NOT NULL,
  vlakno TEXT NOT NULL,
  odpoved_na TEXT,
  stav TEXT NOT NULL DEFAULT 'navrh' CHECK (stav IN ('navrh','schvalena','odosiela','odoslana','odmietnuta')),
  schvalene_sha256 TEXT,
  schvalil TEXT,
  schvalene TEXT,
  seq INTEGER UNIQUE,
  obalka TEXT CHECK (obalka IS NULL OR json_valid(obalka)),
  chyba TEXT,
  vlakno_vymenene INTEGER NOT NULL DEFAULT 0,
  caka_od TEXT,
  vytvorene TEXT NOT NULL,
  odoslane TEXT
);
CREATE INDEX IF NOT EXISTS ix_odchadzajuce_stav ON kanal_odchadzajuce (stav, vytvorene);
CREATE INDEX IF NOT EXISTS ix_odchadzajuce_odoslane ON kanal_odchadzajuce (odoslane);
CREATE INDEX IF NOT EXISTS ix_odchadzajuce_odpoved ON kanal_odchadzajuce (odpoved_na);

CREATE TABLE IF NOT EXISTS kanal_prijate (
  id TEXT PRIMARY KEY,
  seq INTEGER NOT NULL,
  akcia TEXT NOT NULL,
  telo TEXT NOT NULL CHECK (json_valid(telo)),
  vlakno TEXT NOT NULL,
  odpoved_na TEXT,
  stav TEXT NOT NULL DEFAULT 'ulozena' CHECK (stav IN ('ulozena','spracovana','odmietnuta')),
  dovod TEXT,
  obsah_sha256 TEXT NOT NULL,
  prijate TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_prijate_seq ON kanal_prijate (seq);
CREATE INDEX IF NOT EXISTS ix_prijate_prijate ON kanal_prijate (prijate);
CREATE INDEX IF NOT EXISTS ix_prijate_vlakno ON kanal_prijate (vlakno, akcia, seq);

CREATE TABLE IF NOT EXISTS kanal_prud (
  projekt TEXT PRIMARY KEY,
  dalsie_seq INTEGER NOT NULL DEFAULT 1,
  posledne_prijate INTEGER NOT NULL DEFAULT 0,
  zastavene TEXT,
  medzera_od TEXT,
  zosuladit_do INTEGER,
  kluc_redima TEXT
);

-- Podpora balíky neponúka, tabuľka je tu prázdna: spoločný klient kanála sa do nej pozerá v každom cykle.
CREATE TABLE IF NOT EXISTS kanal_baliky (
  odtlacok TEXT PRIMARY KEY,
  doplnok TEXT NOT NULL,
  sprava TEXT NOT NULL UNIQUE,
  podmienky_sha256 TEXT NOT NULL,
  stav TEXT NOT NULL DEFAULT 'caka',
  prijatie TEXT,
  kod TEXT,
  zmenene TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kanal_pokusy (
  id INTEGER PRIMARY KEY,
  druh TEXT NOT NULL,
  cas TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pokusy_druh ON kanal_pokusy (druh, cas);

CREATE TABLE IF NOT EXISTS kanal_upozornenia (
  kluc TEXT PRIMARY KEY,
  text TEXT NOT NULL
);

-- Kľúče domácnosti, ktoré už nikdy neprijmeme; riadky sa nemažú.
CREATE TABLE IF NOT EXISTS kanal_zneplatnene_kluce (
  kid TEXT PRIMARY KEY,
  zistene TEXT NOT NULL
);

-- `agent`: meno nášho agenta v projekte, kým je kanál domácnosti otvorený, inak prázdne.
-- `obnovene`: kedy sme zistili, že tento súbor je zo staršej zálohy; na skoršie otázky už mohla odísť odpoveď.
-- `vydana-<id>`: kedy otázku naposledy dostal agent. `vybavena-<id>`: kedy ju človek uzavrel bez odpovede.
CREATE TABLE IF NOT EXISTS podpora_stav (
  kluc TEXT PRIMARY KEY,
  hodnota TEXT NOT NULL
);
