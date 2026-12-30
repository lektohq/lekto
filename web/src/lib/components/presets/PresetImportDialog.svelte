<script lang="ts" module>
	/** How a preset comes in: chosen from `lektohq/lekto-presets`, or pasted. */
	export type PresetWay = 'catalog' | 'paste';
</script>

<script lang="ts">
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import { coalesced, TYPING_PAUSE_MS } from '#lib/coalesce.ts';
	import EditorShell, { TALL } from '#lib/components/EditorShell.svelte';
	import FieldDialog from '#lib/components/FieldDialog.svelte';
	import MasterDataDialog from '#lib/components/MasterDataDialog.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import PresetCatalog from '#lib/components/presets/PresetCatalog.svelte';
	import PresetPaste from '#lib/components/presets/PresetPaste.svelte';
	import PresetPreview from '#lib/components/presets/PresetPreview.svelte';
	import SecretDialog from '#lib/components/SecretDialog.svelte';
	import { describeError } from '#lib/errors.ts';
	import { formatList, formatNumber, quoted } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { KINDS, kindOfScope, type SimpleKind } from '#lib/masterdata-api.ts';
	import { loadRuleLookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phoneFrame } from '#lib/phone.svelte.ts';
	import {
		catalog,
		counts,
		countsText,
		decided,
		Decisions,
		importPreset,
		keyOf,
		namedThing,
		type PresetDecision,
		type PresetEntry,
		type PresetImport,
		type PresetKind,
		type PresetLookup,
		type PresetPreview as Preview,
		type PresetSource,
		type PresetThing,
		preview,
		TAG_SCOPES,
		targetMissing
	} from '#lib/presets.ts';
	import { stillHere } from '#lib/still-here.ts';
	import {
		DRAFT_KINDS,
		DraftNames,
		draftField,
		draftFields,
		draftItem,
		draftTags,
		draftTypes,
		fieldSettings,
		itemSettings
	} from '#lib/preset-drafts.ts';

	// Import a preset in two steps (web/DESIGN.md, "Presets"): choose it (from
	// `lektohq/lekto-presets`, `kinds` only where the dialog was opened for one kind, or pasted
	// as YAML), then see what the import would do and decide each thing's target; nothing is
	// saved before "Übernehmen", and then all of it or nothing. Every choice in the preview asks
	// for it again. A type, tag or field the import makes opens in its full editor, filled in
	// from the preset ("Bearbeiten"); what it takes goes back into the preview as the settings
	// to make it with. A webhook made shows its secret once afterwards, as one made by hand does.
	let {
		open = $bindable(false),
		title,
		kinds = null,
		way = 'catalog',
		onimported
	}: {
		open?: boolean;
		title: string;
		/** The kinds offered from the catalog; null: all. */
		kinds?: readonly PresetKind[] | null;
		/** Where the dialog starts. */
		way?: PresetWay;
		/** Called with what was imported, after it was. */
		onimported?: (result: PresetImport) => void;
	} = $props();

	let step = $state<'choose' | 'preview'>('choose');
	let tab = $state<PresetWay>('catalog');
	let entries = $state<PresetEntry[] | null>(null);
	let catalogProblem = $state<{ text: string; retry: boolean } | null>(null);
	let chosen = $state<string[]>([]);
	let yaml = $state('');
	let source = $state<PresetSource | null>(null);
	let decisions = $state(new Decisions());
	let current = $state<Preview | null>(null);
	// Each thing as the first preview showed it, before its settings changed.
	let origins = $state<ReadonlyMap<string, PresetThing>>(new Map());
	// The thing whose editor is open.
	let editing = $state<PresetThing | null>(null);
	let lookup = $state<PresetLookup | null>(null);
	// The preview does not know the last choice yet: it is asked about, or that failed. Taken is
	// only what the preview shows.
	let refreshing = $state(false);
	let problem = $state<string | null>(null);
	let secrets = $state<{ name: string; secret: string }[]>([]);

	// Each opening starts anew, where it was opened: the catalog and what to assign to as well,
	// which the last import may have changed. Closed, it asks for no preview any more.
	$effect(() => {
		if (!open) return;
		untrack(() => {
			step = 'choose';
			tab = way;
			entries = null;
			catalogProblem = null;
			lookup = null;
			chosen = [];
			yaml = '';
			source = null;
			current = null;
			decisions = new Decisions();
		});
		return () => again.cancel();
	});

	$effect(() => {
		if (open && tab === 'catalog' && entries === null && catalogProblem === null)
			untrack(() => void loadCatalog());
	});

	const nextCatalog = latest();
	async function loadCatalog() {
		const mine = nextCatalog();
		catalogProblem = null;
		try {
			const found = await catalog();
			if (mine()) entries = found;
		} catch (error) {
			if (!mine()) return;
			// Switched off on this server: trying again changes nothing.
			const off = error instanceof ApiError && error.problem?.reason?.code === 'preset_source_off';
			catalogProblem = { text: describeError(error), retry: !off };
		}
	}

	async function lookupOnce(): Promise<PresetLookup> {
		if (lookup) return lookup;
		const [master, lenses] = await Promise.all([
			loadRuleLookup(),
			unwrap(api.GET('/api/v1/lenses'))
		]);
		return { ...master, lenses: lenses.map(({ id, name }) => ({ id, name })) };
	}

	const ready = $derived(tab === 'catalog' ? chosen.length > 0 : yaml.trim() !== '');

	async function submit() {
		if (step === 'choose') {
			const next: PresetSource = tab === 'catalog' ? { paths: [...chosen] } : { yaml };
			const [found, loaded] = await Promise.all([preview(next, []), lookupOnce()]);
			forget();
			source = next;
			decisions = new Decisions();
			current = found;
			origins = new Map(found.things.map((thing) => [keyOf(thing.kind, thing.name), thing]));
			lookup = loaded;
			step = 'preview';
			return;
		}
		if (!source) return;
		const still = here();
		const result = await importPreset(source, decisions.list);
		const made = result.things.filter((thing) => thing.action === 'created').length;
		const changed = result.things.filter((thing) => thing.action === 'changed').length;
		const imported =
			made + changed === 0
				? m.preset_imported_nothing()
				: m.preset_imported({
						parts: formatList(countsText({ created: made, changed, mapped: 0, refused: 0 }))
					});
		// The secrets stand in this dialog alone.
		if (result.secrets.length > 0 && !still())
			toast.warning(imported, { description: unseen(result.secrets) });
		else toast.success(imported);
		secrets = result.secrets;
		onimported?.(result);
	}

	const here = stillHere();
	const unseen = (of: { name: string }[]) =>
		m.webhook_secret_unseen({ names: formatList(of.map(({ name }) => quoted(name))) });

	/** The secret in view is put away: on to the next. Who leaves the page sees no other. */
	function secretClosed(leaving = false) {
		const next = secrets.slice(1);
		secrets = leaving ? [] : next;
		if (leaving && next.length > 0) toast.warning(unseen(next));
	}

	// A choice in the preview: asked again a moment after the last one (a URL typed letter by
	// letter), the newest answer kept.
	const begin = latest();
	const again = coalesced(() => void refresh(), TYPING_PAUSE_MS);
	function decide(decision: PresetDecision) {
		decisions = decisions.with(decision);
		refreshing = true;
		again();
	}

	/** Another preview takes the place of the one the choices were made in: what they asked for,
	 * or are about to, changes nothing any more. */
	function forget() {
		again.cancel();
		begin();
		refreshing = false;
		problem = null;
	}

	async function refresh() {
		if (!source) return;
		const mine = begin();
		refreshing = true;
		try {
			const found = await preview(source, decisions.list);
			if (!mine()) return;
			current = found;
			problem = null;
		} catch (error) {
			if (mine()) problem = describeError(error);
		} finally {
			if (mine()) refreshing = false;
		}
	}

	// The names of the import and the ids here, for the editor of one it makes.
	const names = $derived(current && lookup ? new DraftNames(current, decisions, lookup) : null);
	const draft = $derived(
		editing && names && editing.kind !== 'field' ? draftItem(editing, names) : null
	);
	const draftKind = $derived<SimpleKind | null>(
		editing === null || editing.kind === 'field'
			? null
			: editing.kind === 'document_type'
				? 'document-types'
				: kindOfScope(TAG_SCOPES[editing.kind] ?? 'document')
	);

	/** The settings the editor took, as the ones to make `thing` with. */
	function take(thing: PresetThing, settings: Record<string, unknown>) {
		decide(decided(decisions, thing, { target: 'create', settings }));
	}

	// What is to be assigned and misses its target, in the order of the preview.
	const missing = $derived(
		current
			? [...current.references, ...current.things].filter(({ kind, name }) =>
					targetMissing(decisions.of(kind, name))
				)
			: []
	);
	const summary = $derived(current ? countsText(counts(current)) : []);
	const footNote = $derived(
		step === 'preview'
			? problem
				? m.preset_stale()
				: missing.length > 0
					? m.preset_targets_missing({ names: formatList(missing.map(namedThing)) })
					: summary.length > 0
						? m.preset_takes({ parts: formatList(summary) })
						: m.preset_takes_nothing()
			: tab === 'catalog' && chosen.length > 0
				? chosen.length === 1
					? m.preset_chosen_one()
					: m.preset_chosen({ count: formatNumber(chosen.length) })
				: undefined
	);
</script>

<EditorShell
	bind:open
	{title}
	shortTitle={m.preset_import()}
	description={step === 'preview' ? m.preset_preview_intro() : undefined}
	size="xl"
	class={TALL}
	tabs={step === 'choose'
		? [
				{ value: 'catalog', label: m.preset_way_catalog() },
				{ value: 'paste', label: m.preset_way_paste() }
			]
		: undefined}
	bind:tab={() => tab, (value) => (tab = value as PresetWay)}
	stay={step === 'choose'}
	back={step === 'preview' ? () => (step = 'choose') : undefined}
	submitLabel={step === 'choose' ? m.preset_to_preview() : m.preset_apply()}
	shortSubmitLabel={step === 'choose' ? m.preset_next() : m.preset_apply()}
	disabled={step === 'choose' ? !ready : refreshing || problem !== null || missing.length > 0}
	{footNote}
	action={submit}
>
	{#if step === 'choose'}
		{#if tab === 'catalog'}
			{#if catalogProblem}
				<LoadProblem
					problem={catalogProblem.text}
					onretry={catalogProblem.retry ? loadCatalog : undefined}
				/>
				<p class="text-sm text-muted-foreground">{m.preset_paste_instead()}</p>
			{/if}
			{#if entries}
				<PresetCatalog {entries} {kinds} bind:chosen />
			{:else if !catalogProblem}
				<Loading />
			{/if}
		{:else}
			<PresetPaste bind:yaml />
		{/if}
	{:else if current && lookup}
		{#if problem}<LoadProblem {problem} onretry={refresh} />{/if}
		<PresetPreview
			preview={current}
			{origins}
			{decisions}
			{lookup}
			ondecide={decide}
			editable={DRAFT_KINDS}
			onedit={(thing) => (editing = thing)}
		/>
	{/if}
	{#if phoneFrame.current && footNote}
		<!-- The phone has no footer: what is chosen or taken ends the body. -->
		<p class="text-meta text-muted-foreground">{footNote}</p>
	{/if}
</EditorShell>

{#if editing && names && lookup && draft && draftKind}
	{const thing = $derived(editing)}
	{const before = $derived(draft)}
	<MasterDataDialog
		bind:open={() => editing !== null, (value) => (editing = value ? editing : null)}
		title={KINDS[draftKind].add()}
		shortTitle={KINDS[draftKind].add()}
		kind={draftKind}
		{draft}
		tags={draftTags(lookup, names)}
		fields={draftFields(lookup, names)}
		submitLabel={m.preset_draft_take()}
		onsubmit={async (values) => take(thing, itemSettings(thing, values, before, names))}
	/>
{:else if editing?.kind === 'field' && names && lookup}
	{const thing = $derived(editing)}
	<FieldDialog
		bind:open={() => editing !== null, (value) => (editing = value ? editing : null)}
		types={draftTypes(lookup, names)}
		draft={{
			field: draftField(thing, names),
			ontake: (body) => take(thing, fieldSettings(thing, body, names))
		}}
		onsaved={() => {}}
	/>
{/if}

<SecretDialog
	secret={secrets[0]?.secret ?? null}
	title={m.webhook_secret_title({ name: secrets[0]?.name ?? '' })}
	description={m.webhook_secret_hint()}
	onclose={secretClosed}
/>
