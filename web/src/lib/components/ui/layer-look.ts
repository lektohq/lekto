/**
 * The looks the layers above a page share (web/DESIGN.md, "Dialogs, sheets, editors"): the dimmed
 * page behind a dialog, a question or a sheet, how each comes and goes, the panel and the foot of a
 * dialog and a question, and what scrolls between the head and the foot of a layer.
 */

const FADE =
	'data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0';

/** The page behind a layer, dimmed. */
export const LAYER_OVERLAY = `fixed inset-0 z-50 bg-black/10 duration-100 ${FADE} supports-backdrop-filter:backdrop-blur-xs`;

/** How a sheet fades; it slides besides. */
export const LAYER_FADE = FADE;

/** The panel of a dialog and of a question: centred on a phone; from `sm` on the top stands fixed
 * and it grows downward only. Longer than the screen, it scrolls. */
export const DIALOG_PANEL = `fixed top-1/2 left-1/2 z-50 grid max-h-[calc(100dvh_-_2rem)] w-full max-w-[calc(100%_-_2rem)] -translate-x-1/2 -translate-y-1/2 grid-cols-1 gap-4 overflow-y-auto overscroll-contain rounded-2xl border bg-popover p-5 text-sm text-popover-foreground shadow-lg duration-100 outline-none ${FADE} motion-safe:data-[state=closed]:zoom-out-95 motion-safe:data-[state=open]:zoom-in-95 sm:top-(--dialog-top) sm:max-h-(--dialog-max-height) sm:origin-top sm:translate-y-0`;

/** What scrolls between a head and a foot that stay. A low window has no room for it between them:
 * the layer scrolls as a whole there, as `DIALOG_PANEL` does (a sheet with `low:overflow-y-auto`). */
export const LAYER_BODY =
	'min-h-0 overflow-y-auto overscroll-contain low:flex-none low:overflow-visible';

/** The row of buttons at its foot. */
export const DIALOG_FOOTER =
	'-mx-5 -mb-5 flex flex-col-reverse gap-2 rounded-b-xl border-t bg-muted/50 px-5 py-4 sm:flex-row sm:justify-end';
