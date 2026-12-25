/**
 * Where the focus goes once an entry of a list is deleted (web/DESIGN.md, "Destructive actions").
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-dialogs.md`.
 */

/** The row that had the focus is gone with its entry: give it to `next`, the button that makes a
 * new one, or without it (who may not, a list without one) to `title`, the list's heading, by
 * default the page's. Once the dialogs have given it back. */
export function focusAfterDelete(next?: HTMLElement | null, title?: HTMLElement | null): void {
	setTimeout(() => {
		if (next?.isConnected) return next.focus();
		const heading = title ?? document.querySelector<HTMLElement>('h1');
		if (!heading) return;
		heading.tabIndex = -1; // a heading takes the focus by script only
		heading.focus();
	}, 0);
}
