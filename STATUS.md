# STATUS — knowledge-workflows 0.2.0

Implementierungsplan: Memo 23 im Konzeptprojekt `K-Knowledge/KR-Rules/KRW-Workflows`, freigegeben von iHux am 2026-12-17 (Memo 24). Stand von 0.1.0: Tag `v0.1.0-rc5`.

| # | Teilziel | Stand | Ergebnis |
|---|---|---|---|
| T1 | Baumformat lesen und prüfen, `examples/` umgestellt | ☑ | rc1; 46 Unit-Tests (28 laufen, 18 bis T2/T3 übersprungen); `start`/`event` melden bis T2 Exit 2 |
| T2 | Ausführung des Baums: Pfad, Schleifen, `when`, Fortgang, Ablehnung | ☑ | rc2; 50 Unit-Tests (45 laufen, 5 bis T3 übersprungen); `call` und `--parent` melden bis T3 Exit 2 |
| T3 | Aufruf, Rückkehr, Läufe von 0.1.0 | ☑ | rc3; 49 Unit-Tests, keiner übersprungen |
| T4 | `tree` als Text und JSON | ☑ | rc4; 55 Unit-Tests |
| T5 | Regel mit Commit der Laufdateien, README, `anja-pruefen` | ☑ | rc5; Regel und README für den Baum; `anja-pruefen` ohne Befund; A12–A14 headless (KRW Memo 29) |
| T6 | Abnahme als Probe, `Report.md` | ☑ | rc5 abgenommen ohne Befund (KRW Memo 30, `@Plan/Report.md` 2.0) |
| S1 | Ticket `2026-12-20-0047`: Läufe im Projekt der Session (Rapid Prototyping `rp-2026-12-20-01`) | ☑ | rc6; 58 Unit-Tests |
