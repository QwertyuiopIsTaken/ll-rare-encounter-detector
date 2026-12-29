# OCR investigation: Igneol, encounter 11

The latest encounter-11 event began at `1798507970.6802616`. Its four saved crops at `1798507973` all show dark scenery rather than the animal name/header. The capture rectangle was left=1755, top=225, width=146, height=41. These are the images referenced by the most recent log, distinguished from an earlier run which also had an encounter 11.

All 16 currently saved unknown crops show scenery or transition effects with no bright name lettering. The current OCR engine returns an empty string on all of them. Igneol's name is absent from its saved pixels; preprocessing cannot recover it. Because the same rectangle successfully read other encounters, transition timing or an early sound trigger is plausible, but the saved crops alone cannot distinguish this from a moved/misplaced region.

Check the selected header rectangle while a battle is fully displayed. If it is correct, try an encounter delay of 6 seconds instead of 4: the existing rule will then scan at 5 seconds instead of 3. This is a configuration test, not a measured guarantee that every transition finishes by then. The OCR changes do not alter click timing or introduce header-transition confirmation.

The reader now keeps confident original results, and uses one extra recognition pass for uncertain results when bright lettering is present. It isolates the letter mask, adds margins and enlarges it. Synthetic small Igneol lettering at 16, 18 and 20 pixels is read correctly with this fallback; the supplied real Kabunga/Mochibi header examples remain correct. These checks do not establish recognition accuracy for every game font or effect.

Blank scenery does not trigger the fallback or get guessed as an animal. Future unknown-crop metadata and `name_checked` events include `ocr_issue`, `bright_text_fraction`, and an explanatory `reason`. `no_bright_name_text` suggests checking transition timing and the region; `ocr_unreadable` means bright pixels are present but recognition still failed. The mask is a diagnostic heuristic, not proof that a valid header is present or absent.

Original crops, logs, settings and the user's local scheduling/cursor edits are preserved.
