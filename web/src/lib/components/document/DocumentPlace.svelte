<script lang="ts">
	import { goto } from '$app/navigation';
	import { documentHref, type Origin } from '#lib/addresses.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { isShortcut } from '#lib/key-shortcut.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import Stepper from '#lib/components/Stepper.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import type { Neighbours } from '#lib/step-places.svelte.ts';

	// Where the open document stands among those of the place it was opened from, the inbox or
	// the document list, with the ones before and after it (web/DESIGN.md, "Navigation between
	// list and detail"): at the end of the head's first row, the arrows at the edge; on a phone
	// only "2 von 135", and the row never breaks. Also where the document cannot be shown
	// (gone): one steps on from it.
	// J and K step as its arrows do (`lib/shortcuts.ts`).
	let { inbox, list }: { inbox: Neighbours | null; list: Neighbours | null } = $props();

	const place = $derived.by(() => {
		const inInbox = inbox !== null && inbox.position !== null;
		const among = inInbox ? inbox : list;
		if (!among || among.position === null) return null;
		const origin: Origin = inInbox ? 'inbox' : 'list';
		const where = {
			position: formatNumber(among.position),
			total: formatNumber(among.total)
		};
		return {
			label: inInbox ? m.doc_inbox_nav() : m.doc_list_nav(),
			text: phone.current
				? m.doc_position_short(where)
				: inInbox
					? m.doc_inbox_position(where)
					: m.doc_list_position(where),
			previous: among.previous ? documentHref(among.previous, origin) : null,
			next: among.next ? documentHref(among.next, origin) : null
		};
	});

	function keydown(event: KeyboardEvent) {
		if (!place) return;
		for (const [name, target] of [
			['documentNext', place.next],
			['documentPrevious', place.previous]
		] as const) {
			if (isShortcut(event, SHORTCUTS[name])) {
				event.preventDefault();
				if (target) void goto(target);
				return;
			}
		}
	}
</script>

<svelte:window onkeydown={keydown} />

{#if place}
	<Stepper
		class="ml-auto"
		side="end"
		{...place}
		previousLabel={m.doc_previous()}
		nextLabel={m.doc_next()}
		previousShortcut={SHORTCUTS.documentPrevious}
		nextShortcut={SHORTCUTS.documentNext}
	/>
{/if}
