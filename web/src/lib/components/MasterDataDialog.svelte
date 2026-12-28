<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-master-data.md`.
	import { coalesced } from '#lib/coalesce.ts';
	import { managed } from '#lib/token-rights.ts';
	import { session } from '#lib/session.svelte.ts';
	import ChoiceCard from '#lib/components/ChoiceCard.svelte';
	import { untrack, type Snippet } from 'svelte';
	import Workflow from '@lucide/svelte/icons/workflow';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import DateTrigger from '#lib/components/rules/DateTrigger.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import { usageLabel } from '#lib/components/UsageCount.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import AssignmentList, { type Assignment } from '#lib/components/AssignmentList.svelte';
	import ColorPicker from '#lib/components/ColorPicker.svelte';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import ChipInput from '#lib/components/ChipInput.svelte';
	import ContactLogoEditor from '#lib/components/ContactLogoEditor.svelte';
	import IconPicker from '#lib/components/IconPicker.svelte';
	import EditorShell, { TALL } from '#lib/components/EditorShell.svelte';
	import HintLabel from '#lib/components/HintLabel.svelte';
	import InfoHint from '#lib/components/InfoHint.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import SwitchRow from '#lib/components/SwitchRow.svelte';
	import TagPicker from '#lib/components/TagPicker.svelte';
	import IdentifiersEditor from '#lib/components/IdentifiersEditor.svelte';
	import TemplateInput from '#lib/components/templates/TemplateInput.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { Textarea } from '#lib/components/ui/textarea/index.ts';
	import { describeError, FormIncomplete } from '#lib/errors.ts';
	import { changesOf, type IdentifierRow, refusedRow, rowsOf } from '#lib/identifiers.ts';
	import { latest } from '#lib/latest.ts';
	import {
		isTagKind,
		type Item,
		keepsPeriod,
		managedKindOf,
		MASTER_LIMITS,
		rightOf,
		type SimpleKind,
		TAG_KINDS,
		type TagKind,
		type Values
	} from '#lib/masterdata-api.ts';
	import { readOnlyNote } from '#lib/roles.ts';
	import type {
		Contact,
		FieldDefinition,
		Tag,
		TagScope,
		UserName
	} from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { SCOPE_RULES } from '#lib/tag-scopes.ts';
	import { below, ofScope } from '#lib/tags.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import { problemText } from '#lib/rules/describe.ts';
	import { checkDate } from '#lib/rules/model.ts';
	import { keepingOf, newPeriod, periodOf, samePeriod, type Keeping } from '#lib/resubmission.ts';

	type Outlook = components['schemas']['RetentionOutlookOut'];

	/** The kinds of tag a new one can be, each with an example; offered those the user may create. */
	const EVERY_KIND: { kind: TagKind; title: () => string; example: () => string }[] = [
		{ kind: 'tags', title: m.tag_kind_document, example: m.tag_kind_document_example },
		{ kind: 'contact-groups', title: m.tag_kind_contact, example: m.tag_kind_contact_example },
		{ kind: 'type-groups', title: m.tag_kind_type, example: m.tag_kind_type_example },
		{ kind: 'topics', title: m.tag_kind_topic, example: m.tag_kind_topic_example }
	];
	const KIND_CARDS = $derived(
		EVERY_KIND.filter((card) => session.may(rightOf(card.kind, 'create')))
	);

	// Create or change a contact (name, logo, aliases, groups, topics, identifiers with their
	// topic), a document type (name, icon, description, title pattern, fields, groups) or a tag
	// (name, parent of its scope, icon, colour, how it is set, whether documents show it; without
	// a `kind` a new one asks for it first). A document type, a type group and a document tag keep
	// their documents for a period ("Aufbewahren": none, a period from a date of the document,
	// never); a changed one says what it would mean today. The API decides what is valid; its
	// answer (e.g. 409 for a taken name) shows above the body. A
	// contact's logo is saved apart, at once (`ContactLogoEditor`). An item that exists can be
	// deleted from here (`ondelete`). A type or tag an import makes (`draft`) is edited here
	// before it is made: filled in from its preset, its name fixed, nothing saved. Who may not
	// maintain its kind sees an item that exists without changing it (`readonly`): its fields
	// off, nothing saves, deletes or exports, and a note says who may. Who may only create its
	// kind makes a new one without what maintaining covers (`createOnly`): a contact's topics and
	// identifiers, a type's title pattern and retention, a tag's retention.
	let {
		open = $bindable(false),
		title,
		shortTitle = title,
		kind,
		initial = null,
		presetName = '',
		submitLabel = m.save(),
		ruleHref = null,
		fields = null,
		tags = [],
		fetching = false,
		onlogo = () => {},
		ontagcreated = () => {},
		onsubmit,
		ondelete,
		deleteDescription = '',
		headAction,
		draft = null,
		readonly = false
	}: {
		open?: boolean;
		title: string;
		/** The title in the bar of a phone. */
		shortTitle?: string;
		/** What the item is; null for a new tag whose kind is chosen here first. */
		kind: SimpleKind | null;
		initial?: Item | null;
		/** A new item's name, filled in. */
		presetName?: string;
		submitLabel?: string;
		/** The rule of the type's title pattern, to go to from here. */
		ruleHref?: string | null;
		/** Every field: those of a document type are assigned there; a period counts from a date
		 * field. */
		fields?: readonly FieldDefinition[] | null;
		/** Every tag: parents of a tag, groups of a contact or type, topics of a contact. */
		tags?: readonly Tag[];
		/** The server fetches logos of contacts from their websites. */
		fetching?: boolean;
		/** A contact's logo changed (saved at once). */
		onlogo?: () => void;
		/** A picker made a tag (a group, a topic): `tags` should hold it. */
		ontagcreated?: (tag: Tag) => void;
		onsubmit: (values: Values) => Promise<void>;
		/** Deletes the item (asked first); its answer (409: still in use) shows as a toast. */
		ondelete?: () => Promise<void>;
		/** When deleting is possible. */
		deleteDescription?: string;
		/** In the editor's head: "Exportieren" of a type or tag that exists. */
		headAction?: Snippet;
		/** A type or tag an import makes, filled in from its preset (`initial` is null). */
		draft?: Item | null;
		/** Only shown: the person may not maintain its kind. */
		readonly?: boolean;
	} = $props();
	// What the form starts from: the item, or the draft of one.
	const base = $derived(initial ?? draft);

	// Ids of this dialog's fields, its own.
	const uid = $props.id();
	let name = $state('');
	let aliases = $state<string[]>([]);
	let identifiers = $state<IdentifierRow[]>([]);
	let description = $state('');
	let titlePattern = $state('');
	let relationTarget = $state(false);
	let assigned = $state<Assignment[]>([]);
	let groupIds = $state<string[]>([]);
	let topicIds = $state<string[]>([]);
	let parentId = $state('');
	let manual = $state(false);
	let shown = $state(true);
	// A document tag closed itself (web/DESIGN.md, "Closed tags").
	let closed = $state(false);
	let icon = $state<string | null>(null);
	let color = $state<string | null>(null);
	/** What stands in the field of an own colour is none. */
	let colorUnreadable = $state(false);
	let keeping = $state<Keeping>('none');
	let period = $state(newPeriod());
	// The kind of a new tag, chosen here; what the item is, once that is known.
	let chosen = $state<TagKind | null>(null);
	const edited = $derived(kind ?? chosen);
	// A tag's scope and what holds for it.
	const scope = $derived(edited !== null && isTagKind(edited) ? TAG_KINDS[edited] : null);
	const isGroup = $derived(scope !== null && SCOPE_RULES[scope].group);
	const isTopic = $derived(scope === 'topic');
	// The groups a contact or a type can be in.
	const groupScope = $derived<TagScope | null>(
		kind === 'contacts' ? 'contact' : kind === 'document-types' ? 'document_type' : null
	);
	const managedKind = $derived(managedKindOf(edited ?? 'tags'));
	const createOnly = $derived(!readonly && !session.may(managed(managedKind, 'maintain')));
	// Who may change it, said where it is only shown.
	const note = $derived(readonly ? readOnlyNote(managedKind) : undefined);
	// Closing is for a document tag that exists.
	const closable = $derived(scope === 'document' && initial !== null);
	// Closed with the tag above it (a branch closes with its tag): the switch stands on and
	// fixed, the tag opens with the one above it or under another parent.
	const closedWithParent = $derived(
		closable && tags.some((tag) => tag.id === parentId && tag.closed)
	);
	// Closed either way, the classification leaves it alone.
	const resting = $derived(closable && (closed || closedWithParent));
	const keeps = $derived(edited !== null && keepsPeriod(edited));
	const retention = $derived(periodOf(keeping, period));
	const retentionChanged = $derived(keeps && !samePeriod(retention, base?.retention));
	const periodProblem = $derived(
		keeps && keeping === 'period' ? checkDate(period, fields ?? []) : null
	);
	// What a changed period would mean today, for a type or tag that exists; asked a moment
	// after the last change. Only an admin may ask: it counts every user's documents.
	const foreseeable = $derived(open && !!initial?.id && retentionChanged && !periodProblem);
	let outlook = $state<Outlook | null>(null);
	const beginOutlook = latest();
	$effect(() => {
		const id = initial?.id;
		const body = { retention };
		const current = beginOutlook();
		outlook = null;
		if (!foreseeable || !id || !session.isAdmin) return;
		const ask = coalesced(() => {
			const asked =
				kind === 'document-types'
					? api.POST('/api/v1/document-types/{id}/retention-outlook', {
							params: { path: { id } },
							body
						})
					: api.POST('/api/v1/tags/{id}/retention-outlook', { params: { path: { id } }, body });
			unwrap(asked).then(
				(found) => {
					if (current()) outlook = found;
				},
				() => {}
			);
		});
		ask();
		return ask.cancel;
	});
	// The topics a contact enables; its identifiers point to one of them.
	const enabledTopics = $derived(
		ofScope(tags, 'topic').filter((topic) => topicIds.includes(topic.id))
	);
	// A tag goes under one of its scope, never under itself or one below it.
	const notParents = $derived(
		initial?.id ? below(tags, initial.id).add(initial.id) : new Set<string>()
	);
	const parentLabel = $derived(
		isGroup ? m.tag_parent_group() : isTopic ? m.topic_parent() : m.tag_parent()
	);
	// A type's fields are assigned by who may maintain fields; to anyone else they are only shown.
	const assignsFields = $derived(session.may('manage:fields'));
	const typed = $derived((fields ?? []).filter((field) => field.document_type_ids !== null));
	const everywhere = $derived((fields ?? []).filter((field) => field.document_type_ids === null));
	// A contact and a document type are long: their identifiers or fields stand in a tab of
	// their own; a tag's editor is short and has none.
	let tab = $state('general');
	// The identifier line that is open, and what the API said about one (it quotes the value it
	// refuses): saving then opens its tab and its line.
	let openedIdentifier = $state<number | null>(null);
	let identifierErrors = $state<Record<number, string>>({});
	// The users a customer, contract or personnel number may belong to: fetched once each time the
	// dialog opens for a contact, not on every switch to the identifiers tab. Without the list, a
	// number still shows whose it is by id.
	let users = $state<UserName[]>([]);
	const beginUsers = latest();
	$effect(() => {
		if (!open || kind !== 'contacts') return;
		const current = beginUsers();
		void api
			.GET('/api/v1/users')
			.then(({ data }) => {
				if (current() && Array.isArray(data)) users = data;
			})
			.catch(() => {});
	});
	const tabs = $derived.by(() => {
		const general = { value: 'general', label: m.master_tab_general() };
		if (kind === 'contacts' && !createOnly) {
			return [
				general,
				{
					value: 'identifiers',
					label: m.master_identifiers(),
					count: identifiers.length,
					alert: Object.keys(identifierErrors).length > 0 ? m.editor_tab_problem() : undefined
				}
			];
		}
		if (kind === 'document-types' && fields && !draft) {
			return [general, { value: 'fields', label: m.master_type_fields(), count: assigned.length }];
		}
		return undefined;
	});
	const part = $derived(tabs ? tab : 'general');

	// The form starts from the item when the dialog opens or shows another one, never again
	// while it is open; what the person typed and chose stays.
	let filledFor: string | null = null;
	$effect(() => {
		const key = open
			? (initial?.id ?? (draft ? `draft:${draft.name}` : `new:${presetName}`))
			: null;
		if (key === filledFor) return;
		filledFor = key;
		if (key !== null) untrack(fill);
	});

	function fill() {
		tab = 'general';
		openedIdentifier = null;
		identifierErrors = {};
		name = base?.name ?? presetName;
		aliases = [...(base?.aliases ?? [])];
		identifiers = rowsOf(base?.identifiers);
		description = base?.description ?? '';
		titlePattern = base?.title_pattern ?? '';
		relationTarget = base?.relation_target ?? false;
		groupIds = [...(base?.group_ids ?? [])];
		topicIds = [...(base?.topic_ids ?? [])];
		chosen = null;
		parentId = base?.parent_id ?? '';
		manual = base?.assignment === 'manual';
		shown = base?.shown ?? (scope === null || SCOPE_RULES[scope].shown);
		closed = (initial?.closed_at ?? null) !== null;
		icon = base?.icon ?? null;
		color = base?.color ?? null;
		({ keeping, date: period } = keepingOf(base?.retention));
		const id = initial?.id;
		assigned = id
			? typed
					.filter((field) => field.document_type_ids?.includes(id))
					.map((field) => ({
						id: field.id,
						required: field.required_document_type_ids.includes(id)
					}))
			: [];
	}

	/** A new tag becomes one of `next`: no parent yet, shown and set as that kind's are. */
	function chooseKind(next: TagKind) {
		chosen = next;
		parentId = '';
		manual = false;
		shown = SCOPE_RULES[TAG_KINDS[next]].shown;
	}

	/** Save; a refused identifier opens its tab and its line, the shell shows the error too. */
	async function submit() {
		identifierErrors = {};
		if (colorUnreadable) throw new FormIncomplete();
		try {
			await onsubmit({
				name: name.trim(),
				aliases,
				...changesOf(createOnly ? [] : identifiers, topicIds),
				description: description.trim() || null,
				title_pattern: createOnly ? null : titlePattern.trim() || null,
				relation_target: relationTarget,
				fields: kind === 'document-types' && fields && assignsFields ? assigned : null,
				group_ids: groupIds,
				topic_ids: createOnly ? [] : topicIds,
				parent_id: parentId || null,
				assignment: manual ? 'manual' : 'auto',
				shown,
				closed: closable ? closed : null,
				icon,
				color,
				scope,
				...(retentionChanged && !createOnly ? { retention } : {})
			});
		} catch (problem) {
			const refused = refusedRow(problem, identifiers);
			if (refused) {
				identifierErrors = { [refused.key]: describeError(problem) };
				openedIdentifier = refused.key;
				tab = 'identifiers';
			}
			throw problem;
		}
	}
</script>

{#snippet nameField()}
	<Field.Field>
		<Field.Label for="{uid}-name">{m.field_name()}</Field.Label>
		<Input
			id="{uid}-name"
			bind:value={name}
			maxlength={MASTER_LIMITS.name}
			required
			readonly={draft !== null}
		/>
	</Field.Field>
{/snippet}

<EditorShell
	bind:open
	{title}
	{shortTitle}
	description={note ?? (draft ? m.preset_draft_hint() : undefined)}
	{submitLabel}
	disabled={name.trim() === '' || edited === null || periodProblem !== null}
	action={readonly ? undefined : submit}
	ondelete={!readonly && initial && ondelete ? ondelete : undefined}
	deleteTitle={m.master_delete({ name: initial?.name ?? '' })}
	{deleteDescription}
	{tabs}
	bind:tab
	class={tabs ? TALL : undefined}
	headAction={readonly ? undefined : headAction}
>
	<!-- Only shown, every field of it is off. -->
	<fieldset class="contents" disabled={readonly}>
		{#if part === 'general'}
			{#if kind === null}
				<fieldset class="flex flex-col gap-2" aria-labelledby="{uid}-kind-label">
					<div class="mb-2 flex items-center gap-1">
						<span id="{uid}-kind-label" class="text-sm font-medium">{m.tag_kind()}</span>
						<InfoHint text={m.tag_kind_hint()} about={m.tag_kind()} />
					</div>
					<div class="grid gap-2 sm:grid-cols-2">
						{#each KIND_CARDS as card (card.kind)}
							<ChoiceCard
								name="{uid}-kind"
								value={card.kind}
								checked={chosen === card.kind}
								onchange={() => chooseKind(card.kind)}
							>
								<span class="text-sm font-medium">{card.title()}</span>
								<span class="text-sm text-muted-foreground">{card.example()}</span>
							</ChoiceCard>
						{/each}
					</div>
				</fieldset>
			{/if}
			{#if edited !== null}
				{#if kind === 'contacts' && phone.current}
					<!-- On a phone the logo stands beside the name, what to do with it below. -->
					{#if initial}
						<ContactLogoEditor contact={initial as Contact} {fetching} onchanged={onlogo}>
							{#snippet beside()}{@render nameField()}{/snippet}
						</ContactLogoEditor>
					{:else}
						<div class="flex flex-col gap-2" data-logo-beside>
							<div class="flex items-center gap-3">
								<ContactAvatar contact={{ name }} size="xl" />
								<div class="min-w-0 flex-1">{@render nameField()}</div>
							</div>
							<p class="pl-17 text-xs text-muted-foreground">{m.logo_after_create()}</p>
						</div>
					{/if}
				{:else}
					{@render nameField()}
				{/if}
			{/if}
			{#if kind === 'contacts' && !phone.current}
				<Field.Field>
					<Field.Label id="{uid}-logo-label">{m.logo_title()}</Field.Label>
					{#if initial}
						<ContactLogoEditor
							contact={initial as Contact}
							{fetching}
							onchanged={onlogo}
							labelledby="{uid}-logo-label"
						/>
					{:else}
						<Field.Description>{m.logo_after_create()}</Field.Description>
					{/if}
				</Field.Field>
			{/if}
			{#if kind === 'document-types'}{@render iconField()}{/if}
			{#if scope !== null}
				<Field.Field>
					<Field.Label id="{uid}-parent-label">{parentLabel}</Field.Label>
					<!-- One tag of its scope, as a topic is chosen (`single`); none: the top level. -->
					<TagPicker
						id="{uid}-parent"
						label={parentLabel}
						labelledby="{uid}-parent-label"
						title={parentLabel}
						{scope}
						{tags}
						selected={parentId === '' ? [] : [parentId]}
						onchange={(next) => (parentId = next[0] ?? '')}
						offered={(tag) => !notParents.has(tag.id)}
						creating={false}
						single
						disabled={readonly}
					/>
				</Field.Field>
				{@render iconField()}
				<Field.Field>
					<Field.Label id="{uid}-color-label">{m.master_color()}</Field.Label>
					<ColorPicker
						id="{uid}-color"
						bind:value={color}
						onunreadable={(is) => (colorUnreadable = is)}
					/>
				</Field.Field>
				<!-- Settings that stay, as switch rows; they take effect with "Speichern". -->
				{#if !isGroup}
					<SwitchRow
						bind:checked={manual}
						label={m.tag_assignment_manual()}
						line={resting
							? m.tag_closed_assignment()
							: isTopic
								? m.topic_manual_line()
								: m.tag_manual_line()}
						hint={isTopic ? m.topic_assignment_hint() : m.tag_assignment_hint()}
						disabled={resting}
					/>
				{/if}
				<SwitchRow
					bind:checked={shown}
					label={m.tag_shown()}
					line={isGroup
						? m.tag_group_shown_line()
						: isTopic
							? m.topic_shown_line()
							: m.tag_shown_line()}
					hint={isGroup
						? m.tag_group_shown_hint()
						: isTopic
							? m.topic_shown_hint()
							: m.tag_shown_hint()}
				/>
				{#if closable}
					<SwitchRow
						bind:checked={() => closed || closedWithParent, (next) => (closed = next)}
						label={m.tag_closed()}
						line={closedWithParent ? m.tag_closed_with_parent_line() : m.tag_closed_line()}
						hint={m.tag_closed_hint()}
						disabled={closedWithParent}
					/>
				{/if}
				<div
					class="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl bg-muted/60 px-3 py-2.5 text-sm text-muted-foreground"
				>
					{m.master_color_preview()}
					<TagChip
						tag={{
							id: initial?.id ?? 'new',
							name: name.trim() || m.field_name(),
							path: [name.trim() || m.field_name()],
							icon,
							color
						}}
						look={isTopic ? 'topic' : isGroup ? 'group' : 'tag'}
						size="md"
					/>
					<span class="text-xs">
						{isTopic
							? m.tag_preview_topic()
							: isGroup
								? m.tag_preview_group()
								: m.tag_preview_document()}
					</span>
				</div>
				{#if keeps && !createOnly}{@render retentionSection()}{/if}
			{/if}
			{#if groupScope !== null}
				<Field.Field>
					<HintLabel
						id="{uid}-groups-label"
						label={m.master_groups()}
						hint={groupScope === 'contact'
							? m.master_contact_groups_hint()
							: m.master_type_groups_hint()}
					/>
					<TagPicker
						id="{uid}-groups"
						label={m.master_groups()}
						labelledby="{uid}-groups-label"
						title={groupScope === 'contact' ? m.master_contact_groups() : m.master_type_groups()}
						scope={groupScope}
						{tags}
						selected={groupIds}
						onchange={(next) => (groupIds = next)}
						oncreated={ontagcreated}
						creating={draft === null}
						disabled={readonly}
					/>
				</Field.Field>
			{/if}
			{#if kind === 'contacts'}
				{#if !createOnly}
					<Field.Field>
						<HintLabel
							id="{uid}-topics-label"
							label={m.master_topics()}
							hint={m.master_contact_topics_hint()}
						/>
						<TagPicker
							id="{uid}-topics"
							label={m.master_topics()}
							labelledby="{uid}-topics-label"
							title={m.master_topics()}
							scope="topic"
							{tags}
							selected={topicIds}
							onchange={(next) => (topicIds = next)}
							oncreated={ontagcreated}
							disabled={readonly}
						/>
					</Field.Field>
				{/if}
				<Field.Field>
					<HintLabel
						id="{uid}-aliases-label"
						label={m.master_aliases()}
						hint={m.master_aliases_hint()}
						hintId="{uid}-aliases-hint"
					/>
					<ChipInput
						bind:values={aliases}
						disabled={readonly}
						labelledby="{uid}-aliases-label"
						describedby="{uid}-aliases-hint"
						addLabel={m.alias_add()}
						inputLabel={m.alias_input()}
						maxlength={MASTER_LIMITS.alias}
						max={MASTER_LIMITS.aliases}
					/>
				</Field.Field>
			{:else if kind === 'document-types'}
				<Field.Field>
					<HintLabel
						for="{uid}-description"
						label={m.master_description()}
						hint={m.master_description_hint()}
						hintId="{uid}-description-hint"
					/>
					<Textarea
						id="{uid}-description"
						bind:value={description}
						rows={3}
						maxlength={MASTER_LIMITS.description}
						aria-describedby="{uid}-description-hint"
					/>
				</Field.Field>
				{#if !createOnly}
					<Field.Field>
						<HintLabel
							for="{uid}-title-pattern"
							label={m.master_title_pattern()}
							hint={m.master_title_pattern_hint()}
						/>
						<TemplateInput
							id="{uid}-title-pattern"
							bind:value={titlePattern}
							label={m.master_title_pattern()}
							maxlength={MASTER_LIMITS.titlePattern}
							documentType={initial?.id ?? null}
							extraFields={initial ? [] : assigned.map((item) => item.id)}
							{readonly}
						/>
						{#if ruleHref}
							<a
								href={ruleHref}
								class="inline-flex items-center gap-1 self-start text-sm text-brand hover:underline"
							>
								<Workflow class="size-3.5" aria-hidden="true" />
								{m.master_title_rule()}
							</a>
						{/if}
					</Field.Field>
				{/if}
				<div class="flex items-center gap-1">
					<Choice
						bind:checked={relationTarget}
						aria-describedby="{uid}-relation-target-hint"
						class="font-medium"
					>
						{m.master_relation_target()}
					</Choice>
					<InfoHint
						text={m.master_relation_target_hint()}
						about={m.master_relation_target()}
						id="{uid}-relation-target-hint"
					/>
				</div>
				{#if !createOnly}{@render retentionSection()}{/if}
			{/if}
		{/if}
		{#if part === 'identifiers'}
			<IdentifiersEditor
				bind:rows={identifiers}
				bind:opened={openedIdentifier}
				topics={enabledTopics}
				errors={identifierErrors}
				hint={m.master_identifiers_hint()}
				{users}
			/>
		{:else if part === 'fields'}
			{#if fields}
				<Field.Field>
					{#if !assignsFields && !readonly}
						<p class="text-sm text-muted-foreground">{readOnlyNote('fields')}</p>
					{/if}
					<fieldset class="contents" disabled={!assignsFields}>
						<AssignmentList
							{assigned}
							candidates={typed.map((field) => ({
								id: field.id,
								name: field.name,
								hint: `field.${field.key}`
							}))}
							label={m.master_type_fields()}
							addLabel={m.master_type_add_field()}
							emptyLabel={m.master_type_no_fields()}
							onchange={(items) => (assigned = items)}
						/>
					</fieldset>
					{#if everywhere.length > 0}
						<Field.Description>
							{m.master_type_global_fields({
								fields: everywhere.map((field) => field.name).join(', ')
							})}
						</Field.Description>
					{/if}
				</Field.Field>
			{/if}
		{/if}
	</fieldset>
</EditorShell>

{#snippet iconField()}
	<Field.Field>
		<HintLabel id="{uid}-icon-label" label={m.master_icon()} hint={m.master_icon_hint()} />
		<IconPicker id="{uid}-icon" bind:value={icon} />
	</Field.Field>
{/snippet}

{#snippet retentionSection()}
	<div class="flex flex-col gap-3">
		<HintLabel
			id="{uid}-retention-label"
			label={m.retention_section()}
			hint={m.retention_section_hint()}
		/>
		<Segmented
			class="w-fit"
			value={keeping}
			options={[
				{ value: 'none', label: m.retention_none() },
				{ value: 'period', label: m.retention_mode_period() },
				{ value: 'never', label: m.retention_for_good_label() }
			]}
			labelledby="{uid}-retention-label"
			onchange={(value) => (keeping = value as Keeping)}
		/>
		{#if keeping === 'period'}
			<DateTrigger
				bind:date={period}
				lookup={{ fields: fields ?? [] }}
				purpose="retention"
				error={periodProblem ? problemText(periodProblem) : undefined}
				fault={periodProblem?.code === 'shift' ? 'shift' : 'field'}
			/>
		{:else if keeping === 'never'}
			<p class="text-sm text-muted-foreground">{m.retention_for_good_line()}</p>
		{:else if scope !== null}
			<p class="text-sm text-muted-foreground">{m.retention_inherit_line()}</p>
		{/if}
		<div aria-live="polite" class="contents">
			{#if outlook}
				{#if outlook.expired > 0}
					<Alert.Root variant="warning" role="status">
						<Alert.Description>
							<span>{m.retention_outlook({ documents: usageLabel(outlook.documents) })}</span>
							<span>
								{m.retention_outlook_expired({ documents: usageLabel(outlook.expired) })}
							</span>
						</Alert.Description>
					</Alert.Root>
				{:else}
					<p class="text-sm text-muted-foreground">
						{m.retention_outlook({ documents: usageLabel(outlook.documents) })}
					</p>
				{/if}
			{:else if foreseeable && !session.isAdmin}
				<p class="text-sm text-muted-foreground">{m.retention_outlook_admins()}</p>
			{/if}
		</div>
	</div>
{/snippet}
