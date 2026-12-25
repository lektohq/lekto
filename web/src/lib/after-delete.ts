/**
 * Where the focus goes once a dialog closes over a page that changed with it: an entry of a list is
 * deleted (web/DESIGN.md, "Destructive actions"), a card shows its next step.
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-dialogs.md`.
 */

/** The row that had the focus is gone with its entry: give it to `next`, the button that makes a
 * new one, or without it (who may not, a list without one) to `title`, the list's heading, by
 * default the page's. Once the dialogs have given it back. */
export function focusAfterDelete(next?: HTMLElement | null, title?: HTMLElement | null): void {
	setTimeout(() => {
		if (next?.isConnected) next.focus();
		else give(title ?? document.querySelector<HTMLElement>('h1'));
	}, 0);
}

/** What the dialog was opened from is gone with the step it did: give the focus to `heading`, over
 * what comes next. Once the dialog has given it back. */
export function focusHeading(heading: HTMLElement | null): void {
	setTimeout(() => give(heading), 0);
}

function give(heading: HTMLElement | null) {
	if (!heading) return;
	heading.tabIndex = -1; // a heading takes the focus by script only
	heading.focus();
}
