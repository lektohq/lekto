<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-master-data.md`.
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import { openBeam } from '#lib/beam.svelte.ts';
	import { latest } from '#lib/latest.ts';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import AdviceBadge from '#lib/components/AdviceBadge.svelte';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import Mark from '#lib/components/Mark.svelte';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { describeError } from '#lib/errors.ts';
	import { shown } from '#lib/facts.ts';
	import { formatDate, formatNumber } from '#lib/i18n.ts';
	import { kindLabel } from '#lib/identifiers.ts';
	import { logoFetching } from '#lib/logos.ts';
	import {
		decideOne,
		type OpenAction,
		type OpenDetail,
		type OpenIdentifier,
		targetName
	} from '#lib/open-identifiers.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';

	// An open identifier opened from the list (web/DESIGN.md, "Lists": the title opens it):
	// where it is open, where it stands in its newest documents (the text around it, the value
	// marked), and the decision. A learned one is decided at its contact; a suggestion names its
	// contact or the person whose profile takes it. "Übernehmen" is the primary action, "Verwerfen" the second
	// way out at the start of the footer. One the list does not show (after a reload) is named by its
	// kind until its detail is there, and can be decided from then on.
	let {
		open = $bindable(false),
		wanted,
		listed = null,
		ondecided,
		ongone
	}: {
		open?: boolean;
		/** The identifier to show, by its kind and reference. */
		wanted: { kind: OpenIdentifier['kind']; ref: string } | null;
		/** It as the list has it, shown at once; else as its detail tells. */
		listed?: OpenIdentifier | null;
		ondecided: (action: OpenAction) => void;
		/** It is no longer open (decided meanwhile, after a reload): the dialog closes. */
		ongone: () => void;
	} = $props();

	let detail = $state<OpenDetail | null>(null);
	let problem = $state<string | null>(null);
	const begin = latest();
	const item = $derived(listed ?? detail?.identifier ?? null);

	async function load(asked: { kind: OpenIdentifier['kind']; ref: string }) {
		const current = begin();
		detail = null;
		problem = null;
		try {
			const found = await unwrap(
				api.GET('/api/v1/identifiers/open/{kind}/{ref}', {
					params: { path: { kind: asked.kind, ref: asked.ref } }
				})
			);
			if (!current()) return;
			detail = found;
		} catch (error) {
			if (!current()) return;
			if (error instanceof ApiError && error.status === 404) {
				toast.info(describeError(error));
				ongone();
				return;
			}
			problem = describeError(error);
		}
	}

	$effect(() => {
		if (!open || !wanted) return;
		void load(wanted);
	});
	const again = () => void (wanted && load(wanted));

	/** A place's document in the Beam, paging through the places, each marked. */
	function view(document: string) {
		if (!detail || !item) return;
		openBeam(
			detail.places.map((place) => place.document_id),
			document,
			title,
			{ source: { kind: 'open', identifier: item.kind, ref: item.ref } }
		);
	}

	const title = $derived(
		item ? `${kindLabel(item.kind)} ${shown(item)}` : wanted ? kindLabel(wanted.kind) : ''
	);
	const description = $derived.by(() => {
		if (!item) return '';
		if (item.source === 'learned') {
			return m.open_learned_at({
				contact: item.contacts[0]?.name ?? '',
				count: formatNumber(item.documents)
			});
		}
		const one = item.documents === 1;
		if (item.person) {
			const person = item.person.name;
			return one
				? m.open_suggested_person_one({ person })
				: m.open_suggested_person({ person, count: formatNumber(item.documents) });
		}
		const contact = targetName(item);
		return one
			? m.open_suggested_contact_one({ contact })
			: m.open_suggested_contact({ contact, count: formatNumber(item.documents) });
	});

	// Whose it becomes; on a phone the bar on top shows the verb alone, and the text names whose.
	const submitLabel = $derived.by(() => {
		if (item?.source !== 'suggested') return m.open_confirm();
		return item.person
			? m.open_confirm_profile({ person: item.person.name })
			: m.open_confirm_at({ contact: targetName(item) });
	});

	// A domain also brings its contact's logo, where Lekto fetches logos.
	const domain = $derived(item?.source === 'suggested' && !item.person);
	let logos = $state(false);
	$effect(() => {
		if (open && domain) void logoFetching().then((fetches) => (logos = fetches));
	});

	const hint = $derived.by(() => {
		if (!item) return '';
		if (item.source === 'learned') return m.open_dialog_hint_learned();
		if (!domain) return m.open_dialog_hint_suggested_person();
		return logos
			? m.open_dialog_hint_suggested_contact_logo()
			: m.open_dialog_hint_suggested_contact();
	});

	async function run(action: OpenAction) {
		if (!item) return;
		await decideOne({ kind: item.kind, value: item.value, action, contact_id: null });
		ondecided(action);
	}
</script>

<FormDialog
	bind:open
	inEntry
	{title}
	{description}
	{submitLabel}
	shortSubmitLabel={m.open_confirm()}
	disabled={!item}
	action={() => run('confirm')}
	alternative={{ label: m.open_reject(), disabled: !item, action: () => run('reject') }}
>
	{#if !item}
		<PanelState {problem} loading onretry={again} />
	{:else}
		{#if item.recommendation}
			<p class="flex flex-wrap items-center gap-2 text-meta">
				<AdviceBadge advice={item.recommendation} />
				<span class="text-muted-foreground">{reasonText(item.recommendation.reason)}</span>
			</p>
		{/if}
		<div class="flex flex-col gap-2">
			<Eyebrow>{m.open_places()}</Eyebrow>
			<PanelState
				{problem}
				loading={!detail}
				empty={detail?.places.length === 0 ? m.open_places_none() : null}
				size="sm"
				onretry={again}
			>
				<ul class="flex flex-col gap-2">
					{#each detail?.places ?? [] as place (place.document_id)}
						<Card.Root as="li" size="sm" class="flex flex-col gap-2">
							<!-- The title opens the Beam; on a phone date and role stand below it. -->
							<div class="flex flex-wrap items-center gap-x-2 gap-y-1 sm:flex-nowrap">
								<BeamTitle
									title={place.title}
									class="flex-1 max-sm:basis-full"
									onview={() => view(place.document_id)}
								/>
								<span class="shrink-0 text-meta text-muted-foreground tabular-nums">
									{formatDate(place.date)}
								</span>
							</div>
							{#if place.excerpt}
								<p class="rounded-xl bg-surface px-3 py-2 text-meta break-words">
									{place.excerpt.before}<Mark>{place.excerpt.match}</Mark>{place.excerpt.after}
								</p>
							{:else}
								<p class="text-meta text-muted-foreground">{m.open_place_no_text()}</p>
							{/if}
						</Card.Root>
					{/each}
				</ul>
			</PanelState>
		</div>
		<p class="text-meta text-muted-foreground">{hint}</p>
	{/if}
</FormDialog>
