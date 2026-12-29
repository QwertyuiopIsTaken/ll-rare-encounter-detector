# OCR investigation: Igneol, encounter 11

The latest encounter-11 event began at `1798507970.6802616`. Its four saved crops at `1798507973` all show dark scenery rather than the animal name/header. The capture rectangle was left=1755, top=225, width=146, height=41. These are the images referenced by the most recent log, distinguished from an earlier run which also had an encounter 11.

All 16 currently saved unknown crops show scenery or transition effects with no bright name lettering. The current OCR engine returns an empty string on all of them. Igneol's name is absent from its saved pixels; preprocessing cannot recover it. Because the same rectangle successfully read other encounters, transition timing or an early sound trigger is plausible, but the saved crops alone cannot distinguish this from a moved/misplaced region.

Check the selected header rectangle while a battle is fully displayed. If it is correct, try an encounter delay of 6 seconds instead of 4: the existing rule will then scan at 5 seconds instead of 3. This is a configuration test, not a measured guarantee that every transition finishes by then. The OCR changes do not alter click timing or introduce header-transition confirmation.

The uncertain-lettering fallback has since been removed at the user's request. Each read uses the original selected crop only. Empty scenery remains unknown. Diagnostic metadata and `name_checked` events still include `ocr_issue`, `bright_text_fraction`, and an explanatory reason; the diagnostic mask does not modify the OCR input.

Fresh scans now start 0.5 seconds before **both** the first and backup clicks. Each click waits for its own completed check. This provides a second opportunity to read a late-appearing protected name, without pretending to recover letters absent from an earlier crop. A backup check cannot undo a first click that already fled the encounter.

Original crops, logs, settings and the user's local scheduling/cursor edits are preserved.
