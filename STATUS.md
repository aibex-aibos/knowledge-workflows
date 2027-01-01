# knowledge-workflows 0.7.0 — Stand

Rapid Prototyping, Lauf `rp-2027-01-01-02` im Konzeptprojekt KRW-Workflows; je Sprint ein Teilziel. Zielstapel und Basis nach Spec 02, § 17 *Ziele und Basis* (KRW, Memo 57; Ticket `2027-01-01-1934`), Prüfschritte in Spec 09 *Abnahme 0.7.0*.

| # | Teilziel | Spec 02 | Prüfung | Stand | Ergebnis |
|---|---|---|---|---|---|
| S1 | Absicht 0.7.0 (Intent 7.0) | — | — | ☑ | KRW `e46e9d4`, Memo 56 |
| S2 | Spec Zielstapel und Basis (F81–F84) | § 17 | — | ☑ | KRW `ffb1d8a`, Memo 57 |
| T1 | Zielstapel: `goals` in `state.json` (fehlt = leer); `goal push`, `replace`, `pop`, `reset` mit `--kind`, `--ref`; `goal get` (Text und `--json`, auch mit `--project`); Fehler `no goal`, `instance … is done`; Protokoll `goal-*`, `move: goal` | §§ 4, 8, 11, 17 (*Zielstapel*) | A34 (Teil Ziele), A35 (Ziele), A36; Unit-Tests | ☑ | `v0.7.0-rc1`; Unterbefehl `goal push/replace/pop/reset/get`, `goals` in `state.json`, 133 Unit-Tests |
| T2 | Basis: `start --base`; Prüfung von `repo` und `commit`; `base tag --repo`; `base advance --base`; `base` in `status --json` und `goal get --json`; Protokoll `base-*`, `move: base` | §§ 4, 8, 11, 17 (*Basis*) | A34 (Teil Basis), A35 (Basis); Unit-Tests | ☑ | `v0.7.0-rc2`; `start --base`, `base tag/advance`, `repo` normalisiert, 138 Unit-Tests |
| T3 | Anzeige und Abbruch: Vorschau von `abort` mit `=> plan: base …` und `=> plan: tag …`; `--confirm` leert `goals`, `base` bleibt; `tree` mit Ziel in der Kopfzeile und `goals`, `base` im JSON | §§ 4 (*abort*), 9 | A34 (Vorschau, `tree`), A26 unverändert; Unit-Tests | ☑ | `v0.7.0-rc3`; Vorschau mit Basis und Tags, `--confirm` leert `goals`, `tree` mit Ziel; Verlauf ohne Zeilen `goal`/`base`, 143 Unit-Tests |
| T4 | Regel *Workflow-Engine* (Abschnitt *Ziele und Basis*: wann `push`, `replace`, `pop`, `reset`, Start-Commit, `base tag`, `advance`, Zurückrollen nach Rückfrage) und README; Läufer `abnahme3.py` um A34–A36 über den Kernel; README in Endform | § 12 | A1–A36 | ☑ | `v0.7.0-rc4`; Regel Abschnitt *Ziele und Basis*, README in Endform, `abnahme3.py` mit A34–A36, 143 Unit-Tests |
