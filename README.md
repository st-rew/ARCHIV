# MediaDuplicateFinder – Vorschauversion
Portable Windows-x64-Anwendung, offline, keine Installation. Ordner hinzufügen, suchen, Treffer anklicken, beide Dateien prüfen, gezielt markieren und gemeinsam in den Papierkorb verschieben. Keine automatische Löschung. Zunächst mit Kopien testen.
Exakte SHA-256-Treffer, ähnliche Fotos per Bildfingerabdruck, Videos per zeitlich ausgerichteter Bildsequenz. Teiltreffer sind Hinweise, keine Beweise. Tonspuren werden nicht verglichen. Integrierte Videovorschau ohne Ton; externes Öffnen mit Windows-Standardplayer möglich. Stark zugeschnittene, gedrehte, beschleunigte Videos oder sehr kurze/statische Clips können übersehen werden.
Nur feste lokale Laufwerke für Papierkorboperationen; keine endgültige Löschfunktion. Dateien werden vor dem Verschieben auf unveränderte Größe und Zeitstempel geprüft. Mindestens ein direkt zugeordneter Treffer muss erhalten bleiben. Exakte Treffer zusätzlich erneut gehasht.
Suchstand wird lokal als JSON gespeichert; keine Medien hochladen. Unterstützte Formate hängen von den mitgelieferten Decodern ab. Fehlermeldungen beachten. Windows kann eine Warnung wegen fehlender Signatur anzeigen.
Build: GitHub Actions > Windows portable > Artifacts > MediaDuplicateFinder-Windows-x64. ZIP vollständig entpacken, START.exe ausführen. 

## Neu in V1.1
Datei A oder B direkt in der Vorschau umbenennen, ohne Löschmarkierungen zu verändern. Dateiendung und Ordner bleiben erhalten; bestehende Dateien werden niemals überschrieben. Bei einer vorhandenen Löschmarkierung wird im Dialog darauf hingewiesen. Gespeicherte Suchstände müssen vor Änderungen erneut gescannt werden.

## V1.2
Löschkästchen direkt in jeder Trefferzeile (A/B), zusätzliche echte Häkchen oberhalb der Vorschau, roter Sammel-Papierkorb-Button immer oben, kompakte Vorschau, erste Trefferzeile automatisch ausgewählt. Externen Player-Button entfernt. Markierungen bleiben bei fehlgeschlagenen Papierkorboperationen für noch vorhandene Dateien erhalten. Gespeicherte Ergebnisse sind weiterhin nur zur Ansicht; vor Änderungen neu suchen.

## V1.3
Feste Löschleiste, horizontal und vertikal scrollbar, Strg +/- oder Zoomtasten. Suchstand.json kann ohne erneute Analyse geladen werden, sofern Dateien unverändert sind. Die Austausch-EXE wird mit den vorhandenen Bibliotheken der V1.1 und V1.2 getestet.

## V1.4
Löschleiste und direkte Einzelaktionen oberhalb der scrollbaren Ergebnisliste. Keine eingebauten Videoplayer. Kleine optionale Vorschaubilder, automatische Ausblendung bei kleinen Fenstern. Ordner A/B öffnen Windows-Explorer. Suchstand weiterverwendbar. Die Windows-CI erfasst Bildschirmfotos der Oberfläche.

## V1.5
Alle A/B markieren oder abwählen, Nur A/B (ersetzt die bisherige Auswahl), Zeilen A/B markieren per Strg/Umschalt/Strg+A. Umschalt-Klick im Häkchenbereich markiert einen Bereich. Rechte Maustaste: gewählte Zeilen markieren/abwählen. Exakte Gruppen werden mit einer Referenz B und Kopien A dargestellt (B ist nicht zwingend das Original); ↗ zeigt eindeutig eine weitere Anzeige derselben Datei. Markierung ist an die Datei gebunden. Markierte ansehen: eindeutige vollständige Pfade, mit Scrollbalken. Die Schutzprüfung vor Löschung bleibt erhalten. Nur START.exe austauschen; bisheriger Suchstand bleibt verwendbar.

## V1.6
Videoanalyse liest die Bildfolge fortlaufend statt für jedes Prüfbild neu zu springen. Zeitraster und Prüfschwellen bleiben gleich. Exakt identische Dateien werden inhaltlich nur einmal analysiert. Kandidatenvergleiche nutzen kompakte numerische Arrays. Lokale Fingerabdrücke im Ordner Analysecache werden bei unverändertem Pfad, Dateigröße, Zeitstempel und gegebenenfalls SHA-256 wiederverwendet; der Ordner kann bei geschlossenem Programm gelöscht werden. Keine Tonanalyse, kein Upload. Suchdauer hängt weiterhin von Laufzeit, Codec, Hardware und Anzahl unterschiedlicher Dateien ab. Vergleichbare Testvideos können deutlich schneller analysiert werden, ohne eine allgemeine Geschwindigkeitsgarantie. Oberfläche und Papierkorbschutz wie V1.5.

## V1.7
A enthält die größere Datei (bei Videos zuerst die längere Laufzeit). B ist die Alternative. Filter: Alle Treffer, Nur exakt, Nur ähnlich / Ausschnitte. Sammelmarkierung berücksichtigt direkt verbleibende Gegenstücke; gefährdete Dateien bleiben geschützt. Ein Häkchen pro tatsächlich markierter Datei; ↗ A/B ist ausschließlich ein Verweis auf die Markierung derselben Datei in einer anderen Zeile. Markierte Dateien außerhalb des Filters bleiben ausdrücklich in der Summenanzeige und Löschbestätigung sichtbar. Die schnelle V1.6-Suchtechnik und die Papierkorbfunktion bleiben unverändert.

## V1.8
Groß vergleichen: A/B-Bilder oder Videostandbilder nebeneinander, Einpassen, 100-Prozent-Ansicht, Scrollen und vollständige Dateipfade. Doppelklick auf Dateiname oder Vorschaubild öffnet den Vergleich. Ordner A/B und Im Explorer zeigen wählen die konkrete Datei über die Windows-Shell aus. Keine automatische Wiedergabe. V1.7-Auswahl und V1.6-Suche bleiben erhalten.

## V1.9
Jedes Häkchen ist ausschließlich seiner Zelle zugeordnet; keine automatische Markierung oder Abwahl anderer Zellen. Alle A/B betrifft nur die gewählte sichtbare Spalte. Nur A/B ersetzt die Auswahl ausdrücklich. Dieselbe Datei kann in mehreren Vergleichen stehen; beim Löschen werden die angehakten Dateipfade genau einmal zusammengeführt. Die Bestätigung zeigt die vollständige scrollbare Dateiliste und weist auf Mehrfachvorkommen hin. Bei einem Schutzkonflikt bleibt die Auswahl unverändert, nichts wird verschoben. Bestehende Suchstände, Sortierung, Filter, Großansicht und Suchtechnik bleiben erhalten.

## V2.0
Treffergruppen statt Dateipaare: jede physische Datei erscheint einmal mit einem eigenen Häkchen. A = größte Datei der Gruppe (Videos zuerst längste Laufzeit, dann Dateigröße), alle weiteren B. A ist nur Vergleichsreferenz, keine automatische Löschmarkierung. Klick auf B vergleicht A und B. Gruppen können exakte und ähnliche Treffer enthalten; Filter zeigen vollständige Gruppen mit der jeweiligen Trefferart. Indirekte Ähnlichkeit wird ausdrücklich als solche angezeigt. Löschprüfung verwendet weiterhin nur direkte Treffer und verändert keine Auswahl. Vorhandener Suchstand bleibt verwendbar.

## V2.1
Foto-A nach Pixelzahl (Breite × Höhe), bei Gleichstand Dateigröße; Videos zuerst Laufzeit, dann Pixelzahl. Verbesserte Fotoerkennung für identischen RGB-Inhalt, Spiegelungen und Drehungen, mit zusätzlicher Pixelprüfung. Alter Foto-Fingerabdruckcache wird beim nächsten Suchlauf aktualisiert; Video-Cache bleibt verwendbar. Gruppen-Vorschaustreifen unten und scrollbare Galerie aller Mitglieder, A/B-Originalgrößenansicht bleibt verfügbar. Farben unterscheiden benachbarte Gruppen, nicht markierte Dateien sind kräftiger eingefärbt. Nur der sichtbare Hakenbereich löst Markierung aus. Löschschutz zeigt alle blockierten Gruppen/Dateien und ermöglicht direkte Navigation ohne Änderung der Häkchen. Keine neue Analyse für die Darstellung vorhandener Suchstände nötig, neue Erkennung erfordert einen erneuten Suchlauf.

## V2.2
Kleine Vorschaubilder unmittelbar unter jeder Treffergruppe, automatische Zeilenumbrüche, gemeinsames vertikales Scrollen. Nur sichtbare Miniaturen werden im Hintergrund geladen, der RAM-Cache ist begrenzt. Markierungen weiterhin ausschließlich per Kästchen oder bestehenden Sammelaktionen; Miniaturen wählen nur die Vergleichsdatei, Doppelklick öffnet die Gruppen-Großansicht. Die Vorschau lässt sich wie bisher ausblenden. Suche, Cache, Gruppierung, Filter, Löschschutz und Suchstandformat bleiben unverändert.

## V2.3
Unabhängige kombinierbare Videosuchstufen 1 (exakt), 2 (verteilte Stichproben bei ungefähr gleicher Laufzeit), 3a (gekürzt, mindestens halbe Originallänge, Stichproben ungefähr pro Minute), 3b (zusätzlich etwa alle 15 Sekunden), 4 (bisherige dichte Ausschnittsuche). 1+2 voreingestellt. Fotos unverändert. Pause schließt die Suchdateien, dann kann aufgeräumt werden. Fortsetzen nutzt gespeicherten Suchstand, Fingerabdrücke und abgeschlossene Vergleichseinheiten, überspringt entfernte Dateien. Eine angefangene Einheit kann wiederholt werden. Suchstand laden und Fortsetzen auch nach Neustart; Markierungen werden weiterhin nicht über Programmneustart gespeichert. Stichproben sind keine Beweise vollständiger Identität; Ton wird nicht verglichen. Stufe 4 bleibt rechenintensiv und ist kein garantierter Vollständigkeitsnachweis.

Stufe 4 speichert auch angefangene dichte Videoanalysen periodisch und bei Pause. Ein noch nicht abgeschlossener Hash- oder Paarvergleich kann beim Fortsetzen wiederholt werden. Die Fotoanalyse bleibt wie bisher und kann bei einer Unterbrechung der Vergleichsphase erneut vergleichen, nutzt aber ihre Fingerabdruckdateien.
