<script lang="ts">
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import Stepper from '#lib/components/Stepper.svelte';
	import { events } from '#lib/events.svelte.ts';
	import { browserZone, formatDate } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { m } from '#lib/paraglide/messages.js';

	type Place = components['schemas']['SeriesPlaceOut'];
	type Neighbour = components['schemas']['SeriesDocumentOut'];

	// Where the document stands in its series (one contact and type at a steady interval): a
	// `Stepper` to the document before and after it, each opening in the Beam, and for the
	// newest when the next is due, that it is overdue or that the series ended, as the overview
	// says it. Nothing for a document in no series, nor when it cannot be read.
	let { documentId, documentTitle }: { documentId: string; documentTitle: string } = $props();

	let place = $state<Place | null>(null);
	const zone = browserZone();

	const newest = latest();
	async function load(id: string) {
		const current = newest();
		try {
			const found = await unwrap(
				api.GET('/api/v1/documents/{id}/series', {
					params: { path: { id }, query: { tz: zone } }
				})
			);
			if (id === documentId && current()) place = found ?? null;
		} catch {
			if (id === documentId && current()) place = null;
		}
	}

	$effect(() => {
		const id = documentId;
		place = null;
		void load(id);
		// Its contact, type or date changed: its series may have.
		return events.subscribe((event) => {
			if (event.document_id === id && event.type === 'document.updated') void load(id);
		});
	});

	const step = (item: Neighbour | null | undefined) =>
		item ? () => openBeam([item.id], item.id, documentTitle) : null;
	const text = $derived.by(() => {
		if (place?.state === 'ended') return m.series_ended();
		if (!place?.next_date) return m.series_title();
		const date = formatDate(place.next_date);
		return place.state === 'overdue' ? m.series_overdue({ date }) : m.series_expected({ date });
	});
</script>

{#if place}
	<div class="mt-2 border-t border-border px-1 pt-2">
		<Stepper
			label={m.series_title()}
			{text}
			side="end"
			previous={step(place.previous)}
			next={step(place.next)}
			previousLabel={m.series_previous()}
			nextLabel={m.series_next()}
		/>
	</div>
{/if}
