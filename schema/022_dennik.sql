SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `dom_dennik` (
  `beh` varchar(64) NOT NULL,
  `cas` bigint NOT NULL,
  `druh` varchar(32) NOT NULL,
  `izba` varchar(64) NOT NULL,
  `pocet` int unsigned NOT NULL,
  `automatizacia` varchar(100) NOT NULL,
  `preco` varchar(120) NOT NULL,
  PRIMARY KEY (beh, druh, izba),
  KEY (cas)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `aplikacia_kalendar` (
  `osoba` varchar(22) NOT NULL PRIMARY KEY,
  `profil` varchar(24) NOT NULL,
  `entita` varchar(255) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE OR REPLACE VIEW skupina_kalendar AS
SELECT k.osoba, k.profil, k.entita FROM aplikacia_kalendar k
JOIN aplikacia_ludia l ON l.osoba=k.osoba AND l.profil=k.profil
WHERE NOT EXISTS (SELECT 1 FROM aplikacia_ludia x WHERE x.profil=k.profil AND x.osoba<>k.osoba);

CREATE TRIGGER IF NOT EXISTS dom_pridanie AFTER INSERT ON aplikacia_zariadenia
FOR EACH ROW INSERT INTO portal_zmeny (kto, typ, ruka, ciel, polia)
VALUES ('pozvanka', 'pridanie zariadenia', 'aplik', NEW.id, COALESCE(NEW.osoba,'tablet'));

ALTER TABLE aplikacia_zariadenia ADD COLUMN IF NOT EXISTS odhlasil varchar(10) DEFAULT NULL;

CREATE TRIGGER IF NOT EXISTS dom_odhlasenie AFTER UPDATE ON aplikacia_zariadenia
FOR EACH ROW INSERT INTO portal_zmeny (kto, typ, ruka, ciel, polia)
SELECT IF(NEW.odhlasil IS NULL,'spravca','telefon'), 'odhlásenie zariadenia', 'aplik', NEW.id, COALESCE(NEW.odhlasil,'spravca')
WHERE OLD.odhlasene IS NULL AND NEW.odhlasene IS NOT NULL;

-- Členstvá sa už zapisujú s podpisom. Do prehľadu patria len listiny vlastného domu.
CREATE OR REPLACE VIEW dom_zmeny AS
SELECT kedy, kto, typ, ciel, polia FROM portal_zmeny WHERE ruka IN ('profil','aplik')
UNION ALL
SELECT STR_TO_DATE(JSON_VALUE(listina,'$.kedy'),'%Y-%m-%dT%H:%i:%sZ'),
 JSON_VALUE(listina,'$.kto'), 'členstvo', JSON_VALUE(listina,'$.osoba'),
 CONCAT(JSON_VALUE(listina,'$.uloha'),' ',JSON_VALUE(listina,'$.stav'))
FROM aplikacia_listiny WHERE JSON_VALUE(listina,'$.uloha') IS NOT NULL
ORDER BY kedy DESC LIMIT 200;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (22,'Denník domu a osobné kalendáre');
