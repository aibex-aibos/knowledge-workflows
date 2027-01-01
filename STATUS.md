# knowledge-workflows 0.6.0 — Stand

Rapid Prototyping, Lauf `rp-2027-01-01-01` im Konzeptprojekt KRW-Workflows; je Sprint ein Teilziel. Arbeitsweisen nach Spec 08 *Arbeitsweisen* (KRW, Memo 48), Prüfschritte in Spec 07 *Abnahme 0.6.0*.

| # | Teilziel | Spec 08 | Prüfung | Stand | Ergebnis |
|---|---|---|---|---|---|
| S1 | `abort`: aktiven Lauf abbrechen (Ticket `2027-01-01-0149`) | — | A26 | ☑ | `v0.6.0-rc2`; Unterbefehl `abort --instance … [--reason …] [--confirm]` (Vorschau ohne Schalter; rc1 mit `--plan`/`--yes` scheiterte am Kernel, Befund B8), 99 Unit-Tests |
| T1 | Laden und Zeigen: Chat-Kennung, `modes.yaml` finden und prüfen, Zustand `.aibos/modes/<chat>.json` mit `.gitignore`, Neuladen, `modes show` (Text und `--json`) | §§ 2, 3, 4, 7 | A27, A32; Unit-Tests | ☑ | `v0.6.0-rc3`; `modes show` (Text, `--json`), 108 Unit-Tests |
| T2 | Aktiv und Ende: `start` schreibt `chat` und macht die Arbeitsweise aktiv; Ende, Rückkehr und `abort` führen zur Vorgabe; Abgleich in `show`; `modes set --active/--done` | §§ 5, 6 (`set`) | A29, A31; Unit-Tests | ☑ | `v0.6.0-rc4`; `start` mit `chat`, Ende/Rückkehr/`abort` zur Vorgabe, Abgleich, `modes set`; 118 Unit-Tests |
| T3 | Klick: `modes click` mit `chat`, `--menu`, `command` (ohne Shell, feste Argumente, 60 s, 20000 Zeichen), `enabled: false`, Hinweis `running` (F63) | § 6 (`click`) | A28, A30; Unit-Tests | ☑ | `v0.6.0-rc5`; `modes click` mit `chat`, `--menu`, `command`, `running`; 126 Unit-Tests |
| T4 | Regel *Workflow-Engine* (Abschnitt *Arbeitsweisen*) und README; Läufer `abnahme3.py` mit A27–A32 über den Kernel, A33 headless; README in Endform | § 8 | A27–A33 | ☑ | `v0.6.0-rc6`; Regel mit Abschnitt *Arbeitsweisen*, README in Endform, Läufer `abnahme3.py` (A26–A32) und `a33.py` (A33) |
