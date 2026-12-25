import { onMount } from 'svelte';
import { vi } from 'vitest';

/**
 * A stand-in for `$app/navigation` in a test of what happens as the person leaves a page: its
 * hooks last as long as the component, and `leave` asks them in SvelteKit's order.
 * `vi.mock('$app/navigation', () => import('#lib/testing/leaving.ts'))`.
 */
export interface Leaving {
	type: string;
	shallow: boolean;
	delta?: number;
	/** The click of a navigation by a link. */
	event?: MouseEvent;
	from: { url: URL } | null;
	to: { url: URL } | null;
}
type Before = (navigation: Leaving & { cancel: () => void }) => void;
type On = (navigation: Leaving) => void;

const before = new Set<Before>();
const on = new Set<On>();
const after = new Set<() => void>();
const lasting =
	<T>(hooks: Set<T>) =>
	(hook: T) =>
		onMount(() => {
			hooks.add(hook);
			return () => hooks.delete(hook);
		});

export const beforeNavigate = lasting(before);
export const onNavigate = lasting(on);
export const afterNavigate = lasting(after);
export const goto = vi.fn(async () => {});

export const HERE = new URL('http://lekto/ui/webhooks/hook/edit');

/** The person (or the app: `type` "goto") goes from `HERE` to `to`; whether a guard held them
 * back. If none did, the page changes and `arrive` ends the navigation. */
export function leave(to: URL | null, how: Partial<Leaving> = {}): boolean {
	const navigation = {
		type: 'link',
		shallow: false,
		event: new MouseEvent('click'),
		from: { url: HERE },
		to: to && { url: to },
		...how
	};
	const cancel = vi.fn();
	for (const hook of before) hook({ ...navigation, cancel });
	if (cancel.mock.calls.length > 0) return true;
	if (navigation.type !== 'leave') for (const hook of on) hook(navigation);
	return false;
}

/** The person clicks `link`, with these keys held; whether a guard held them back. With a key held
 * the browser opens the link elsewhere: nobody is asked, and the page stands as before. */
export function follow(link: HTMLElement, keys: MouseEventInit = {}): boolean {
	let stopped = false;
	const router = (event: MouseEvent) => {
		const elsewhere = event.ctrlKey || event.metaKey || event.shiftKey || event.altKey;
		if (!elsewhere && !event.defaultPrevented) {
			stopped = leave(new URL(link.getAttribute('href')!, HERE), { event });
		}
		event.preventDefault(); // jsdom follows no link
	};
	document.addEventListener('click', router, { once: true });
	link.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, ...keys }));
	return stopped;
}

/** The navigation has arrived. */
export function arrive(): void {
	for (const hook of after) hook();
}
