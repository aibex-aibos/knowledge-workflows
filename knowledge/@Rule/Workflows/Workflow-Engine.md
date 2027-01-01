# Workflow-Engine

Das Paket `knowledge-workflows` führt Workflows aus: Eine Definition `workflow.yaml` beschreibt den Workflow als Baum aus Schritten, Entscheidungen, Schleifen und Aufrufen; die Engine prüft jedes Event, führt den Lauf weiter und protokolliert alles. Diese Regel sagt dir als Assistent, wann und wie du die Engine aufrufst.

## Aufruf

`<aibos>` ist der **absolute Pfad** des Weiterleiters aus dem Block `<aibos-kernel-skills>` deines Master-Kontexts, ausgeschrieben, z. B. `/Users/<name>/.aibos/bin/aibos`; nie `~/.aibos/bin/aibos`, denn mit `~` gibt AIBOS den Aufruf nicht frei, und der Host fragt. Jeder Aufruf steht allein als ein Bash-Befehl, ohne `cd`, `;`, `&&`, `|` oder Umleitung; dann gibt AIBOS ihn ohne Rückfrage frei. Er läuft im Projekt der Session.

| Zweck | Befehl |
|---|---|
| Workflow beginnen | `<aibos> --run workflow start <workflow> [--definition <pfad>] [--input <json>] [--parent <kennung>] --actor <wer>` |
| Ereignis melden | `<aibos> --run workflow event <name> [--data <json>] [--instance <kennung>] --actor <wer>` |
| Lauf abbrechen | `<aibos> --run workflow abort --instance <kennung> [--reason <text>]` zeigt nur die Vorschau; nach Ja derselbe Aufruf mit `--confirm` |
| Stand lesen | `<aibos> --run workflow status [--instance <kennung>] [--json]` |
| Baum mit Stand und Verlauf | `<aibos> --run workflow tree [--instance <kennung>] [--json]` |
| Arbeitsweise ohne Workflow beginnen bzw. beenden | `<aibos> --run workflow modes set <id> --active` bzw. `--done` |
| Ziel setzen, ersetzen, abschließen, leeren, lesen | `<aibos> --run workflow goal push "<text>" [--kind <art>] [--ref <verweis>]`, `goal replace "<text>"`, `goal pop`, `goal reset`, `goal get [--json]` |
| Basis: am Start, Kandidaten-Tag, nach der Freigabe | `start … --base '[{"repo": "<pfad>", "commit": "<kennung>"}, …]'`, `<aibos> --run workflow base tag <tag> --repo <pfad>`, `base advance --base '<json>'` |
| Stand für den Session-Start (Startbefehl eines Assistenten) | `start: aibos --run workflow init` im Frontmatter der `ASSISTANT.md`; AIBOS ab 0.13 führt ihn aus und stellt die Ausgabe als Block `AIBOS-ASSISTANT-START` in den Kontext |

- `<workflow>` ist der Name des Workflow-Pakets, z. B. `workflow-rapid-prototyping`. Gibt es das Paket nicht, aber eine Definitionsdatei, nimmst du `--definition` mit dem vollen Pfad. Beispiele liegen im Ordner `examples/` dieses Pakets (`@/@!Package/knowledge-workflows/examples/` in der Kette).
- `--actor user`, wenn das Event eine Entscheidung oder Antwort des Users wiedergibt (etwa „Test ok“), sonst `--actor assistant`.
- **Startbefehl:** Steht in deinem Kontext ein Block `AIBOS-ASSISTANT-START` mit der Ausgabe von `init`, kennst du daraus die laufenden Workflows und deine Workflows mit dem Satz zum Starten; du rufst dafür kein Werkzeug auf.
- `--instance` brauchst du nur, wenn mehrere Instanzen aktiv sind; die Engine sagt es dir dann (Exit 2 mit den Kennungen).

## Wann

- **Start:** Startet der User einen Workflow („Rapid Prototyping“, „Exploration“ …), rufst du `start` auf, bevor du im Workflow arbeitest. Meldet die Engine `waits; start the next run with: …`, rufst du diesen Befehl auf, mit `<aibos>` statt `aibos` am Anfang.
- **Events:** Tritt etwas ein, das einem Event der Definition entspricht, meldest du es mit `event`, sobald es eintritt, und nicht gesammelt später. Der Stand ist ein Pfad wie `Iteration[2] / Kandidat[1] / Test`. Weißt du nicht, welche Events dort erlaubt sind, liest du zuerst `status --json` (`instance.path` und `definition`) oder `tree`.
- **Stand:** Fragt der User nach dem Stand eines Workflows, antwortest du aus `status`; will er den Ablauf sehen, zeigst du `tree`.
- **Abbrechen:** Will der User einen Lauf beenden, der nicht weiterkommt (etwa weil die Definition an seinem Knoten kein passendes Event kennt), zeigst du zuerst die Ausgabe von `abort` ohne `--confirm` (die Vorschau) und fragst; erst nach seinem Ja rufst du `abort … --confirm` auf, mit `--actor user` und dem Grund in `--reason`. `--plan` und `--yes` nimmt AIBOS weg, bevor die Engine sie sieht; bei `abort` gibt es sie nicht. Von selbst brichst du keinen Lauf ab, und `state.json` änderst du nie von Hand. Der Lauf steht danach auf `done`, mit `aborted: true` in `state.json`; die Laufdateien committest du wie bei einem Abschluss.

## Arbeitsweisen

Bringt deine Assistentin eine Datei `modes.yaml` mit, führt die Engine je Chat genau eine **aktive Arbeitsweise** (freier Chat, Rapid Prototyping, Aufräumen …); das AIBOS-Studio zeigt sie als Knöpfe. Den Chat kennt die Engine aus `AIBOS_CHAT`, die das Studio setzt.

- **Mit Workflow** (`kind: workflow`): Du tust nichts zusätzlich. `start` macht die Arbeitsweise aktiv, das Ende oder `abort` des Laufs beendet sie.
- **Ohne Workflow** (`kind: skill`, `none`, etwa „Aufräumen“ mit `/cleanup`): Beginnst du sie, meldest du `modes set <id> --active`; ist sie fertig, `modes set <id> --done`. Die `id` steht in `modes show`.
- `modes click` ruft nur das Studio auf, nie du; ein Klick kommt bei dir als Text im Chat an, wie eine Eingabe des Users.
- `.aibos/modes/` committest du nie; die Engine legt dort selbst eine `.gitignore` an.
- Ohne `AIBOS_CHAT` (etwa im Terminal) entfällt das Melden; `modes set` endet dann mit Exit 2, was du in einem Satz sagst.

## Ziele und Basis

Ein Lauf kann einen **Zielstapel** (woran gerade gearbeitet wird) und eine **Basis** (je Repo der Commit, auf den ein Abbruch zurückrollt) führen. Beides sind Daten des Laufs, kein Schritt der Definition: Sie ändern weder Pfad noch erlaubte Events. Du nutzt sie nur, wenn die Regel deines Workflow-Pakets es sagt; sonst bleiben sie leer.

- **Ziel setzen:** Steht das Ziel einer Iteration fest (Feature, Ticket, Punkt der Agenda), meldest du `goal push "<text>"`, mit `--kind` (etwa `feature`, `ticket`, `agenda`) und bei einem Ticket `--ref` mit dem Pfad der Kopie. Ändert sich das Ziel nach einem Befund, `goal replace "<text>"`; ist es freigegeben, `goal pop`; bei *Stop* oder Abbruch `goal reset`. Das oberste Ziel steht zuerst; `goal get` zeigt den Stapel, das Studio liest ihn mit `goal get --json`.
- **Basis am Start:** Vor `start` prüfst du mit `git -C <repo> status` jedes Repo des Projekts: das Projekt selbst (`.`) und jedes Git-Repo unter `@Package/` und `@App/`. Ist eines nicht sauber, committest du es zuerst („Start <workflow>“). Dann gibst du die Commits mit `start … --base '[{"repo": ".", "commit": "<kennung>"}, …]'` mit; die Kennungen kopierst du aus `git -C <repo> rev-parse --short HEAD`.
- **Kandidaten-Tag:** Setzt du in einem Repo der Basis einen Tag für einen Kandidaten, meldest du ihn gleich danach mit `base tag <tag> --repo <pfad>`.
- **Freigabe:** Mit dem Commit der Freigabe rückst du die Basis jedes Repos auf seinen jetzigen Commit vor: `base advance --base '<json>'` mit allen Repos; die Tags sind danach leer.
- **Abbruch mit Basis:** Die Vorschau von `abort` nennt je Repo `=> plan: base <repo> at <commit>` und die Tags seit der Basis. Zeig sie dem User und frag, ob du zurückrollen sollst. Nur nach seinem Ja rollst du **selbst** zurück, je Repo, das von der Basis abweicht: `git -C <repo> reset --hard <commit>` und `git -C <repo> tag -d <tag>` für jeden genannten Tag; unversionierte neue Dateien nennst du und löschst sie nur nach einem eigenen Ja. Was schon gepusht ist, rollst du nie zurück. Die Engine ändert kein Repo; nach `abort --confirm` bleibt die Basis im Lauf stehen.

## Ablehnung

Lehnt die Engine ein Event ab (Exit 1, Zeile `*** workflow: … not allowed at …` oder `… guard … not satisfied`), nennst du die Ablehnung dem User in einem Satz, mit dem aktuellen Pfad und den erlaubten Events, und tust den Schritt nicht, den das Event gemeldet hätte. Die Engine ist die Leitplanke: Du überspringst keinen Schritt.

## Zeile `**Phase:**`

Läuft eine Instanz, ist eine Zeile `**Phase:**` im Plan nur Anzeige; es gilt der Stand der Engine.

## Dateien

- Die Engine schreibt je Instanz `.aibos/workflow/<kennung>/state.json` und `events.jsonl` im Projekt. Du änderst diese Dateien nie von Hand.
- **Commit:** Die Laufdateien gehören ins Repo des Projekts. Du committest `.aibos/workflow/<kennung>/` mit dem Commit, der einen Wechsel des Stands festhält (etwa einen Kandidaten, eine Freigabe, einen Abschluss); du trägst den Ordner nie in die `.gitignore` ein.
- Ein Lauf von `knowledge-workflows` 0.1.0 (in `state.json` ohne `format`) lässt sich mit dieser Version nur lesen; `event` endet dann mit Exit 2. Sag das dem User in einem Satz.
