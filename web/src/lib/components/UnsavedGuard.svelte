<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-navigation.md`.
	import { onDestroy } from 'svelte';
	import {
		afterNavigate,
		beforeNavigate,
		goto,
		onNavigate,
		type BeforeNavigate,
		type OnNavigate
	} from '$app/navigation';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import { gotoWithState, heldState } from '#lib/held-state.ts';
	import { goInHistory } from '#lib/open-layers.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { unsaved, type Going } from '#lib/unsaved.svelte.ts';

	// Asks before changes are lost (web/DESIGN.md, "Saving and leaving"): while `dirty`, leaving
	// the page by a link, a tab, the back button or closing the window asks first; "Discard"
	// goes on, anything else stays. The form clears `dirty` once it saved; "Abbrechen" of a form that
	// is a page, a link, is followed unasked (`data-discards` on it).
	// `keeps`: a move within the page that keeps the form (a pane shown instead of another) asks
	// nothing. "Discard" goes on the way the person went: back or forward in the history where the
	// browser's buttons led (no new entry), else to the address with the state the navigation
	// carried (the words of a search, `lib/held-state.ts`), taken when it was held back.
	// For a form in a dialog `onclose` closes the dialog: `close` does, asking first while
	// `dirty` (Escape, a click beside it, its X), and so does leaving the page. `question` words
	// the question where it is no change that is lost (a secret shown once).
	let {
		dirty,
		keeps,
		question,
		onclose
	}: {
		dirty: boolean;
		keeps?: (from: URL, to: URL) => boolean;
		question?: { title: string; hint: string; confirm: string };
		/** `leaving`: with the page, not by the person's closing the dialog. */
		onclose?: (leaving: boolean) => void;
	} = $props();

	const uid = $props.id();
	onDestroy(unsaved.stand(uid, () => dirty));

	/** Close the dialog; over what is unsaved it asks first. */
	export function close(): void {
		if (dirty) unsaved.ask(uid, () => onclose?.(false));
		else onclose?.(false);
	}

	/** Whether the form still stands after `navigation`. */
	function stays({ type, shallow, from, to }: BeforeNavigate | OnNavigate): boolean {
		// Something opens over the page (the Beam). Going back to such an entry of another page
		// counts as shallow too, and leaves this one.
		if (shallow && type !== 'popstate') return true;
		if (!from || !to) return false;
		// The app changes the address of the page the dialog is over (a filter that names nothing).
		if (onclose) return type === 'goto' && from.url.pathname === to.url.pathname;
		return keeps?.(from.url, to.url) ?? false;
	}

	/** Whether the person follows a link that drops the changes on purpose. */
	function discards(navigation: BeforeNavigate): boolean {
		if (navigation.type !== 'link') return false;
		const { target } = navigation.event;
		return target instanceof Element && target.closest('[data-discards]') !== null;
	}

	beforeNavigate((navigation) => {
		if (!dirty || unsaved.leaving) return;
		// Closing the window or leaving the app: the browser's own question.
		if (navigation.type === 'leave') {
			navigation.cancel();
			return;
		}
		if (!navigation.to || stays(navigation) || discards(navigation)) return;
		navigation.cancel();
		const target = navigation.to.url;
		// How far the browser's back or forward button went; null for a link or a `goto`.
		const delta = navigation.type === 'popstate' ? navigation.delta : null;
		// The state the held navigation carried; none for a link.
		const held = heldState(target);
		unsaved.ask(uid, leave(target, delta, held));
	});

	onNavigate((navigation) => {
		if (onclose && !stays(navigation)) onclose(true);
	});

	// The navigation "Discard" let go on has arrived (or another one has): guard again.
	afterNavigate(() => unsaved.arrived());

	function leave(target: URL, delta: number | null, held: App.PageState | undefined): Going {
		return () =>
			unsaved.pass(() => {
				if (delta === null) return held ? gotoWithState(target, held) : goto(target);
				// SvelteKit went back to this entry when the navigation was cancelled: go again.
				return goInHistory(delta);
			});
	}
</script>

<ConfirmDialog
	bind:open={() => unsaved.owner === uid, (open) => !open && unsaved.close(uid)}
	title={question?.title ?? m.unsaved_title()}
	description={question?.hint ?? m.unsaved_hint()}
	confirmLabel={question?.confirm ?? m.unsaved_discard()}
	destructive={!question}
	onconfirm={() => unsaved.discard(uid)}
/>
