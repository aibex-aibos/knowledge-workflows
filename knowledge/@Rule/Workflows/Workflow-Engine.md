# Workflow-Engine

Das Paket `knowledge-workflows` führt Workflows als Zustandsmaschinen aus: Eine Definition `workflow.yaml` legt Zustände, Events und Übergänge fest, die Engine prüft jedes Event und protokolliert es. Diese Regel sagt dir als Assistent, wann und wie du die Engine aufrufst.

## Aufruf

`<aibos>` ist der **absolute Pfad** des Weiterleiters aus dem Block `<aibos-kernel-skills>` deines Master-Kontexts, ausgeschrieben, z. B. `/Users/<name>/.aibos/bin/aibos`; nie `~/.aibos/bin/aibos`, denn mit `~` gibt AIBOS den Aufruf nicht frei, und der Host fragt. Jeder Aufruf steht allein als ein Bash-Befehl, ohne `cd`, `;`, `&&`, `|` oder Umleitung; dann gibt AIBOS ihn ohne Rückfrage frei. Er läuft im Projekt der Session.

| Zweck | Befehl |
|---|---|
| Workflow beginnen | `<aibos> --run workflow start <workflow> [--definition <pfad>] [--input <json>] [--parent <kennung>] --actor <wer>` |
| Ereignis melden | `<aibos> --run workflow event <name> [--data <json>] [--instance <kennung>] --actor <wer>` |
| Stand lesen | `<aibos> --run workflow status [--instance <kennung>] [--json]` |

- `<workflow>` ist der Name des Workflow-Pakets, z. B. `workflow-rapid-prototyping`. Gibt es das Paket nicht, aber eine Definitionsdatei, nimmst du `--definition` mit dem vollen Pfad. Beispiele liegen im Ordner `examples/` dieses Pakets (`@/@!Package/knowledge-workflows/examples/` in der Kette).
- `--actor user`, wenn das Event eine Entscheidung oder Antwort des Users wiedergibt (etwa „Test ok“), sonst `--actor assistant`.
- `--instance` brauchst du nur, wenn mehrere Instanzen aktiv sind; die Engine sagt es dir dann (Exit 2 mit den Kennungen).

## Wann

- **Start:** Startet der User einen Workflow („Rapid Prototyping“, „Exploration“ …), rufst du `start` auf, bevor du im Workflow arbeitest. Wechselt ein Lauf in einen anderen Workflow und meldet die Engine `waits; start the next run with: …`, rufst du diesen Befehl auf, mit `<aibos>` statt `aibos` am Anfang.
- **Events:** Tritt etwas ein, das einem Event der Definition entspricht, meldest du es mit `event`, sobald es eintritt, und nicht gesammelt später. Weißt du nicht, welche Events im aktuellen Zustand erlaubt sind, liest du zuerst `status --json` (Feld `definition`, Zustand unter `instance.state`).
- **Stand:** Fragt der User nach dem Stand eines Workflows, antwortest du aus `status`.

## Ablehnung

Lehnt die Engine ein Event ab (Exit 1, Zeile `*** workflow: … not allowed in …`), nennst du die Ablehnung dem User in einem Satz, mit dem aktuellen Zustand und den erlaubten Events, und tust den Schritt nicht, den das Event gemeldet hätte. Die Engine ist die Leitplanke: Du überspringst keinen Zustand.

## Zeile `**Phase:**`

Läuft eine Instanz, ist eine Zeile `**Phase:**` im Plan nur Anzeige; es gilt der Zustand der Engine.

## Dateien

Die Engine schreibt je Instanz `.aibos/workflow/<kennung>/state.json` und `events.jsonl` im Projekt. Du änderst diese Dateien nie von Hand.
