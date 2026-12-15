<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-rules.md`.
	import InfoTip from '#lib/components/InfoTip.svelte';
	import RuleRow from '#lib/components/rules/RuleRow.svelte';
	import X from '@lucide/svelte/icons/x';
	import MultiPicker from '#lib/components/MultiPicker.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import TagPicker from '#lib/components/TagPicker.svelte';
	import MailValueInput from '#lib/components/rules/MailValueInput.svelte';
	import DateInput from '#lib/components/DateInput.svelte';
	import Select from '#lib/components/Select.svelte';
	import { namedOptions, withChoice } from '#lib/components/rules/options.ts';
	import ValueInput from '#lib/components/rules/ValueInput.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Input } from '#lib/components/ui/input/index.ts';
	import { session } from '#lib/session.svelte.ts';
	import { kindOptions } from '#lib/identifiers.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { readNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { own } from '#lib/utils.ts';
	import {
		CHANNEL_LABELS,
		fieldLabel,
		operatorLabel,
		partLabel,
		SOURCE_LABELS,
		SOURCE_PART_LABELS
	} from '#lib/rules/describe.ts';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import {
		CHANNELS,
		CONDITION_FIELDS,
		isRegex,
		PATH_FIELDS,
		sourceOf,
		SOURCE_PARTS,
		SOURCES,
		STEP_CONDITION_FIELDS,
		TAG_FIELDS,
		isTagField,
		LIMITS,
		changeField,
		changeConditionField,
		changeOperator,
		operatorsFor,
		takesNoValue,
		type ConditionField,
		type ConditionNode,
		type Operator
	} from '#lib/rules/model.ts';
	import IconButton from '#lib/components/IconButton.svelte';
	import { LENS, LENS_OPS, toLens, type LensOp } from '#lib/filter-tree.ts';

	// One condition: condition field (and the field), comparison and the value it needs.
	// `onunreadable` says while the value's text cannot be read (see `ValueInput`). In a
	// condition step (`steps`: the names of the steps before that ask) it may look at what a
	// step brought too. In the filters of the documents (`subjects`, `lenses`) it looks at what
	// they offer, a lens too, and compares without a pattern (web/DESIGN.md, "Filter bar").
	let {
		condition,
		lookup,
		error,
		steps = null,
		subjects = null,
		lenses = null,
		name,
		onremove,
		onup,
		ondown,
		onunreadable
	}: {
		condition: ConditionNode;
		lookup: Lookup;
		error?: string;
		steps?: readonly string[] | null;
		/** What it may look at; null: what a rule's head (or a step) may. */
		subjects?: readonly ConditionField[] | null;
		/** A filter's condition: the lenses it may name; no pattern. */
		lenses?: readonly { id: string; name: string }[] | null;
		onunreadable?: (unreadable: boolean) => void;
		/** Which condition of its group it is ("Bedingung 2"). */
		name?: string;
		onremove: () => void;
		onup?: () => void;
		ondown?: () => void;
	} = $props();

	const field = $derived(lookup.fields.find((entry) => entry.id === condition.fieldId) ?? null);
	// A person's kinds only for admins; a kind saved otherwise (over the API) is shown all the
	// same.
	const factKindOptions = $derived(kindOptions(session.isAdmin, condition.factKind || null));
	// A lens (a filter's condition) is no field of a rule: its own comparisons and value.
	const lensRow = $derived((condition.field as string) === LENS);
	const patterns = $derived(lenses === null);
	const operators = $derived(
		lensRow
			? []
			: operatorsFor(condition, lookup.fields).filter((op) => patterns || op !== 'matches')
	);
	const LENS_OP_LABELS: Record<LensOp, () => string> = {
		is: m.filter_lens_is,
		is_not: m.filter_lens_is_not
	};
	// A source's parts follow it ("Mail", "Ordner") in a second choice, as a field follows
	// "Feld". The mailbox and the folder only where they are known (an admin's); the part a
	// condition has stays.
	const source = $derived(sourceOf(condition.field));
	const offered = $derived(subjects ?? (steps === null ? CONDITION_FIELDS : STEP_CONDITION_FIELDS));
	const conditionFieldOptions = $derived([
		...offered
			.filter((field) => !sourceOf(field))
			.map((field) => ({ value: field, label: fieldLabel(field) })),
		...SOURCES.filter((each) => offered.some((field) => sourceOf(field) === each)).map((each) => ({
			value: each,
			label: SOURCE_LABELS[each]()
		})),
		...(lenses ? [{ value: LENS, label: m.filter_lens() }] : [])
	]);
	/** The mailboxes or folders a part on them chooses from; null for another part. */
	function namesFor(field: ConditionField): readonly { id: string; name: string }[] | null {
		if (field === 'mail_mailbox') return lookup.mailboxes ?? [];
		if (field === 'folder') return lookup.folders ?? [];
		return null;
	}
	const partOptions = $derived(
		source
			? SOURCE_PARTS[source]
					.filter((field) => offered.includes(field) || condition.field === field)
					.filter((field) => (namesFor(field)?.length ?? 1) > 0 || condition.field === field)
					.map((field) => ({ value: field, label: partLabel(field) }))
			: []
	);
	/** The part a source starts with: one everybody may choose. */
	const FIRST_PARTS = { mail: 'mail_sender', folder: 'folder_subfolder' } as const;
	function changeSubject(subject: string) {
		if (subject === LENS) {
			toLens(condition);
			return;
		}
		const chosen = sourceOf(subject);
		if (chosen && SOURCES.includes(subject as typeof chosen)) {
			if (source !== chosen) changePart(FIRST_PARTS[chosen]);
			return;
		}
		changePart(subject as ConditionField);
	}
	/** Another field to look at, with its first comparison that is no pattern where none is. */
	function changePart(field: ConditionField) {
		changeConditionField(condition, field, lookup.fields);
		if (patterns || condition.op !== 'matches') return;
		const first = operatorsFor(condition, lookup.fields).find((op) => op !== 'matches');
		if (first) changeOperator(condition, first, lookup.fields);
	}
	// What a step condition compares with: a text, a number or true/false; after or before a
	// number or a date.
	type Kind = 'text' | 'number' | 'date' | 'true' | 'false';
	const ordered = $derived(condition.op === 'gt' || condition.op === 'lt');
	const kinds = $derived(
		(ordered
			? (['number', 'date'] as const)
			: condition.op === 'contains'
				? (['text'] as const)
				: (['text', 'number', 'true', 'false'] as const)
		).map((kind) => ({ value: kind, label: KIND_LABELS[kind]() }))
	);
	const KIND_LABELS: Record<Kind, () => string> = {
		text: m.rule_value_text,
		number: m.rule_value_number,
		date: m.rule_value_date,
		true: m.rule_value_true,
		false: m.rule_value_false
	};
	const kind = $derived.by((): Kind => {
		const value = condition.value;
		if (typeof value === 'boolean') return value ? 'true' : 'false';
		if (typeof value === 'number') return 'number';
		return ordered ? 'date' : 'text';
	});
	// What stands in the number field, as typed: the value is its number, or none while the
	// field is empty or holds only a sign (which the check refuses), never a 0 nobody typed.
	let typed = $state<string | null>(null);
	function setKind(next: string) {
		typed = null;
		if (next === 'true' || next === 'false') condition.value = next === 'true';
		else if (next === 'number') condition.value = 0;
		else condition.value = '';
	}
	function stepInput(text: string) {
		if (kind !== 'number') {
			condition.value = text;
			return;
		}
		typed = text;
		const number = readNumber(text);
		condition.value = number === '' ? NaN : Number(number);
	}
	const shownNumber = $derived(
		typed ??
			(typeof condition.value === 'number' && Number.isFinite(condition.value)
				? String(condition.value)
				: '')
	);
	/** The fields of a mail's marks, and which mark each is. */
	const MAIL_TRAITS: Record<string, 'importance' | 'flag' | 'keyword'> = {
		mail_importance: 'importance',
		mail_flag: 'flag',
		mail_keyword: 'keyword'
	};
	const operatorOptions = $derived(
		operators.map((op) => ({
			value: op,
			label: operatorLabel(condition.field, op, field?.data_type ?? null)
		}))
	);
	const fieldOptions = $derived(withChoice(namedOptions(lookup.fields), condition.fieldId ?? ''));
	/** A contact or a document type is chosen by searching (`SearchSelect`): the title of its
	 * picker; null for the other fields. */
	const searched = $derived(
		condition.field === 'contact'
			? m.picker_title_contact()
			: condition.field === 'document_type' || condition.field === 'relation'
				? m.picker_title_type()
				: null
	);
	/** What a mail was marked with has its own input, the one a mail rule has too. */
	const trait = $derived(own(MAIL_TRAITS, condition.field) ?? null);
	/** A document rule has no mailbox: the keywords of every mailbox. */
	const keywords = $derived(
		[...new Set((lookup.mailboxes ?? []).flatMap((entry) => entry.keywords))].sort()
	);
	/** The choices of an id field or the channel. */
	const choices = $derived.by(() => {
		switch (condition.field) {
			case 'contact':
				return lookup.contacts.map((entry) => ({ value: entry.id, label: entry.name }));
			case 'document_type':
			case 'relation':
				return lookup.documentTypes.map((entry) => ({ value: entry.id, label: entry.name }));
			case 'channel':
				return CHANNELS.map((channel) => ({ value: channel, label: CHANNEL_LABELS[channel]() }));
			case 'mail_mailbox':
			case 'folder':
				return (namesFor(condition.field) ?? []).map((entry) => ({
					value: entry.id,
					label: entry.name
				}));
			case 'field':
				return field?.data_type === 'choice'
					? field.choices.map((choice) => ({ value: choice, label: choice }))
					: null;
			default:
				return null;
		}
	});
	const single = $derived(typeof condition.value === 'string' ? condition.value : '');
	/** The scope of the tags a condition on tags, groups or the topic chooses from. */
	const tagScope = $derived(
		condition.field === 'topic'
			? ('topic' as const)
			: isTagField(condition.field)
				? TAG_FIELDS[condition.field]
				: null
	);
	const TAG_TITLES = {
		document: m.field_tags,
		contact: m.master_contact_groups,
		document_type: m.master_type_groups,
		topic: m.picker_title_topic
	};
	const list = $derived(Array.isArray(condition.value) ? condition.value.map(String) : []);
	const textual = $derived(
		condition.field === 'text' || condition.op === 'contains' || condition.op === 'matches'
	);
	/** `matches` on a path takes a pattern of paths (`**`/post), no regular expression. */
	const pattern = $derived(condition.op === 'matches' && PATH_FIELDS.includes(condition.field));
	const valueLabel = m.rule_condition_value();
	/** The dates of a document a condition compares with a day. */
	const DATED: readonly ConditionField[] = ['document_date', 'resubmission', 'retention'];
	const invalid = $derived(Boolean(error));
</script>

<RuleRow key={condition.key} {name} {error} moves {onup} {ondown} {onremove}>
	<Select
		aria-label={m.rule_condition_subject()}
		value={source ?? condition.field}
		options={conditionFieldOptions}
		onchange={changeSubject}
		class="w-full sm:w-44"
	/>
	{#if source}
		<Select
			aria-label={SOURCE_PART_LABELS[source]()}
			value={condition.field}
			options={partOptions}
			onchange={(field) => changePart(field as ConditionField)}
			class="w-full sm:w-44"
		/>
	{/if}
	{#if condition.field === 'step'}
		<Input
			aria-label={m.rule_step_path()}
			aria-invalid={invalid || undefined}
			placeholder={steps?.length ? `${steps[0]}.` : ''}
			value={condition.path ?? ''}
			maxlength={LIMITS.path}
			oninput={(event) => (condition.path = event.currentTarget.value.trim())}
			class="w-full font-mono sm:w-44"
		/>
		<InfoTip label={m.hint_about({ name: m.rule_step_path() })} size="sm" class="w-80">
			<p>{m.rule_step_path_hint()}</p>
		</InfoTip>
	{/if}
	{#if condition.field === 'fact'}
		<!-- Its kind and its role, any role unless one is chosen; a person's for admins. -->
		<Select
			aria-label={m.facts_add_kind()}
			value={condition.factKind ?? ''}
			options={factKindOptions}
			onchange={(kind) => (condition.factKind = kind)}
			class="w-full sm:w-44"
		/>
	{/if}
	{#if condition.field === 'field'}
		<Select
			aria-label={m.rule_condition_field()}
			aria-invalid={invalid && !condition.fieldId}
			value={condition.fieldId ?? ''}
			options={fieldOptions}
			onchange={(id) => id && changeField(condition, id, lookup.fields)}
			class="w-full sm:w-44"
		/>
	{/if}
	{#if lensRow}
		<Select
			aria-label={m.rule_condition_operator()}
			value={condition.op}
			options={LENS_OPS.map((op) => ({ value: op, label: LENS_OP_LABELS[op]() }))}
			onchange={(op) => (condition.op = op as Operator)}
			class="w-full sm:w-48"
		/>
		<div class="min-w-0 flex-1 basis-56">
			<Select
				aria-label={valueLabel}
				aria-invalid={invalid || undefined}
				value={single}
				options={withChoice(namedOptions(lenses ?? []), single)}
				onchange={(next) => (condition.value = next)}
			/>
		</div>
	{:else}
		<Select
			aria-label={m.rule_condition_operator()}
			value={condition.op}
			options={operatorOptions}
			onchange={(op) => changeOperator(condition, op as Operator, lookup.fields)}
			class="w-full sm:w-48"
		/>
		<div class="min-w-0 flex-1 basis-56">
			{#if takesNoValue(condition.op)}
				<span class="sr-only">{m.rule_no_value()}</span>
			{:else if tagScope}
				<!-- Tags of every kind and a topic are chosen in the tag picker, as in the actions
			     (web/DESIGN.md, "Fields"): one, or several for "ist eines von". -->
				<TagPicker
					id="condition-{condition.key}"
					label={valueLabel}
					title={TAG_TITLES[tagScope]()}
					scope={tagScope}
					tags={lookup.tags}
					selected={condition.op === 'in' ? list : single ? [single] : []}
					onchange={(next) => (condition.value = condition.op === 'in' ? next : (next[0] ?? ''))}
					single={condition.op !== 'in'}
					creating={false}
				/>
			{:else if condition.op === 'in' && choices}
				<MultiPicker
					label={valueLabel}
					{invalid}
					options={choices}
					selected={list}
					onchange={(next) => (condition.value = next)}
				/>
			{:else if condition.op === 'in'}
				<div class="flex flex-col gap-2">
					{#each list as entry, index (index)}
						<div class="flex gap-1">
							<Input
								aria-label={valueLabel}
								aria-invalid={invalid || undefined}
								value={entry}
								oninput={(event) =>
									(condition.value = list.map((item, at) =>
										at === index ? event.currentTarget.value : item
									))}
							/>
							<IconButton
								label={m.rule_remove_value({ name: entry })}
								onclick={() => (condition.value = list.filter((_, at) => at !== index))}
							>
								<X aria-hidden="true" />
							</IconButton>
						</div>
					{/each}
					<Button
						variant="outline"
						size="sm"
						class="w-fit"
						onclick={() => (condition.value = [...list, ''])}
					>
						{m.rule_add_value()}
					</Button>
				</div>
			{:else if trait}
				<MailValueInput
					{trait}
					label={valueLabel}
					{invalid}
					value={single}
					{keywords}
					onchange={(next) => (condition.value = next)}
				/>
			{:else if choices && searched}
				<!-- One of many by searching, as everywhere a contact or document type is chosen. -->
				<SearchSelect
					aria-label={valueLabel}
					aria-invalid={invalid || undefined}
					title={searched}
					value={single}
					options={choices}
					placeholder={m.rule_choose()}
					onchange={(next) => (condition.value = next)}
				/>
			{:else if choices && condition.field !== 'field'}
				<Select
					aria-label={valueLabel}
					aria-invalid={invalid || undefined}
					value={single}
					options={withChoice(choices, single)}
					onchange={(next) => (condition.value = next)}
				/>
			{:else if condition.field === 'step'}
				<div class="flex gap-1">
					{#if kinds.length > 1}
						<Select
							aria-label={m.rule_value_kind()}
							value={kind}
							options={kinds}
							onchange={setKind}
							class="w-28 shrink-0"
						/>
					{/if}
					{#if kind === 'date'}
						<DateInput
							label={valueLabel}
							{invalid}
							value={single}
							onchange={stepInput}
							class="min-w-0 flex-1"
						/>
					{:else if kind === 'number' || kind === 'text'}
						<Input
							type={kind === 'number' ? 'number' : 'text'}
							aria-label={valueLabel}
							aria-invalid={invalid || undefined}
							value={kind === 'number' ? shownNumber : single}
							oninput={(event) => stepInput(event.currentTarget.value)}
						/>
					{/if}
				</div>
			{:else if condition.field === 'hidden'}
				<Select
					aria-label={valueLabel}
					value={condition.value === false ? 'false' : 'true'}
					options={[
						{ value: 'true', label: m.value_yes() },
						{ value: 'false', label: m.value_no() }
					]}
					onchange={(next) => (condition.value = next === 'true')}
				/>
			{:else if DATED.includes(condition.field)}
				<DateInput
					label={valueLabel}
					{invalid}
					value={single}
					onchange={(next) => (condition.value = next)}
				/>
			{:else if condition.field === 'field'}
				<ValueInput
					{field}
					{textual}
					{invalid}
					label={valueLabel}
					value={condition.value}
					onchange={(next) => (condition.value = next)}
					{onunreadable}
				/>
			{:else if pattern}
				<!-- A pattern of paths, explained beside it, as in a folder rule. -->
				<div class="flex items-center gap-1">
					<Input
						aria-label={valueLabel}
						aria-invalid={invalid || undefined}
						placeholder={m.rule_path_pattern_placeholder()}
						value={single}
						oninput={(event) => (condition.value = event.currentTarget.value)}
						class="font-mono"
					/>
					<InfoTip label={m.hint_about({ name: m.rule_path_pattern() })} size="sm" class="w-80">
						<p>{m.rule_path_pattern_hint()}</p>
					</InfoTip>
				</div>
			{:else}
				<Input
					aria-label={valueLabel}
					aria-invalid={invalid || undefined}
					value={single}
					oninput={(event) => (condition.value = event.currentTarget.value)}
				/>
			{/if}
			{#if isRegex(condition)}
				<Choice bind:checked={condition.caseSensitive} class="mt-2">
					{m.rule_case_sensitive()}
				</Choice>
			{/if}
		</div>
	{/if}
</RuleRow>
