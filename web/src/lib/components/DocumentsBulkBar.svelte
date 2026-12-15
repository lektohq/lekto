<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-lists.md`.
	import ResubmitDialog from '#lib/components/document/ResubmitDialog.svelte';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Ellipsis from '@lucide/svelte/icons/ellipsis';
	import Shapes from '@lucide/svelte/icons/shapes';
	import Tag from '@lucide/svelte/icons/tag';
	import Users from '@lucide/svelte/icons/users';
	import X from '@lucide/svelte/icons/x';
	import type { components } from '#lib/api/schema.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import BulkFieldDialog, { type TypeCount } from '#lib/components/BulkFieldDialog.svelte';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import ReprocessFields from '#lib/components/ReprocessFields.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import Select from '#lib/components/Select.svelte';
	import SelectionBar from '#lib/components/SelectionBar.svelte';
	import SelectionChooser from '#lib/components/SelectionChooser.svelte';
	import TagPicker from '#lib/components/TagPicker.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import * as DropdownMenu from '#lib/components/ui/dropdown-menu/index.ts';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Progress } from '#lib/components/ui/progress/index.ts';
	import { reportError } from '#lib/errors.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { spaceOptions, type Lookup } from '#lib/masterdata.svelte.ts';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { descendants, isReprocessNode, pipeline, type GraphNode } from '#lib/pipeline.ts';
	import { readBySetting, type Vision } from '#lib/vision.ts';
	import { session } from '#lib/session.svelte.ts';
	import { MAX_CHOSEN, MODEL_CALLS, WARN_ABOVE, bulkDocuments, bulkResult } from '#lib/bulk.ts';
	import {
		type BulkAction,
		type BulkOperation,
		type BulkRun,
		type BulkSelection
	} from '#lib/bulk.svelte.ts';

	type ReprocessNode = components['schemas']['ReprocessNode'];

	// The bar of the selection mode of the documents list (web/DESIGN.md, "Choosing many"): an
	// X that ends the mode, "Auswählen" (a menu: this page, all N hits, none, end the mode), how
	// many are chosen, and the actions, pale while none is (Tags, Kontakt, Typ, and under "Mehr"
	// Thema, Feld, Wiedervorlegen, Ausblenden, Einblenden, Space, Zusammenführen, Bestätigen, Neu
	// verarbeiten, In den Papierkorb).
	// "Zusammenführen" opens "PDF bearbeiten" with the pages of every chosen document (`merge`);
	// where it cannot be, it stands pale with why. Each action but confirming opens its dialog;
	// reprocessing names the exact count. Into the trash goes without one for documents chosen
	// one by one (the toast takes them back), with one naming the count for every hit; hiding and
	// showing again go the same way. The action runs in the background (`run`, owned by the
	// page): the bar shows how far it has come in place of its actions.
	let {
		count,
		all,
		offerAll,
		limit,
		capped,
		unknown = false,
		selection,
		run,
		lookup,
		onpage,
		onall,
		onclear,
		onend,
		merge = null,
		types = null,
		sums = null,
		height = $bindable(0)
	}: {
		/** How many documents are chosen. */
		count: number;
		/** Every hit of the search and filters is chosen, not ids. */
		all: boolean;
		/** The hits to offer "Alle N Treffer auswählen" for (more than the page shows). */
		offerAll: number | null;
		/** More hits than one action takes: the most it takes. */
		limit: number | null;
		/** The search reaches fewer hits than it found. */
		capped: number | null;
		/** The search does not know all its hits (its total is a lower bound): no action takes
		 * them all. */
		unknown?: boolean;
		selection: () => BulkSelection;
		/** The action on the choice as the page follows it. */
		run: BulkRun;
		lookup: Lookup | null;
		onpage: () => void;
		onall: () => void;
		/** Choose none. */
		onclear: () => void;
		/** End the selection mode. */
		onend: () => void;
		/** The bar's height as it stands (`SelectionBar`). */
		height?: number;
		/** Merging the chosen documents: why it cannot be now (null: it can), and its start. */
		merge?: { blocked: string | null; start: () => void } | null;
		/** The document types of the chosen documents, counted, for "Feld setzen"; null where
		 * the page does not know them. */
		types?: readonly TypeCount[] | null;
		/** What the chosen documents add up to, in a lens that sums (`lib/sums.ts`). */
		sums?: string | null;
	} = $props();

	const running = $derived(run.operation);
	// More documents chosen one by one than an action takes by id: the bar says so and holds
	// its actions, instead of a refusal after the click.
	const tooMany = $derived(!all && count > MAX_CHOSEN);
	const held = $derived(count === 0 || tooMany);

	let dialog = $state<
		| 'tags'
		| 'contact'
		| 'type'
		| 'topic'
		| 'field'
		| 'resubmit'
		| 'move'
		| 'reprocess'
		| 'delete'
		| 'hide'
		| 'unhide'
		| null
	>(null);
	const open = (which: typeof dialog) => () => (dialog = which);
	/** The `open` of the dialog `which`, to bind. */
	const shown = (which: NonNullable<typeof dialog>) => dialog === which;
	const showing = (which: NonNullable<typeof dialog>) => (value: boolean) => {
		if (value) dialog = which;
		else if (dialog === which) close();
	};

	let adding = $state<string[]>([]);
	let removing = $state<string[]>([]);
	let contact = $state('');
	let documentType = $state('');
	let topic = $state('');
	let space = $state('');
	let fromNode = $state<ReprocessNode>('ocr');
	let graph = $state<GraphNode[]>([]);
	let vision = $state<Vision | null>(null);

	const documents = $derived(bulkDocuments(count));
	const spaces = $derived(lookup ? spaceOptions(lookup.spaces, lookup.users, session.user) : []);
	const nodes = $derived(
		graph
			.map((entry) => entry.node)
			.filter(isReprocessNode)
			.map((node) => ({ value: node, label: NODE_LABELS[node]() }))
	);
	// From the model's step on, every document asks the model (proposal and facts).
	const asksModel = $derived(
		fromNode === 'signal_llm' || descendants(graph, fromNode).has('signal_llm')
	);
	// From the text recognition on, the VLM reads by itself as set (`LEKTO_VISION_READ`): a
	// warning says so before the person starts it, for every document chosen.
	const visionWarning = $derived(fromNode === 'ocr' ? readBySetting(vision) : null);

	async function startReprocess() {
		dialog = 'reprocess';
		if (graph.length === 0) {
			try {
				const found = await pipeline();
				graph = found.nodes;
				vision = found.vision;
			} catch (error) {
				reportError(error);
			}
		}
	}

	/** Start `action` on the selection; the page follows it until it ends. */
	async function start(action: BulkAction) {
		await run.start(selection(), action);
		close();
	}

	// Into the trash: documents chosen one by one at once, the toast takes them back; every hit
	// of the search and filters after asking.
	async function trash() {
		if (all) {
			dialog = 'delete';
			return;
		}
		try {
			await start({ kind: 'delete' });
		} catch (error) {
			reportError(error);
		}
	}

	/** An action without a dialog: confirm; hide and show again for documents chosen one by one,
	 * after asking for every hit of the search and filters. */
	async function at(kind: 'confirm' | 'hide' | 'unhide') {
		if (all && kind !== 'confirm') {
			dialog = kind;
			return;
		}
		try {
			await start({ kind });
		} catch (error) {
			reportError(error);
		}
	}

	/** No dialog open, and the next one starts empty. */
	function close() {
		dialog = null;
		adding = [];
		removing = [];
		contact = '';
		documentType = '';
		topic = '';
		space = '';
	}
</script>

<!-- Before the count: the X that ends the mode and, on a desktop, the chooser. -->
{#snippet lead()}
	<IconButton label={m.bulk_mode_end()} onclick={onend}>
		<X aria-hidden="true" />
	</IconButton>
	{#if !phone.current}{@render chooser()}{/if}
{/snippet}

<!-- How far the action has come, in place of the hint and the actions. -->
{#snippet progress(operation: BulkOperation)}
	{@const running = m.bulk_running({
		done: formatNumber(operation.done),
		total: formatNumber(operation.total)
	})}
	<span class="flex min-w-0 items-center gap-3">
		<Progress
			value={operation.done}
			max={Math.max(operation.total, 1)}
			class="max-w-48"
			aria-label={running}
		/>
		<span aria-live="polite">{running}</span>
	</span>
{/snippet}

<!-- How far the choice reaches, in words. -->
{#snippet reach()}
	{#if all && capped !== null}
		{m.bulk_all_hits_capped({ count: formatNumber(capped) })}
	{:else if all}
		{m.bulk_all_hits()}
	{:else if count === 0}
		{m.bulk_tap_hint()}
	{:else if tooMany}
		{m.bulk_chosen_limit({ max: formatNumber(MAX_CHOSEN) })}
	{:else if limit !== null}
		{m.bulk_limit({ max: formatNumber(limit) })}
	{:else if unknown}
		{m.bulk_search_too_wide()}
	{/if}
{/snippet}

<!-- What the last action skipped stays within reach until the next one (web/DESIGN.md,
"Choosing many"). -->
{#snippet idle()}
	{#if run.last}
		{@const last = run.last}
		<span class="flex min-w-0 flex-wrap items-baseline gap-x-2">
			<span>
				{bulkResult(last)} · {m.bulk_skipped({ count: formatNumber(last.skipped.length) })}
			</span>
			<Button variant="link" size="inline" onclick={() => (run.skipped = last)}>
				{m.bulk_details()}
			</Button>
		</span>
	{/if}
	{#if !run.last || count > 0}{@render reach()}{/if}
	{#if sums && count > 0 && !tooMany}
		<span class="text-foreground tabular-nums">{sums}</span>
	{/if}
{/snippet}

{#snippet actions()}
	<Button variant="outline" size="sm" disabled={held} onclick={open('tags')}>
		<Tag aria-hidden="true" />
		{m.field_tags()}
	</Button>
	<Button variant="outline" size="sm" disabled={held} onclick={open('contact')}>
		<Users aria-hidden="true" />
		{m.field_contact()}
	</Button>
	<Button variant="outline" size="sm" disabled={held} onclick={open('type')}>
		<Shapes aria-hidden="true" />
		{m.bulk_type()}
	</Button>
	<DropdownMenu.Root>
		<DropdownMenu.Trigger disabled={held}>
			{#snippet child({ props })}
				<Button {...props} variant="outline" size="sm">
					<Ellipsis aria-hidden="true" />
					{m.bulk_more()}
					<ChevronDown aria-hidden="true" />
				</Button>
			{/snippet}
		</DropdownMenu.Trigger>
		<DropdownMenu.Content align="end" class="w-56">
			<DropdownMenu.Item onSelect={open('topic')}>{m.bulk_set_topic()}</DropdownMenu.Item>
			{#if lookup && lookup.fields.length > 0}
				<DropdownMenu.Item onSelect={open('field')}>{m.bulk_set_field()}</DropdownMenu.Item>
			{/if}
			<DropdownMenu.Item onSelect={open('resubmit')}>
				{m.document_resubmit_more()}
			</DropdownMenu.Item>
			<DropdownMenu.Item onSelect={() => at('hide')}>{m.document_hide()}</DropdownMenu.Item>
			<DropdownMenu.Item onSelect={() => at('unhide')}>{m.document_unhide()}</DropdownMenu.Item>
			<DropdownMenu.Item onSelect={open('move')}>{m.bulk_move()}</DropdownMenu.Item>
			{#if merge}
				<DropdownMenu.Item
					disabled={merge.blocked !== null}
					onSelect={merge.start}
					class="flex-col items-start gap-0.5"
				>
					<span>{m.bulk_merge()}</span>
					{#if merge.blocked}
						<span class="text-meta text-muted-foreground">{merge.blocked}</span>
					{/if}
				</DropdownMenu.Item>
			{/if}
			<DropdownMenu.Item onSelect={() => at('confirm')}>{m.bulk_confirm()}</DropdownMenu.Item>
			<DropdownMenu.Item onSelect={startReprocess}>{m.bulk_reprocess()}</DropdownMenu.Item>
			<DropdownMenu.Separator />
			<DropdownMenu.Item variant="destructive" onSelect={trash}>
				{m.trash_move()}
			</DropdownMenu.Item>
		</DropdownMenu.Content>
	</DropdownMenu.Root>
{/snippet}

{#snippet progressHint()}
	{#if running}{@render progress(running)}{/if}
{/snippet}

<SelectionBar
	count={m.selection_selected({ count: formatNumber(count) })}
	busy={run.busy}
	{lead}
	trail={phone.current && !running ? chooser : undefined}
	hint={running
		? progressHint
		: run.last || all || count === 0 || tooMany || limit !== null || unknown || sums
			? idle
			: undefined}
	actions={running ? undefined : actions}
	bind:height
/>

<!-- What to choose at once: the page, every hit, none; and the end of the mode. -->
{#snippet chooser()}
	<SelectionChooser disabled={running !== null}>
		<DropdownMenu.Item onSelect={onpage}>{m.bulk_select_page()}</DropdownMenu.Item>
		{#if offerAll !== null}
			<DropdownMenu.Item onSelect={onall}>
				{m.bulk_select_all({ count: formatNumber(offerAll) })}
			</DropdownMenu.Item>
		{/if}
		<DropdownMenu.Item disabled={count === 0} onSelect={onclear}>
			{m.bulk_select_none()}
		</DropdownMenu.Item>
		<DropdownMenu.Separator />
		<DropdownMenu.Item onSelect={onend}>{m.bulk_mode_end()}</DropdownMenu.Item>
	</SelectionChooser>
{/snippet}

{#if lookup}
	<FormDialog
		bind:open={() => shown('tags'), showing('tags')}
		title={m.bulk_tags_title()}
		description={m.bulk_hint({ documents })}
		submitLabel={m.bulk_change()}
		disabled={adding.length === 0 && removing.length === 0}
		action={() => start({ kind: 'change_tags', add_tag_ids: adding, remove_tag_ids: removing })}
	>
		<Field.Field>
			<Field.Label id="bulk-add-label">{m.bulk_add()}</Field.Label>
			<TagPicker
				id="bulk-add"
				label={m.bulk_add()}
				labelledby="bulk-add-label"
				title={m.field_tags()}
				scope="document"
				tags={lookup.tags}
				selected={adding}
				onchange={(next) => (adding = next)}
				offered={(tag) => !removing.includes(tag.id)}
			/>
		</Field.Field>
		<Field.Field>
			<Field.Label id="bulk-remove-label">{m.bulk_remove()}</Field.Label>
			<TagPicker
				id="bulk-remove"
				label={m.bulk_remove()}
				labelledby="bulk-remove-label"
				title={m.field_tags()}
				scope="document"
				tags={lookup.tags}
				selected={removing}
				onchange={(next) => (removing = next)}
				offered={(tag) => !adding.includes(tag.id)}
			/>
		</Field.Field>
	</FormDialog>

	<FormDialog
		bind:open={() => shown('contact'), showing('contact')}
		title={m.bulk_contact_title()}
		description={m.bulk_hint({ documents })}
		submitLabel={m.bulk_set()}
		action={() => start({ kind: 'set_contact', contact_id: contact || null })}
	>
		<Field.Field>
			<Field.Label for="bulk-contact">{m.field_contact()}</Field.Label>
			<SearchSelect
				id="bulk-contact"
				title={m.picker_title_contact()}
				bind:value={contact}
				options={lookup.contacts.map((entry) => ({
					value: entry.id,
					label: entry.name,
					keywords: entry.aliases?.join(' ')
				}))}
				placeholder={m.value_unset()}
				noneLabel={m.value_unset()}
			/>
		</Field.Field>
	</FormDialog>

	<FormDialog
		bind:open={() => shown('type'), showing('type')}
		title={m.bulk_type_title()}
		description={m.bulk_hint({ documents })}
		submitLabel={m.bulk_set()}
		action={() => start({ kind: 'set_document_type', document_type_id: documentType || null })}
	>
		<Field.Field>
			<Field.Label for="bulk-type">{m.field_document_type()}</Field.Label>
			<SearchSelect
				id="bulk-type"
				title={m.picker_title_type()}
				bind:value={documentType}
				options={lookup.documentTypes.map((entry) => ({ value: entry.id, label: entry.name }))}
				placeholder={m.value_unset()}
				noneLabel={m.value_unset()}
			/>
		</Field.Field>
	</FormDialog>

	<FormDialog
		bind:open={() => shown('topic'), showing('topic')}
		title={m.bulk_topic_title()}
		description={m.bulk_hint({ documents })}
		submitLabel={m.bulk_set()}
		action={() => start({ kind: 'set_topic', topic_id: topic || null })}
	>
		<Field.Field>
			<Field.Label id="bulk-topic-label">{m.field_topic()}</Field.Label>
			<TagPicker
				id="bulk-topic"
				label={m.field_topic()}
				labelledby="bulk-topic-label"
				title={m.picker_title_topic()}
				scope="topic"
				tags={lookup.tags}
				selected={topic === '' ? [] : [topic]}
				onchange={(next) => (topic = next[0] ?? '')}
				single
			/>
		</Field.Field>
	</FormDialog>

	<BulkFieldDialog
		bind:open={() => shown('field'), showing('field')}
		fields={lookup.fields}
		{types}
		{documents}
		{start}
	/>

	<ResubmitDialog
		bind:open={() => shown('resubmit'), showing('resubmit')}
		title={m.bulk_resubmit_title({ documents })}
		submitLabel={m.document_resubmit()}
		many={count}
		action={(day, note) => start({ kind: 'resubmit', day, note })}
	/>

	<FormDialog
		bind:open={() => shown('move'), showing('move')}
		title={m.bulk_move_title()}
		description={m.bulk_hint({ documents })}
		submitLabel={m.move_title()}
		disabled={!space}
		action={() => start({ kind: 'move', space_id: space })}
	>
		<Field.Field>
			<Field.Label for="bulk-space">{m.field_space()}</Field.Label>
			<Select id="bulk-space" bind:value={space} options={spaces} />
		</Field.Field>
	</FormDialog>

	<FormDialog
		bind:open={() => shown('reprocess'), showing('reprocess')}
		title={m.bulk_reprocess_title({ documents })}
		description={m.reprocess_hint()}
		submitLabel={m.reprocess_title()}
		disabled={nodes.length === 0}
		action={() => start({ kind: 'reprocess', from_node: fromNode })}
	>
		<ReprocessFields
			id="bulk-node"
			{nodes}
			bind:fromNode
			note={fromNode === 'ocr' && !visionWarning ? m.bulk_reprocess_vision() : null}
		>
			{#if visionWarning}
				<Alert.Root variant="warning">
					<Alert.Description>{visionWarning}</Alert.Description>
				</Alert.Root>
			{/if}
			{#if asksModel && count > WARN_ABOVE}
				<Alert.Root variant="warning">
					<Alert.Description>
						{m.bulk_reprocess_model({ calls: formatNumber(count * MODEL_CALLS) })}
					</Alert.Description>
				</Alert.Root>
			{/if}
		</ReprocessFields>
	</FormDialog>
{/if}

<ConfirmDialog
	bind:open={() => shown('delete'), showing('delete')}
	title={m.bulk_trash_title({ documents })}
	description={m.bulk_trash_hint()}
	confirmLabel={m.trash_move()}
	onconfirm={() => start({ kind: 'delete' })}
/>

<ConfirmDialog
	bind:open={() => shown('hide'), showing('hide')}
	title={m.bulk_hide_title({ documents })}
	description={m.bulk_hide_hint()}
	confirmLabel={m.document_hide()}
	destructive={false}
	onconfirm={() => start({ kind: 'hide' })}
/>

<ConfirmDialog
	bind:open={() => shown('unhide'), showing('unhide')}
	title={m.bulk_unhide_title({ documents })}
	description={m.bulk_unhide_hint()}
	confirmLabel={m.document_unhide()}
	destructive={false}
	onconfirm={() => start({ kind: 'unhide' })}
/>
