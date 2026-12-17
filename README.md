# knowledge-workflows

Workflow-Engine für AIbex AIBOS: Workflows als Zustandsmaschinen starten, Events gegen die Definition prüfen, ungültige ablehnen und alles protokollieren. Clients wie AIBOS-Studio lesen Struktur und Zustand und zeichnen den Workflow. Prototyp der künftigen Kernel-Funktion `aibos --workflow`.

## Voraussetzung

AIBOS 0.9 oder neuer unter 1.0, Vault gebunden; `python3` ab 3.9 (nur Standardbibliothek; PyYAML wird genutzt, wenn vorhanden).

## Holen

```bash
~/.aibos/bin/aibos --fetch knowledge-workflows
```

## Inhalt

| Teil | Zweck |
|---|---|
| `commands/workflow` | Befehl für `aibos --run workflow`; Bash-Hülle um `engine.py` |
| `engine.py` | die Engine |
| `knowledge/@Rule/Workflows/Workflow-Engine.md` | Regel für Assistenten: wann und wie sie die Engine aufrufen |
| `examples/rapid-prototyping.yaml`, `examples/exploration.yaml` | Beispiele für Definitionen und Vorlage für Workflow-Pakete |

## Aufruf

```bash
~/.aibos/bin/aibos --run workflow start <workflow> [--definition <pfad>] [--input <json>] [--parent <kennung>] [--actor user|assistant] [--session <id>]
~/.aibos/bin/aibos --run workflow event <name> [--data <json>] [--instance <kennung>] [--actor user|assistant] [--session <id>]
~/.aibos/bin/aibos --run workflow status [--instance <kennung>] [--json]
```

Exit 0 heißt ausgeführt, 1 Event abgelehnt, 2 Aufruf falsch. Ohne `--definition` sucht `start` die Datei `@/@!Package/<workflow>/workflow.yaml` vom Projekt aufwärts.

## Dateien im Projekt

Je Instanz `<projekt>/.aibos/workflow/<kennung>/` mit `state.json` (Zustand, Kontext, Status `active`, `waiting` oder `done`) und `events.jsonl` (jedes Event, auch abgelehnte). `status --json` liefert beides zusammen mit der Definition.

## Definitionen

`workflow.yaml` folgt einer Untermenge von YAML, die die Engine ohne PyYAML liest: Abbildungen, Listen, einzeilige `[…]` und `{…}`, Zeichenketten, ganze Zahlen, `true`, `false`, `null`, Kommentare. Die Wörter `yes`, `no`, `on`, `off` stehen nur in Anführungszeichen. Aufbau siehe die Beispiele.

## Lizenz

Apache-2.0, siehe `LICENSE` und `NOTICE`.
