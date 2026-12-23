<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-document.md`.
	import Check from '@lucide/svelte/icons/check';
	import Link2 from '@lucide/svelte/icons/link-2';
	import X from '@lucide/svelte/icons/x';
	import { tick, untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { focusAfterDelete } from '#lib/after-delete.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import BeamTitle from '#lib/components/BeamTitle.svelte';
	import { openBeam, type BeamSource } from '#lib/beam.svelte.ts';
	import { refOf } from '#lib/fact-refs.svelte.ts';
	import ReferencePicker, {
		type Reference
	} from '#lib/components/templates/ReferencePicker.svelte';
	import { formatDate } from '#lib/i18n.ts';
	import { isKind, kindLabel, type IdentifierKind } from '#lib/identifiers.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { describeError, reportError } from '#lib/errors.ts';
	import { events } from '#lib/events.svelte.ts';
	import { latest } from '#lib/latest.ts';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import { Skeleton } from '#lib/components/ui/skeleton/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import SeriesBar from '#lib/components/document/SeriesBar.svelte';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';

	type Relations = components['schemas']['RelationsOut'];
	type Related = components['schemas']['RelatedOut'];
	/** The sources of Lekto's relations that rest on a number both documents show. */
	const NUMBERED: readonly string[] = ['fact', 'target'];

	// The relations of the document: the older documents it refers to, the newer ones
	// that refer to it, and Lekto's suggestions, each with what Lekto had as evidence. Who edits
	// the document relates it with another (the newer refers to the older), accepts or rejects a
	// suggestion, removes a relation, where they edit the newer of the two. A related document's
	// title opens both in the Beam, the newer first, the shared number marked in each (the eye
	// before the title says so); into the other document from there. The card loads as the
	// other cards do (a skeleton, then its rows; a load error on the card, web/DESIGN.md
	// "States") and reads the relations anew when they change elsewhere (`document.updated`
	// with `relations`, which both ends get) and after a break of the event stream.
	let {
		documentId,
		documentTitle = '',
		lookup
	}: { documentId: string; documentTitle?: string; lookup: Lookup | null } = $props();

	let relations = $state<Relations | null>(null);
	/** One of the documents the card shows. */
	const related = (id: string) =>
		[relations?.refers_to, relations?.referred_by, relations?.suggested].some((items) =>
			items?.some((item) => item.document.id === id)
		);
	let problem = $state<string | null>(null);
	let busy = $state(false);
	let adding = $state<Reference | null>(null);

	const newest = latest();
	/** Read the relations of `id`. What is shown stays until the answer; a failure stands on
	 * the card, above what was read before. */
	async function load(id: string = documentId) {
		const current = newest();
		try {
			const found = await unwrap(
				api.GET('/api/v1/documents/{id}/relations', { params: { path: { id } } })
			);
			if (id !== documentId || !current()) return;
			relations = found;
			problem = null;
		} catch (error) {
			if (id === documentId && current()) problem = describeError(error);
		}
	}

	$effect(() => {
		const id = documentId;
		relations = null;
		problem = null;
		void load(id);
		return events.subscribe((event) => {
			const changed =
				event.document_id === id &&
				event.type === 'document.updated' &&
				Array.isArray(event.fields) &&
				event.fields.includes('relations');
			// A related document went to the trash or came back, was hidden or shown again: it
			// shows so.
			const trashed =
				(event.type === 'document.trashed' ||
					event.type === 'document.restored' ||
					event.type === 'document.hidden' ||
					event.type === 'document.unhidden') &&
				related(event.document_id);
			if (changed || trashed) void load(id);
		});
	});

	// Read anew after a break of the stream.
	$effect(() => {
		if (events.generation === 0) return;
		untrack(() => void load());
	});

	/** Never fails: its error is told here. */
	async function act(call: () => Promise<Relations>, done: string) {
		busy = true;
		const current = newest();
		try {
			const changed = await call();
			if (current()) relations = changed;
			toast.success(done);
		} catch (error) {
			reportError(error);
			await load(); // as it is now
		} finally {
			busy = false;
		}
	}

	const relate = (other: string, done: string) =>
		act(
			() =>
				unwrap(
					api.POST('/api/v1/documents/{id}/relations', {
						params: { path: { id: documentId } },
						body: { document_id: other }
					})
				),
			done
		);
	/** The button of a row pressed last. */
	let pressed: HTMLElement | null = null;
	/** Once a row's button was answered: it lost the focus while it was busy, and the row may be
	 * gone with it. Then the focus goes on at the picker, else at the title. Someone who went on
	 * elsewhere meanwhile stays there. */
	async function placeFocus() {
		await tick();
		const at = document.activeElement;
		const closing = at?.closest('[role="alertdialog"]'); // the question of this very button
		if (at && at !== document.body && !closing) return;
		focusAfterDelete(
			pressed?.isConnected ? pressed : document.getElementById('relations-add'),
			document.getElementById('relations-title')
		);
	}
	// Removing a relation asks first; rejecting a suggestion does not (web/DESIGN.md).
	let removing = $state<{ id: string; title: string } | null>(null);

	const unrelate = (other: string, done: string) =>
		act(
			() =>
				unwrap(
					api.DELETE('/api/v1/documents/{id}/relations/{other_id}', {
						params: { path: { id: documentId, other_id: other } }
					})
				),
			done
		).then(placeFocus);

	// A document picked: related at once, the picker empty again; picked while another change
	// runs, once that is done (not dropped without a word).
	$effect(() => {
		const picked = adding;
		if (!picked || busy) return;
		adding = null;
		void relate(picked.id, m.relations_set());
	});

	const typeName = (id: string | null | undefined) =>
		lookup?.documentTypes.find((entry) => entry.id === id)?.name ?? null;

	/** Both documents in the Beam, the newer first, the number they share marked in each. */
	async function view(item: Related, older: boolean | null) {
		const other = item.document.id;
		const ids = older === false ? [other, documentId] : [documentId, other];
		const found = item.evidence as Record<string, unknown>;
		const kind = found.fact_kind;
		const shared = NUMBERED.includes(String(found.kind)) && typeof kind === 'string';
		let source: BeamSource | undefined;
		if (shared && isKind(kind) && found.value) {
			try {
				source = {
					kind: 'fact',
					identifier: kind as IdentifierKind,
					ref: await refOf(kind as IdentifierKind, String(found.value))
				};
			} catch {
				// Without the number's reference the pages show unmarked.
			}
		}
		openBeam(ids, other, documentTitle || m.relations_title(), source ? { source } : {});
	}

	/** What Lekto had, in words; a person's relation says so. */
	function evidence(item: Related): string {
		if (item.origin === 'person') return m.relations_by_person();
		const found = item.evidence as Record<string, unknown>;
		// A number both carry as one matter's.
		if (found.kind === 'fact' && typeof found.fact_kind === 'string') {
			return m.relations_evidence_fact({
				kind: kindLabel(found.fact_kind),
				value: String(found.value ?? '')
			});
		}
		if (found.kind === 'target' && typeof found.fact_kind === 'string') {
			return m.relations_evidence_target({
				kind: kindLabel(found.fact_kind),
				value: String(found.value ?? '')
			});
		}
		// The target in force on the document's date, without a number both carry.
		if (found.kind === 'target' && typeof found.date === 'string') {
			return m.relations_evidence_target_since({ date: formatDate(found.date) });
		}
		if (found.kind === 'period' && typeof found.period === 'string') {
			return m.relations_evidence_period({ period: found.period });
		}
		if (found.kind === 'letter_date' && typeof found.date === 'string') {
			return m.relations_evidence_letter({ date: formatDate(found.date) });
		}
		if (found.kind === 'mail') {
			return m.relations_evidence_mail({ subject: String(found.subject ?? '') });
		}
		return m.relations_by_lekto();
	}

	const groups = $derived(
		relations
			? [
					{ key: 'refers_to', title: m.relations_refers_to(), items: relations.refers_to ?? [] },
					{
						key: 'referred_by',
						title: m.relations_referred_by(),
						items: relations.referred_by ?? []
					},
					{ key: 'suggested', title: m.relations_suggested(), items: relations.suggested ?? [] }
				].filter((group) => group.items.length > 0)
			: []
	);
</script>

<Card.Root as="section" size="sm" aria-labelledby="relations-title">
	<div class="px-1 pb-1">
		<SectionTitle
			size="card"
			id="relations-title"
			tip={{ name: m.relations_title(), text: m.relations_hint() }}
		>
			{m.relations_title()}
		</SectionTitle>
	</div>
	{#if problem}
		<div class="px-1 py-2"><LoadProblem {problem} onretry={() => void load()} /></div>
	{:else if !relations}
		<div class="flex flex-col gap-2 px-1 py-2" aria-hidden="true">
			<Skeleton class="h-4 w-2/3" />
			<Skeleton class="h-4 w-1/2" />
		</div>
	{/if}
	{#if relations && groups.length === 0}
		<EmptyNote size="line" class="px-1">{m.relations_none()}</EmptyNote>
	{/if}
	{#each groups as group (group.key)}
		<Eyebrow as="h3" class="mt-2 px-1">{group.title}</Eyebrow>
		{#each group.items as item (item.document.id)}
			<!-- One in the trash stands dimmed, marked so: read only, and the relation with it. One
				hidden stands dimmed too, marked so. Dimmed is its icon; its text stays full. -->
			<div class="flex items-center gap-2 rounded-xl px-2.5 py-2">
				<Link2
					class={[
						'size-4 shrink-0 text-muted-foreground',
						(item.document.in_trash || item.document.hidden) && 'opacity-60'
					]}
					aria-hidden="true"
				/>
				<div class="flex min-w-0 flex-1 flex-col gap-0.5">
					<BeamTitle
						title={item.document.title}
						class="text-sm"
						onview={() =>
							view(
								item,
								group.key === 'refers_to' ? true : group.key === 'referred_by' ? false : null
							)}
					/>
					<span class="truncate text-xs text-muted-foreground">
						{[
							item.document.in_trash ? m.trash_related() : null,
							item.document.hidden ? m.hidden_related() : null,
							typeName(item.document.document_type_id),
							item.document.document_date ? formatDate(item.document.document_date) : null
						]
							.filter(Boolean)
							.join(' · ')}
					</span>
					<span class="text-xs text-muted-foreground">{evidence(item)}</span>
				</div>
				{#if item.changeable && group.key === 'suggested'}
					<IconButton
						variant="outline"
						size="sm"
						class="shrink-0"
						disabled={busy}
						label={m.relations_accept({ title: item.document.title })}
						hint={m.relations_accept_short()}
						onclick={(event) => {
							pressed = event.currentTarget;
							void relate(item.document.id, m.relations_accepted()).then(placeFocus);
						}}
					>
						<Check aria-hidden="true" />
					</IconButton>
				{/if}
				{#if item.changeable}
					<IconButton
						size="sm"
						class="shrink-0"
						disabled={busy}
						label={group.key === 'suggested'
							? m.relations_reject({ title: item.document.title })
							: m.relations_remove({ title: item.document.title })}
						hint={group.key === 'suggested'
							? m.relations_reject_short()
							: m.relations_remove_short()}
						onclick={(event) => {
							pressed = event.currentTarget;
							if (group.key === 'suggested') {
								void unrelate(item.document.id, m.relations_rejected());
							} else removing = item.document;
						}}
					>
						<X aria-hidden="true" />
					</IconButton>
				{/if}
			</div>
		{/each}
	{/each}
	{#if relations?.editable}
		<div class="mt-2 px-1">
			<ReferencePicker
				bind:value={adding}
				preselect={false}
				label={m.relations_add()}
				id="relations-add"
				exclude={documentId}
			/>
		</div>
	{/if}
	<SeriesBar {documentId} documentTitle={documentTitle || m.relations_title()} />
</Card.Root>

<ConfirmDialog
	bind:open={() => removing !== null, (next) => !next && (removing = null)}
	title={m.relations_remove({ title: removing?.title ?? '' })}
	description={m.relations_remove_confirm()}
	confirmLabel={m.relations_remove_short()}
	onconfirm={async () => {
		if (removing) await unrelate(removing.id, m.relations_removed());
	}}
/>
