<script lang="ts">
	import InfoHint from '#lib/components/InfoHint.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import TemplateInput from '#lib/components/templates/TemplateInput.svelte';
	import { Input } from '#lib/components/ui/input/index.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { readNumber, shownNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { emptyMoney, isMoney, isPeriod } from '#lib/fields.ts';
	import PeriodInput from '#lib/components/PeriodInput.svelte';
	import { LIMITS, type DateNode, type DateSample, type Value } from '#lib/rules/model.ts';
	import DateInput from '#lib/components/DateInput.svelte';

	// One value of a field in its JSON form: text, number and date as text, yes/no as a
	// boolean, an amount with its currency, a choice from the field's list. `textual` asks for
	// plain text whatever the type (`contains`, `matches`); `template`: an action's value, which
	// may be a template (a text field's always; another type's with `templated`, switched with
	// `ontemplated`), `fields` the definitions a template may name, `date` the rule's trigger
	// `date` it sees (`trigger.*`). `onunreadable` says while a period's text cannot be read or a date is typed in part (the
	// value then is not what the field shows; see `PeriodInput`).
	let {
		field,
		value,
		onchange,
		label,
		id,
		invalid = false,
		textual = false,
		template = false,
		templated = false,
		ontemplated,
		fields,
		steps = [],
		date = null,
		sample = null,
		onunreadable
	}: {
		field: FieldDefinition | null;
		value: Value;
		onchange: (value: Value) => void;
		label: string;
		id?: string;
		invalid?: boolean;
		textual?: boolean;
		template?: boolean;
		/** An action's value of a field that is not text: edited as a template. */
		templated?: boolean;
		/** The person switched between a fixed value and a template. */
		ontemplated?: (templated: boolean) => void;
		fields?: readonly FieldDefinition[];
		/** A template's: the names of the rule's steps before it that ask. */
		steps?: readonly string[];
		/** A template's: the rule's trigger `date`, as the form holds it. */
		date?: DateNode | null;
		/** A template's: the document the rule's date reaches next, shown in its preview. */
		sample?: DateSample | null;
		onunreadable?: (unreadable: boolean) => void;
	} = $props();

	const uid = $props.id();

	const type = $derived(textual ? 'text' : (field?.data_type ?? 'text'));
	const raw = $derived(
		typeof value === 'string' ? value : typeof value === 'number' ? String(value) : ''
	);
	// A number in the user's format, as a field's value is (`fields.ts`).
	const text = $derived(type === 'number' ? shownNumber(raw) : raw);
	// The date field shows only YYYY-MM-DD; other spellings the API accepts stay visible as text.
	const dateField = $derived(
		(type === 'date' || type === 'period') && (text === '' || /^\d{4}-\d{2}-\d{2}$/.test(text))
	);
	const money = $derived(isMoney(value) ? value : emptyMoney());
	const choices = $derived([
		{ value: '', label: m.rule_choose() },
		...(field?.choices ?? []).map((choice) => ({ value: choice, label: choice })),
		...(text && !(field?.choices ?? []).includes(text)
			? [{ value: text, label: `${text} (${m.rule_unknown()})` }]
			: [])
	]);
</script>

{#if template && type === 'text'}
	<TemplateInput
		id={id ?? uid}
		{label}
		{invalid}
		{fields}
		{steps}
		{date}
		{sample}
		target={field}
		maxlength={LIMITS.text}
		bind:value={() => text, (next) => onchange(next)}
	/>
{:else if template && field}
	<div class="flex flex-col gap-2">
		<div class="flex items-center gap-1 self-start">
			<Segmented
				size="sm"
				label={m.rule_value_kind()}
				value={templated ? 'template' : 'value'}
				options={[
					{ value: 'value', label: m.rule_value_fixed() },
					{ value: 'template', label: m.rule_value_template() }
				]}
				onchange={(next) => ontemplated?.(next === 'template')}
			/>
			{#if templated}
				<InfoHint text={m.rule_value_template_hint()} about={m.rule_value_template()} />
			{/if}
		</div>
		{#if templated}
			<TemplateInput
				id={id ?? uid}
				{label}
				{invalid}
				{fields}
				{steps}
				{date}
				{sample}
				target={field}
				maxlength={LIMITS.text}
				bind:value={() => text, (next) => onchange(next)}
			/>
		{:else}
			{@render fixed()}
		{/if}
	</div>
{:else}
	{@render fixed()}
{/if}

{#snippet fixed()}
	{#if type === 'period' && isPeriod(value)}
		<PeriodInput
			{id}
			{label}
			{invalid}
			{value}
			onchange={(next) => onchange(next)}
			{onunreadable}
		/>
	{:else if type === 'boolean'}
		<Select
			{id}
			aria-label={label}
			aria-invalid={invalid || undefined}
			value={value === false ? 'false' : 'true'}
			options={[
				{ value: 'true', label: m.value_yes() },
				{ value: 'false', label: m.value_no() }
			]}
			onchange={(next) => onchange(next === 'true')}
		/>
	{:else if type === 'amount'}
		<div class="flex gap-2">
			<Input
				{id}
				aria-label={label}
				aria-invalid={invalid || undefined}
				inputmode="decimal"
				value={shownNumber(money.amount)}
				oninput={(event) => onchange({ ...money, amount: readNumber(event.currentTarget.value) })}
				class="min-w-0 flex-1"
			/>
			<Input
				aria-label={m.field_currency()}
				aria-invalid={invalid || undefined}
				maxlength={3}
				value={money.currency}
				oninput={(event) =>
					onchange({ ...money, currency: event.currentTarget.value.toUpperCase() })}
				class="w-20 uppercase"
			/>
		</div>
	{:else if type === 'choice'}
		<Select
			{id}
			aria-label={label}
			aria-invalid={invalid || undefined}
			value={text}
			options={choices}
			onchange={(next) => onchange(next)}
		/>
	{:else if dateField}
		<DateInput
			{id}
			{label}
			{invalid}
			value={text}
			onchange={(next) => onchange(next)}
			{onunreadable}
		/>
	{:else}
		<Input
			{id}
			aria-label={label}
			aria-invalid={invalid || undefined}
			type={type === 'link' ? 'url' : 'text'}
			inputmode={type === 'number' ? 'decimal' : undefined}
			autocapitalize={textual ? 'none' : undefined}
			autocorrect={textual ? 'off' : undefined}
			value={text}
			oninput={(event) =>
				onchange(
					type === 'number' ? readNumber(event.currentTarget.value) : event.currentTarget.value
				)}
		/>
	{/if}
{/snippet}
