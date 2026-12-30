<script lang="ts">
	import RuleRow from '#lib/components/rules/RuleRow.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import MultiPicker from '#lib/components/MultiPicker.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import { namedOptions, withChoice } from '#lib/components/rules/options.ts';
	import ValueInput from '#lib/components/rules/ValueInput.svelte';
	import TemplateInput from '#lib/components/templates/TemplateInput.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { spaceLabel, userChoice, userChoices, type Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { ACTION_LABELS } from '#lib/rules/describe.ts';
	import ConditionGroup, { type RowMoves } from '#lib/components/rules/ConditionGroup.svelte';
	import ConditionRow from '#lib/components/rules/ConditionRow.svelte';
	import { Input } from '#lib/components/ui/input/index.ts';
	import {
		MISSING,
		asFixed,
		asTemplate,
		canAddCondition,
		canAddGroup,
		checkDate,
		dateFromApi,
		dateToApi,
		defaultValue,
		isTemplated,
		LIMITS,
		newCondition,
		newDate,
		type ActionNode,
		type ConditionNode,
		type DateSample,
		type Missing,
		type RuleModel
	} from '#lib/rules/model.ts';
	import { formatList, formatNumber, quoted } from '#lib/i18n.ts';
	import { session } from '#lib/session.svelte.ts';
	import { TIMEOUT_MINUTES } from '#lib/tasks.ts';
	import TagPicker from '#lib/components/TagPicker.svelte';
	import DateTrigger from '#lib/components/rules/DateTrigger.svelte';
	import { untrack } from 'svelte';

	// One step: an action, a step that asks a webhook, or a condition. `targets` are where the
	// rule may file: the spaces whoever saves it edits, and other users' personal spaces
	// (handing the document over). `onunreadable` says while the value's text cannot be read
	// (see `ValueInput`). A condition step edits its conditions in `model` (the limits are the
	// rule's), with `errors` by key; `steps` are the names of the steps before that ask.
	// `sample`: the document its trigger `date` reaches next, which the previews of its templates
	// show. `spaceId`: the space of a space rule, whose members alone it notifies by name. The
	// templates of a rule with the trigger `date` in `model` see the day reached (`trigger.*`).
	let {
		action = $bindable(),
		lookup,
		targets,
		spaceId = null,
		error,
		missing = null,
		model = null,
		sample = null,
		errors = {},
		steps = [],
		number,
		onremove,
		onup,
		ondown,
		onunreadable,
		onconditionunreadable
	}: {
		action: ActionNode;
		lookup: Lookup;
		targets: readonly { value: string; label: string }[];
		spaceId?: string | null;
		error?: string;
		/** The kind of what the API did not find, if that is the error. */
		missing?: string | null;
		model?: RuleModel | null;
		sample?: DateSample | null;
		errors?: Record<string, string>;
		steps?: readonly string[];
		onunreadable?: (unreadable: boolean) => void;
		onconditionunreadable?: (key: string, unreadable: boolean) => void;
		/** Its place among the actions, from 1: for the names of its buttons. */
		number?: number;
		onremove: () => void;
		onup?: () => void;
		ondown?: () => void;
	} = $props();

	const invalid = $derived(Boolean(error));
	// The API refusing a person of a notification (deleted or deactivated since, or not visible)
	// is the one problem of the persons it has not found itself.
	const personRefused = $derived(invalid && missing === 'user');
	// A problem of the persons of a notification: none chosen, more than the limit, or one refused.
	const personsWrong = $derived(
		action.type === 'notify' &&
			action.recipients === 'users' &&
			(action.user_ids.length === 0 || action.user_ids.length > LIMITS.notifyUsers || personRefused)
	);
	const date = $derived(model?.triggers.includes('date') ? model.date : null);
	// Only a rule by date has one.
	const reached = $derived(date ? sample : null);
	const label = $derived(ACTION_LABELS[action.type]());

	// The day of a step that sets the resubmission, as the date block edits it; written back to
	// the step where it differs.
	let resubmitDate = $state(
		untrack(() => (action.type === 'set_resubmission' ? dateFromApi(action.date) : newDate()))
	);
	const resubmitProblem = $derived(
		action.type === 'set_resubmission' ? checkDate(resubmitDate, lookup.fields) : null
	);
	$effect(() => {
		const next = dateToApi(resubmitDate);
		untrack(() => {
			if (action.type !== 'set_resubmission') return;
			if (JSON.stringify(dateToApi(dateFromApi(action.date))) !== JSON.stringify(next)) {
				action.date = next;
			}
		});
	});

	// A space the rule files into that the caller may not file into (another editor saved it,
	// into a space the caller is no member of): kept, but saving needs another choice.
	const unreachable = $derived(
		action.type === 'set_space' &&
			action.space_id !== '' &&
			!targets.some((entry) => entry.value === action.space_id)
	);

	// A rule sends only through the webhooks of whoever saves it.
	const webhooks = $derived(
		(lookup.webhooks ?? [])
			.filter((webhook) => webhook.owner_id === session.user?.id)
			.map((webhook) => ({ value: webhook.id, label: webhook.name }))
	);

	// A template field is Lekto's: no rule sets it (those left out are named).
	const settable = $derived(lookup.fields.filter((entry) => entry.assignment !== 'template'));
	const computedNames = $derived(
		lookup.fields
			.filter((entry) => entry.assignment === 'template')
			.map((entry) => quoted(entry.name))
	);

	const field = $derived(
		action.type === 'set_field'
			? (lookup.fields.find((entry) => entry.id === action.field_id) ?? null)
			: null
	);

	// A field's value as a template or a fixed value: by the value as the action is shown or gets
	// another field, held from the first key typed on, then as the person switches (not anew
	// with every key).
	const templated = $derived(
		action.type === 'set_field' && (action.templated ?? isTemplated(field, action.value))
	);

	function switchTemplated(next: boolean) {
		if (action.type !== 'set_field' || !field) return;
		action.value = (
			next ? asTemplate(action.value) : asFixed(field, action.value)
		) as typeof action.value;
		action.templated = next;
		if (!next) onunreadable?.(false);
	}

	// Whom a rule notifies by name: the active members of its space, or anyone active for a
	// global one, and a person chosen before who is none since (deactivated, deleted), by name,
	// to take off; the active editors of its space are counted for the hint.
	const space = $derived(
		spaceId ? (lookup.spaces.find((entry) => entry.id === spaceId) ?? null) : null
	);
	const people = $derived(
		space
			? space.members
					.filter((member) => member.active)
					.map((member) => ({ value: member.user_id, label: userChoice(member) }))
			: userChoices(lookup.users)
	);
	const chosenBefore = $derived.by(() => {
		if (action.type !== 'notify') return [];
		const offered = new Set(people.map((person) => person.value));
		return [...new Set(action.user_ids)]
			.filter((id) => !offered.has(id))
			.flatMap((id) => {
				const person =
					lookup.users.find((user) => user.id === id) ??
					space?.members.find((member) => member.user_id === id);
				return person ? [{ value: id, label: userChoice(person) }] : [];
			});
	});
	const editors = $derived(
		space?.members.filter((member) => member.role === 'edit' && member.active).length ?? 0
	);
	const recipients = [
		{ value: 'editors', label: m.rule_notify_editors() },
		{ value: 'users', label: m.rule_notify_users() }
	];

	const MISSING_LABELS: Record<Missing, () => string> = {
		red: m.rule_missing_red,
		yellow: m.rule_missing_yellow,
		continue: m.rule_missing_continue
	};
	const missingOptions = MISSING.map((value) => ({ value, label: MISSING_LABELS[value]() }));
</script>

<RuleRow
	key={action.key}
	{label}
	info={action.type === 'condition' ? m.rule_condition_step_hint() : undefined}
	name={number ? m.rule_row_action({ number, kind: label }) : undefined}
	{error}
	errorId="action-error-{action.key}"
	moves
	{onup}
	{ondown}
	{onremove}
>
	<div class="flex min-w-0 flex-1 basis-64 flex-col gap-2">
		{#if action.type === 'set_space'}
			<Select
				aria-label={label}
				aria-invalid={invalid || undefined}
				bind:value={action.space_id}
				options={withChoice(targets, action.space_id, m.rule_space_unreachable())}
			/>
			{#if unreachable}
				<p class="text-sm text-muted-foreground">{m.rule_space_unreachable_hint()}</p>
			{/if}
		{:else if action.type === 'set_contact'}
			<SearchSelect
				aria-label={label}
				aria-invalid={invalid || undefined}
				title={m.picker_title_contact()}
				bind:value={action.contact_id}
				options={namedOptions(lookup.contacts)}
				placeholder={m.rule_choose()}
			/>
		{:else if action.type === 'set_document_type'}
			<SearchSelect
				aria-label={label}
				aria-invalid={invalid || undefined}
				title={m.picker_title_type()}
				bind:value={action.document_type_id}
				options={namedOptions(lookup.documentTypes)}
				placeholder={m.rule_choose()}
			/>
		{:else if action.type === 'set_topic'}
			<!-- The one choice of a topic, as at a document. -->
			<TagPicker
				id="topic-{action.key}"
				{label}
				title={m.picker_title_topic()}
				scope="topic"
				tags={lookup.tags}
				selected={action.topic_id ? [action.topic_id] : []}
				onchange={(next) => {
					if (action.type === 'set_topic') action.topic_id = next[0] ?? '';
				}}
				single
			/>
		{:else if action.type === 'set_title'}
			<TemplateInput
				id="title-{action.key}"
				{label}
				{invalid}
				fields={lookup.fields}
				{steps}
				{date}
				sample={reached}
				maxlength={LIMITS.text}
				bind:value={action.template}
			/>
		{:else if action.type === 'add_tags' || action.type === 'remove_tags'}
			<!-- The one field for tags, in their colours, as at a document. -->
			<TagPicker
				id="tags-{action.key}"
				{label}
				title={m.field_tags()}
				scope="document"
				tags={lookup.tags}
				selected={action.tag_ids}
				onchange={(next) => {
					if (action.type === 'add_tags' || action.type === 'remove_tags') action.tag_ids = next;
				}}
			/>
		{:else if action.type === 'set_field'}
			<Select
				aria-label={m.rule_condition_field()}
				aria-invalid={(invalid && !action.field_id) || undefined}
				value={action.field_id}
				options={withChoice(namedOptions(settable), action.field_id)}
				onchange={(id) => {
					if (action.type !== 'set_field') return;
					const chosen = lookup.fields.find((entry) => entry.id === id) ?? null;
					action.field_id = id;
					action.value = (defaultValue('field', 'is', chosen) ?? '') as typeof action.value;
					action.templated = chosen ? isTemplated(chosen, action.value) : undefined;
				}}
			/>
			{#if computedNames.length > 0 && !action.field_id}
				<p class="text-meta text-muted-foreground">
					{m.computed_left_out({ names: formatList(computedNames) })}
				</p>
			{/if}
			{#if action.field_id}
				<ValueInput
					{field}
					{invalid}
					template
					{templated}
					ontemplated={switchTemplated}
					fields={lookup.fields}
					{steps}
					{date}
					sample={reached}
					id="value-{action.key}"
					label={m.rule_condition_value()}
					value={action.value}
					onchange={(next) => {
						if (action.type !== 'set_field') return;
						if (action.templated === undefined && field) {
							action.templated = isTemplated(field, action.value);
						}
						action.value = next as typeof action.value;
					}}
					{onunreadable}
				/>
			{/if}
		{:else if action.type === 'force_review'}
			<TemplateInput
				id="reason-{action.key}"
				label={m.rule_review_reason()}
				{invalid}
				fields={lookup.fields}
				{steps}
				{date}
				sample={reached}
				maxlength={LIMITS.text}
				bind:value={action.reason}
			/>
			<p class="text-sm text-muted-foreground">{m.rule_review_hint()}</p>
		{:else if action.type === 'set_resubmission'}
			<DateTrigger
				bind:date={resubmitDate}
				{lookup}
				purpose="resubmission"
				error={resubmitProblem ? error : undefined}
				errorId="action-error-{action.key}"
				fault={resubmitProblem?.code === 'shift' ? 'shift' : 'field'}
			/>
			<TemplateInput
				id="resubmission-note-{action.key}"
				label={m.resubmit_note()}
				fields={lookup.fields}
				{steps}
				{date}
				sample={reached}
				maxlength={LIMITS.text}
				bind:value={action.note}
			/>
			<p class="text-sm text-muted-foreground">{m.rule_resubmission_hint()}</p>
		{:else if action.type === 'hide'}
			<p class="text-sm text-muted-foreground">{m.rule_hide_hint()}</p>
		{:else if action.type === 'trash'}
			<p class="text-sm text-muted-foreground">{m.rule_trash_hint()}</p>
		{:else if action.type === 'notify'}
			<div class="flex flex-col gap-2">
				<span id="notify-to-{action.key}" class="text-sm font-medium">{m.rule_notify_to()}</span>
				<Segmented
					class="w-fit"
					value={action.recipients}
					options={recipients}
					labelledby="notify-to-{action.key}"
					onchange={(value) => {
						if (action.type === 'notify') action.recipients = value as typeof action.recipients;
					}}
				/>
				{#if action.recipients === 'users'}
					<MultiPicker
						id="notify-users-{action.key}"
						label={m.rule_notify_users()}
						options={[...people, ...chosenBefore]}
						selected={action.user_ids}
						invalid={invalid && personsWrong}
						max={LIMITS.notifyUsers}
						full={m.rule_notify_full({ max: formatNumber(LIMITS.notifyUsers) })}
						onchange={(next) => {
							if (action.type === 'notify') action.user_ids = next;
						}}
					/>
					<p class="text-sm text-muted-foreground">
						{space
							? m.rule_notify_members_hint({ max: formatNumber(LIMITS.notifyUsers) })
							: m.rule_notify_users_hint({ max: formatNumber(LIMITS.notifyUsers) })}
					</p>
				{:else}
					<p class="text-sm text-muted-foreground">
						{#if !space}
							{m.rule_notify_editors_hint()}
						{:else if editors === 1}
							{m.rule_notify_editors_space_one({
								space: spaceLabel(space, lookup.users, session.user?.id),
								count: formatNumber(editors)
							})}
						{:else}
							{m.rule_notify_editors_space({
								space: spaceLabel(space, lookup.users, session.user?.id),
								count: formatNumber(editors)
							})}
						{/if}
					</p>
				{/if}
			</div>
			<TemplateInput
				id="notify-title-{action.key}"
				label={m.rule_notify_title()}
				invalid={invalid && !personsWrong}
				fields={lookup.fields}
				{steps}
				{date}
				sample={reached}
				maxlength={LIMITS.text}
				bind:value={action.title}
				example
			/>
			<TemplateInput
				id="notify-text-{action.key}"
				label={m.rule_notify_text()}
				fields={lookup.fields}
				{steps}
				{date}
				sample={reached}
				maxlength={LIMITS.text}
				bind:value={action.text}
				example
			/>
			<p class="text-sm text-muted-foreground">{m.rule_notify_hint()}</p>
		{:else if action.type === 'ask_webhook'}
			<div class="grid gap-3 sm:grid-cols-2">
				<Field.Field>
					<Field.Label for="ask-name-{action.key}">{m.rule_ask_name()}</Field.Label>
					<Input
						id="ask-name-{action.key}"
						class="font-mono"
						maxlength={LIMITS.stepName}
						aria-invalid={invalid || undefined}
						bind:value={action.name}
					/>
				</Field.Field>
				<Field.Field>
					<Field.Label for="ask-webhook-{action.key}">{m.rule_ask_webhook()}</Field.Label>
					<Select
						id="ask-webhook-{action.key}"
						aria-invalid={(invalid && !action.webhook_id) || undefined}
						bind:value={action.webhook_id}
						options={withChoice(webhooks, action.webhook_id, m.rule_webhook_unknown())}
					/>
				</Field.Field>
				<Field.Field>
					<Field.Label for="ask-timeout-{action.key}">{m.rule_ask_timeout()}</Field.Label>
					<Input
						id="ask-timeout-{action.key}"
						type="number"
						min={TIMEOUT_MINUTES.min}
						max={TIMEOUT_MINUTES.max}
						step={0.5}
						value={String(action.timeout_seconds / 60)}
						oninput={(event) => {
							if (action.type === 'ask_webhook') {
								action.timeout_seconds = Math.round(Number(event.currentTarget.value) * 60);
							}
						}}
					/>
				</Field.Field>
				<Field.Field>
					<Field.Label for="ask-missing-{action.key}">{m.rule_ask_missing()}</Field.Label>
					<Select
						id="ask-missing-{action.key}"
						value={action.missing}
						options={missingOptions}
						onchange={(next) => {
							if (action.type === 'ask_webhook') action.missing = next as Missing;
						}}
					/>
				</Field.Field>
			</div>
			<p class="text-sm text-muted-foreground">{m.rule_ask_name_hint()}</p>
			<p class="text-sm text-muted-foreground">
				{webhooks.length ? m.rule_ask_hint() : m.rule_send_webhook_none()}
			</p>
		{:else if action.type === 'condition' && model}
			{const rule = $derived(model)}
			{#snippet stepRow(condition: ConditionNode, moves: RowMoves)}
				<ConditionRow
					bind:condition={() => condition, (next) => Object.assign(condition, next)}
					{lookup}
					{steps}
					error={errors[condition.key]}
					{...moves}
					onunreadable={(unreadable) => onconditionunreadable?.(condition.key, unreadable)}
				/>
			{/snippet}
			<ConditionGroup
				bind:group={action.conditions}
				top
				{errors}
				row={stepRow}
				newCondition={() => newCondition('step')}
				canAddCondition={canAddCondition(rule)}
				canAddGroup={(group) => canAddGroup(rule, group)}
			/>
		{:else if action.type === 'send_webhook'}
			<Select
				aria-label={label}
				aria-invalid={invalid || undefined}
				bind:value={action.webhook_id}
				options={withChoice(webhooks, action.webhook_id, m.rule_webhook_unknown())}
			/>
			<p class="text-sm text-muted-foreground">
				{webhooks.length ? m.rule_send_webhook_hint() : m.rule_send_webhook_none()}
			</p>
		{/if}
	</div>
</RuleRow>
