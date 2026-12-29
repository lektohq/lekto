/**
 * What stands over the page (a dialog, a sheet, a menu, a list of choices, a calendar) and the
 * browser's back button: Back closes the topmost of them, as Escape does, and leaves the page only
 * once nothing stands over it (web/DESIGN.md, "Saving and leaving"). The history gets no entry for
 * it: the step back is taken back before SvelteKit hears of it, then the topmost closes. What
 * stands in a history entry of its own (`lib/history-state.ts`: the Beam, two dialogs) the step
 * itself closes.
 *
 * Where the browser hands on the system's own request to close something (`CloseWatcher`: the back
 * gesture of Android), the topmost closes too, also where no entry lies before the page (the app
 * from the home screen).
 *
 * Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
 */
interface Layer {
	/** Close it as Escape does: it may ask first, or stay while its action runs. */
	close: () => void;
	/** Whether the step back closes it by itself. */
	byEntry: () => boolean;
}

/** Where SvelteKit keeps the number of a history entry; without it Back leaves the page at once. */
const METADATA = 'sveltekit:metadata';
/** How long a step in the history may take before it counts as dropped (ms). */
const PATIENCE = 250;

/** What is open, the topmost last. */
const layers: Layer[] = [];
/** The number of the entry the app shows. */
let shown: number | null = null;
/** The next step is the app's own (`goInHistory`). */
let own = false;
/** On the way forward to the entry shown: what closes there, and the next try. */
let way: { layer: Layer; again?: ReturnType<typeof setTimeout> } | null = null;

function numberOf(state: unknown): number | null {
	const entry = (state as Record<string, { historyIndex?: number } | undefined> | null)?.[METADATA];
	return entry?.historyIndex ?? null;
}

/** The app shows the entry the browser stands at; the root layout calls it after each change. */
export function entryShown(): void {
	const now = numberOf(history.state);
	if (way) {
		// The browser stands beside the entry shown, unless a new one took the place of those ahead.
		if (now === null || now <= shown!) return;
		arrived();
	}
	shown = now;
}

/** A step in the history by the app itself: nothing over the page takes it back. */
export function goInHistory(delta: number): void {
	own = true;
	history.go(delta);
}

/** How far the entry shown lies ahead of the one the browser stands at; null without numbers. */
function ahead(): number | null {
	const now = numberOf(history.state);
	return now === null || shown === null ? null : shown - now;
}

/** Go on to the entry shown, and once more later: a press on Back at the same moment drops the
 * step. */
function goForward(): void {
	way!.again = setTimeout(goForward, PATIENCE);
	history.go(ahead() || 1); // never 0, which loads the page anew
}

function arrived(): Layer {
	const { layer, again } = way!;
	clearTimeout(again);
	way = null;
	return layer;
}

function popped(event: PopStateEvent): void {
	const by = ahead();
	if (way) {
		event.stopImmediatePropagation();
		if (by !== 0) return; // pressed again meanwhile
		const layer = arrived();
		if (layers.includes(layer)) layer.close();
		return;
	}
	if (own) {
		own = false;
		return;
	}
	const top = layers.at(-1);
	if (!top || top.byEntry() || by !== 1) return;
	event.stopImmediatePropagation();
	way = { layer: top };
	goForward();
}

if (typeof window !== 'undefined') {
	window.addEventListener('popstate', popped, { capture: true });
	// A link to a part of the page: SvelteKit numbers its entry while it hears of this.
	window.addEventListener('hashchange', () => setTimeout(entryShown));
}

/** The part of the browser's `CloseWatcher` used here. */
interface CloseWatcherLike {
	oncancel: ((event: Event) => void) | null;
	onclose: (() => void) | null;
	destroy(): void;
}

/** Hear the system's request to close `layer`; what is returned ends it. */
function heed(layer: Layer): () => void {
	const Watcher = (globalThis as { CloseWatcher?: new () => CloseWatcherLike }).CloseWatcher;
	if (!Watcher) return () => {};
	let watcher: CloseWatcherLike;
	const watch = () => {
		watcher = new Watcher();
		watcher.oncancel = (event) => {
			// Held back, a request closes the topmost only, and one that asks first hears the next.
			if (!event.cancelable) return;
			event.preventDefault();
			layer.close();
		};
		watcher.onclose = () => {
			// Used up; the layer may stay open.
			watch();
			layer.close();
		};
	};
	watch();
	return () => {
		watcher.oncancel = watcher.onclose = null;
		watcher.destroy();
	};
}

/** While `isOpen()`, Back closes what a component shows over the page with `close`; `byEntry`:
 * while it stands in a history entry of its own, the step back does. */
export function closesOnBack(
	isOpen: () => boolean,
	close: () => void,
	byEntry: () => boolean = () => false
): void {
	$effect(() => {
		if (!isOpen()) return;
		const layer: Layer = { close, byEntry };
		layers.push(layer);
		const unheeded = heed(layer);
		return () => {
			unheeded();
			layers.splice(layers.indexOf(layer), 1);
		};
	});
}
