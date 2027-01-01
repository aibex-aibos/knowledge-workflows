# knowledge-workflows

Workflow-Engine für AIbex AIBOS: Workflows als strukturierten Baum ausführen, Events gegen die Definition prüfen, ungültige ablehnen und alles protokollieren. Clients wie AIBOS-Studio lesen mit `tree --json` den Baum mit Stand und Verlauf und zeichnen ihn. Prototyp der künftigen Kernel-Funktion `aibos --workflow`.

## Voraussetzung

AIBOS 0.9 oder neuer unter 1.0, Vault gebunden; `python3` ab 3.9 (nur Standardbibliothek; PyYAML wird genutzt, wenn vorhanden).

## Holen

```bash
~/.aibos/bin/aibos --fetch knowledge-workflows
```

Läufe der Beta 0.1.0 (flache Zustandsmaschine) lassen sich ab 0.2.0 nur lesen; führe sie vor dem Wechsel zu Ende.

## Inhalt

| Teil | Zweck |
|---|---|
| `commands/workflow` | Befehl für `aibos --run workflow`; Bash-Hülle um `engine.py` |
| `engine.py` | die Engine, auch für die Arbeitsweisen je Chat |
| `knowledge/@Rule/Workflows/Workflow-Engine.md` | Regel für Assistenten: wann und wie sie die Engine aufrufen |
| `examples/rapid-prototyping.yaml`, `examples/exploration.yaml` | Beispiele für Definitionen und Vorlage für Workflow-Pakete |

## Aufruf

```bash
~/.aibos/bin/aibos --run workflow start <workflow> [--definition <pfad>] [--input <json>] [--base <json>] [--parent <kennung>] [--actor user|assistant] [--session <id>]
~/.aibos/bin/aibos --run workflow event <name> [--data <json>] [--instance <kennung>] [--actor user|assistant] [--session <id>]
~/.aibos/bin/aibos --run workflow abort --instance <kennung> [--reason <text>] [--confirm] [--actor user|assistant] [--session <id>]
~/.aibos/bin/aibos --run workflow status [--instance <kennung>] [--json]
~/.aibos/bin/aibos --run workflow tree [--instance <kennung>] [--json] [--definition <pfad> | --workflow <name>]
~/.aibos/bin/aibos --run workflow modes show [--chat <kennung>] [--json] [--project <pfad>]
~/.aibos/bin/aibos --run workflow modes click <id> [--menu <n>] [--chat <kennung>] [--json] [--project <pfad>]
~/.aibos/bin/aibos --run workflow modes set <id> --active|--done [--chat <kennung>]
~/.aibos/bin/aibos --run workflow goal push|replace "<text>" [--kind <art>] [--ref <verweis>] [--instance <kennung>]
~/.aibos/bin/aibos --run workflow goal pop|reset [--instance <kennung>]
~/.aibos/bin/aibos --run workflow goal get [--instance <kennung>] [--json] [--project <pfad>]
~/.aibos/bin/aibos --run workflow base tag <tag> --repo <pfad> [--instance <kennung>]
~/.aibos/bin/aibos --run workflow base advance --base <json> [--instance <kennung>]
```

Exit 0 heißt ausgeführt, 1 Event abgelehnt, 2 Aufruf falsch. Ohne `--definition` sucht `start` die Datei `@/@!Package/<workflow>/workflow.yaml` vom Projekt aufwärts. `abort` beendet einen aktiven oder wartenden Lauf samt seinen Kindern als abgebrochen: Ohne `--confirm` zeigt es nur, was geschähe, bei einem Lauf mit Basis auch die Commits und Kandidaten-Tags je Repo; mit `--confirm` führt es das aus und protokolliert es.

## Ziele und Basis

Ein Lauf kann einen Zielstapel führen (`goal push`, `replace`, `pop`, `reset`; das oberste Ziel zuerst) und eine Basis: je Repo des Projekts den Commit, auf den ein Abbruch zurückrollt, mit den Kandidaten-Tags seit diesem Commit (`start --base` als JSON-Liste `[{"repo": "<pfad>", "commit": "<kennung>"}, …]`, `base tag`, `base advance`). Beides ändert weder Pfad noch erlaubte Events. `goal get --json` liefert Ziele und Basis für Clients wie AIBOS-Studio, `tree` zeigt das oberste Ziel in der Kopfzeile. Die Engine ändert kein Repo; zurückrollen tut der Assistent nach Rückfrage, nach der Regel im Wissen. Läufe aus 0.6.0 haben keine Ziele und keine Basis und laufen unverändert weiter.

## Dateien im Projekt

Je Instanz `<projekt>/.aibos/workflow/<kennung>/` mit `state.json` (Pfad als Stand, Kontext, Status `active`, `waiting` oder `done`) und `events.jsonl` (jedes Event, auch abgelehnte). Die Dateien gehören ins Repo des Projekts. `status --json` liefert den Stand mit der Definition, `tree --json` den Baum mit Verlauf.

## Arbeitsweisen

Bringt eine Assistentin `assistants/<name>/modes.yaml` mit (`format: 1`, je Arbeitsweise `id`, `title`, `kind` = `workflow` | `skill` | `none`, `default`, `click` mit `chat` oder `command`, `menu`, `enabled: false` mit `hint`), führt die Engine je Chat genau eine aktive Arbeitsweise in `<projekt>/.aibos/modes/<chat>.json`; dieser Ordner wird nicht committet (die Engine legt dort eine `.gitignore` mit `*` an). Die Kennung des Chats kommt aus `--chat` oder der Umgebungsvariable `AIBOS_CHAT`, die das AIBOS-Studio setzt. `start` in einem Chat macht die passende Arbeitsweise aktiv, das Ende oder `abort` des Laufs führt zur Vorgabe zurück. `modes click` führt den Callback aus: `chat` gibt den Text zurück, `command` ruft ein Skript aus dem Ordner der Assistentin ohne Shell mit `--project`, `--chat`, `--mode` auf (höchstens 60 s). Ohne `modes.yaml` gibt es nur den freien Chat.

## Definitionen

Eine Definition ist ein Baum aus `step` (Arbeit des Assistenten), `decide` (Entscheidung des Users), `loop`, `group` und `call`; Fortgänge sind `next`, `exit`, `repeat`, `end` und `call`. Ein Event eines `decide` darf statt eines Fortgangs einen Zweig tragen, `{do: [...], then: <fortgang>}`: Erst laufen seine Kinder, dann gilt `then` (Standard `next`). Jeder Knoten und der ganze Workflow (oberste Ebene) dürfen ein Symbol `icon` tragen, das `tree` vor dem Namen bzw. dem Titel zeigt; die `description` eines Knotens steht im Baum rechts. Läuft kein Workflow, zeigt `tree` die Workflows, die der Assistent des Projekts in seiner `ASSISTANT.md` unter `workflows:` nennt (`tree --json`: `status: idle`, `available`). Mit `--project <pfad>` lesen `tree` und `status` ein anderes Projekt als das des Arbeitsverzeichnisses. Als Startbefehl eines Assistenten (`start: aibos --run workflow init` in der `ASSISTANT.md`, AIBOS ab 0.13) meldet `init` beim Session-Start kurz die laufenden Workflows und die Workflows des Assistenten. `workflow.yaml` folgt einer Untermenge von YAML, die die Engine ohne PyYAML liest: Abbildungen, Listen, einzeilige `[…]` und `{…}` ohne Verschachtelung, Zeichenketten, ganze Zahlen, `true`, `false`, `null`, Kommentare. Die Wörter `yes`, `no`, `on`, `off` und Werte mit `?` in einzeiligen Listen stehen in Anführungszeichen. Aufbau siehe die Beispiele.

## Lizenz

Apache-2.0, siehe `LICENSE` und `NOTICE`.
