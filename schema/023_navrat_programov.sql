-- Starý výpis číta zariadenia cez SELECT *. Tieto stĺpce má čítať len program,
-- ktorý si ich výslovne vypýta. Hodnoty aj práva na pomenované stĺpce ostávajú.
ALTER TABLE aplikacia_zariadenia
  MODIFY COLUMN IF EXISTS zamok varchar(200) INVISIBLE DEFAULT NULL,
  MODIFY COLUMN IF EXISTS pin varchar(120) INVISIBLE DEFAULT NULL,
  MODIFY COLUMN IF EXISTS pin_komu varchar(1000) INVISIBLE DEFAULT NULL,
  MODIFY COLUMN IF EXISTS pin_oznam varchar(1000) INVISIBLE DEFAULT NULL,
  MODIFY COLUMN IF EXISTS pin_pokusy varchar(500) INVISIBLE DEFAULT NULL,
  MODIFY COLUMN IF EXISTS oznamit tinyint(1) NOT NULL INVISIBLE DEFAULT 0,
  MODIFY COLUMN IF EXISTS prijali text INVISIBLE DEFAULT NULL,
  MODIFY COLUMN IF EXISTS pozval varchar(22) INVISIBLE DEFAULT NULL;
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (23,'Ochrana výpisu pri návrate programov');
