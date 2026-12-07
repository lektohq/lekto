<script lang="ts">
	import { goto } from '$app/navigation';
	import { formatNumber } from '#lib/i18n.ts';
	import { isShortcut } from '#lib/key-shortcut.ts';
	import { SHORTCUTS } from '#lib/shortcuts.ts';
	import Stepper from '#lib/components/Stepper.svelte';
	import { inboxDocument, listDocument, type Neighbours } from '#lib/document-view.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';

	// Where the open document stands among those of the place it was opened from, the inbox or
	// the document list, with the ones before and after it (web/DESIGN.md, "Navigation between
	// list and detail"): at the end of the head's first row, the arrows at the edge; on a phone
	// only "2 von 135", and the row never breaks. Also where the document cannot be shown
	// (gone): one steps on from it.
	// J and K step as its arrows do (`lib/shortcuts.ts`).
	let { inbox, list }: { inbox: Neighbours | null; list: Neighbours | null } = $props();

	const steps = $derived.by(() => {
		if (inbox && inbox.position !== null) {
			return {
				previous: inbox.previous ? inboxDocument(inbox.previous) : null,
				next: inbox.next ? inboxDocument(inbox.next) : null
			};
		}
		if (list && list.position !== null) {
			return {
				previous: list.previous ? listDocument(list.previous) : null,
				next: list.next ? listDocument(list.next) : null
			};
		}
		return null;
	});

	function keydown(event: KeyboardEvent) {
		if (!steps) return;
		for (const [name, target] of [
			['documentNext', steps.next],
			['documentPrevious', steps.previous]
		] as const) {
			if (isShortcut(event, SHORTCUTS[name].keys[0][0])) {
				event.preventDefault();
				if (target) void goto(target);
				return;
			}
		}
	}
</script>

<svelte:window onkeydown={keydown} />

{#if inbox && inbox.position !== null}
	<Stepper
		class="ml-auto"
		side="end"
		label={m.doc_inbox_nav()}
		text={phone.current
			? m.doc_position_short({
					position: formatNumber(inbox.position),
					total: formatNumber(inbox.total)
				})
			: m.doc_inbox_position({
					position: formatNumber(inbox.position),
					total: formatNumber(inbox.total)
				})}
		previous={inbox.previous ? inboxDocument(inbox.previous) : null}
		next={inbox.next ? inboxDocument(inbox.next) : null}
		previousLabel={m.doc_previous()}
		nextLabel={m.doc_next()}
		previousShortcut={SHORTCUTS.documentPrevious}
		nextShortcut={SHORTCUTS.documentNext}
	/>
{:else if list && list.position !== null}
	<Stepper
		class="ml-auto"
		side="end"
		label={m.doc_list_nav()}
		text={phone.current
			? m.doc_position_short({
					position: formatNumber(list.position),
					total: formatNumber(list.total)
				})
			: m.doc_list_position({
					position: formatNumber(list.position),
					total: formatNumber(list.total)
				})}
		previous={list.previous ? listDocument(list.previous) : null}
		next={list.next ? listDocument(list.next) : null}
		previousLabel={m.doc_previous()}
		nextLabel={m.doc_next()}
		previousShortcut={SHORTCUTS.documentPrevious}
		nextShortcut={SHORTCUTS.documentNext}
	/>
{/if}
