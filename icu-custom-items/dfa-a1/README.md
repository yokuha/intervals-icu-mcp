# DFA a1 aus RR-Daten als intervals.icu-Custom-Stream – Übergabe

Stand: 2026-12-27 (Claudi)

**Überholt:** Die Berechnung läuft nicht mehr als Custom-Stream-Script, sondern in Python (`src/intervals_icu_mcp/dfa.py`). Seit 2026-12-27 sind die Scripts aus den drei Streams 1383233, 1383549 und 1380365 entfernt; sie sind Platzhalter für hochgeladene Werte und heißen jetzt `RRDFAa1`, `RRDFAa1SD` und `RRartifacts`. Der Plot 1383178 nutzt die neuen Codes. Erster Upload: i228086382 (2026-12-26). Der Rest dieses Dokuments beschreibt den alten Ansatz.

## Ziel

- DFA a1 **nur im Nachgang** berechnen, direkt aus den RR-Intervallen, die der Garmin mit „Log HRV“ (oder icTrainer) in die FIT-Datei schreibt.
- **Kein Connect-IQ-Feld** (alphaHRV, TrueAlpha1 usw.) auf dem Gerät. Alte Fahrten mit RR-Daten sollen mit abgedeckt sein.
- Ausgabe: a1 **für jede Sekunde**, Streaming (rollendes 120-s-Fenster, jeder RR wird einmal gelesen). Dazu ein SD-Stream, damit der Plot a1 − SD, a1 und a1 + SD zeigen kann.
- Den Plot (Trace Chart „DFA a1 (RR)“) pflegt Jochen selbst. Daran nichts ohne Auftrag ändern.

## Datenformat `hrv`-Stream (gemessen an i226975560, 2026-12-23, 96 min, Edge + Brustgurt)

- 1 Eintrag pro Sekunde, gleiches Raster wie `time` (5754 Samples, 1-s-Schritte).
- Jeder Eintrag ist eine **Liste mit 1–4 RR-Werten in ms** (Integer 349–1404). Häufigkeit: 1428× 1 Wert, 4060× 2 Werte, 247× 3 Werte, 2× 4 Werte, 17× null.
- Insgesamt ≈ 10 297 Schläge, mittlere HF ≈ 107.
- Custom Streams sind **skalar** je Sample: kein Tupel (a1, SD) möglich, deshalb zwei getrennte Streams.

## Methode (aktuell deployt)

- Fenster: 120 s an Schlägen; Wert wird in die **Fenstermitte** (t − 60 s) geschrieben.
- Boxgrößen 4–16 Schläge, **lineares Detrending je Box** (klassisches DFA).
- Artefakte: RR > 15 % vom Median der 7 vorherigen Schläge. Boxen überspannen nie ein Artefakt oder eine Lücke (> 5 s).
- Fenster mit > 5 % Artefakten bzw. verlorenen Schlägen oder < 20 Boxen je Größe bleiben leer.
- SD: Block-Jackknife über 8 gleich große Teile des Fensters, × 1,1, alle 5 s ausgewertet.
- Streaming-Trick:
  - Die Boxen aller Größen, die am aktuellen Schlag enden, werden **rückwärts mit laufenden Summen** gebaut (z, Σz, Σjz, Σz², geschlossene Formel für die Residuen).
  - Die Residuen werden je Boxgröße **kumulativ** aufsummiert. Fenstersummen ergeben sich als Differenz zweier kumulativer Werte (Präfixsummen, kein Entfernen).
  - Die Box-Anzahl je Größe wird pro Fenster aus `run[]` (Länge der Serie gültiger Schläge) gezählt.
- Lokale Laufzeit (`node --jitless`): a1 ca. 108 ms, SD ca. 84 ms. Ergebnisse identisch mit allen Vorversionen.

## Versuchshistorie (alle in intervals.icu getestet)

| # | Variante | Ergebnis |
|---|---|---|
| 1 | Jedes Fenster komplett neu rechnen | CPU time limit exceeded |
| 2 | ACTIVITY_CHART statt Stream | Memory limit exceeded (landet außerdem unter „Charts & Diagrams“, nicht in der Timeline) |
| 3 | Typed Arrays (Float64Array) | Memory limit exceeded auf allen Streams (überraschend) |
| 4 | 10-min-Blöcke, ca. 9 Werte pro Fahrt | ±SD-Streams liefen, Haupt-Stream: Memory |
| 5 | 2-min-Fenster alle 30 s, überlappende `hrv`-Einträge neu gelesen | Memory |
| 6 | Erste Streaming-Version (lokal 160–240 ms) | Memory/CPU |
| 7 | „FA“-Streaming (lokal 90–120 ms) | CPU time limit exceeded |
| 8 | lean2: Präfixsummen, Ring 1024, Arrays CR + CK (je 1024 × 13) | Memory limit exceeded (a1) |
| 9 | **lean3** (aktuell): Ring 512, nur CR (512 × 13), Zählung aus `run[]`, < 100 KB | **Memory limit exceeded** (a1 und SD) |

Beobachtungen:
- Fällt ein Custom Stream aus, werden die folgenden nicht mehr verarbeitet. Die Reihenfolge scheint nach Item-ID zu gehen.
- Laut Forum skaliert David die Limits mit der Zahl der Datenpunkte.
- Vermutung: Das Limit greift schon beim Materialisieren von `icu.streams.get('hrv')` (≈ 5,8 k kleine Arrays), oder es wird die gesamte Allokation gezählt statt des belegten Speichers. Unser Script selbst braucht praktisch keinen Speicher mehr.

## Aktueller Stand in intervals.icu (Custom Items, privat)

| ID | Typ | Name | Code | Status |
|---|---|---|---|---|
| 1383233 | ACTIVITY_STREAM | DFA a1 (RR) | DFAa1RR | lean3 OUT='a', STEP=1 – Memory limit |
| 1383549 | ACTIVITY_STREAM | DFA a1 (RR) SD | DFAa1RRsd | lean3 OUT='sd', STEP=5 – Memory limit |
| 1383554/1383555 | ACTIVITY_STREAM | DFA a1 (RR) +SD / −SD | DFAa1RRhi/lo | abgeleitet (a1 ± SD); zum Löschen vorgesehen und aus dem Plot zu nehmen |
| 1380365 | ACTIVITY_STREAM | RR-Artefakte | RRArtefacts | alte Version (slice/sort); bei Limitfehlern auf die schlanke Rechnung umbauen |
| 1383178 | TRACE_CHART | DFA a1 (RR) | – | Jochens Plot (Achse „dfa_a1“ invertiert, Garmin-dfa_a1 grau, Artefakte halbtransparent rot) |
| 1380363 | ACTIVITY_CHART | DFA a1 (RR) ± SD | – | Memory limit; zum Löschen von Hand (kein Lösch-Tool für Custom Items) |
| 838387 | TRACE_CHART (öffentlich) | DFA-α₁ | – | Jochens öffentlicher Chart (33 Nutzer), **nicht anfassen** |

## Forum und Fremdimplementierungen

- **Eigener Faden** (2026-12-24): <https://forum.intervals.icu/t/computing-dfa-a1-stream-from-rr-data-garmin-ictrainer-etc>
  - Option 1: nativer DFA-a1-Stream von intervals.icu. Option 2: Hilfe mit den Limits (genaue CPU-/Speichergrenzen, schlankerer Zugriff auf `hrv`, zwei Werte aus einem Script).
  - Bisher nur eine Antwort, von **MedTechCD**: „schon pepe's RR stream probiert?“. Von David noch nichts.
- **pepe** (sehr aktiv im Forum) hat öffentliche Items gebaut:
  - **m132HRV** (Custom Stream): liest `hrv` + `time`, behält RR 200–2000 ms, höchstens 5 pro Sekunde, schreibt Liste, Zahl oder null. Bereitet die RR-Daten nur auf, kein DFA.
  - Activity Charts „**HRV Threshold Estimator * v1.2**“, „RR Raw Intervals *“ und „PVC Detection Dashboard *“, die m132HRV nutzen, falls vorhanden. Der Estimator rechnet vermutlich DFA a1 bzw. Schwellen.
  - Quelle: <https://forum.intervals.icu/t/solved-support-for-hrm-600-swim-hrv-data/121739>
- Weitere Möglichkeit: Custom Streams können **FIT-Nachrichten direkt** verarbeiten („Processes fit file messages“, `icu.fit.hrv` usw., siehe <https://forum.intervals.icu/t/custom-activity-streams-from-fit-file-messages/46334>). Das umgeht eventuell das Materialisieren von `icu.streams.hrv`. Noch nicht getestet.
- Älterer Forums-Chart: DFA-Activity-Chart mit WINDOW 120, OVERLAP 80.

### Referenz-Implementierungen auf Geräten und in Apps

- **alphaHRV**: Fenster mit 200 Schlägen.
- **TrueAlpha1** (Connect IQ, Jon Ramos, Beta seit 2026-12): 120 s, Smoothness Priors λ = 500, Skalen 4–16, float32, Artefakt-Gate bei ca. 3 %.
- **FatMaxxer**: 2 min, alle 20 s.
- **Kubios**: 2 min, alle 5–10 s.
- **HRV Logger**: alle 2 min.
- **Golden Cheetah, Runalyze**: rechnen a1 post-ride aus RR.

## Nächste Schritte

1. pepe's „HRV Threshold Estimator * v1.2“ und „m132HRV“ zu Jochens Custom Items hinzufügen. Prüfen, ob sie auf i226975560 laufen, Code lesen und schauen, wie er die Limits umgeht. Dann MedTechCD im Faden antworten.
2. Variante mit **FIT-Nachrichten** statt `icu.streams.get('hrv')` testen (lesen über `icu.fit…`).
3. Auf Antwort von David warten (Limits, native Lösung).
4. Wenn es läuft: ±SD-Streams nur bei Bedarf wieder einführen, RR-Artefakte auf die schlanke Rechnung umbauen.

## Offene Verbesserungen

- **Smoothness-Priors-Detrending** (λ = 500, wie Kubios/TrueAlpha1) statt linearem Detrending; eventuell bei David nachfragen.
- Artefakt-Schwelle 5 % vs. 3 % (TrueAlpha1) prüfen.
- Kommentare im deployten Script auf amerikanisches Englisch bringen (centre → center, artefact → artifact) beim nächsten Update.

## Dateien

- `RRArtefacts.js`: das bisherige Artefakt-Script (einzige Kopie, steht nicht im Forum).
- Die a1- und SD-Scripts (lean3) sind gelöscht: Der Code steht im Forumsfaden (SD: `OUT = 'sd'`, `STEP = 5`) und in der Git-Historie (Commit `1139f7e`).
- `testdata/` bleibt per `.gitignore` ausgeschlossen: Das Repo ist öffentlich, persönliche RR-Daten gehören nicht hinein.
