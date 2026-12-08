/**
 * Whether the inbox's dialog "Hochladen" is open: its button opens it, and U from any page
 * (`lib/shortcuts.ts`), which leads to the inbox first, with the wish in its history entry
 * (`GlobalShortcuts`).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-interface.md`.
 */
export const uploadDialog = $state({ open: false });
