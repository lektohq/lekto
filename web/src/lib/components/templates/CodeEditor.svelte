<script lang="ts">
	import { untrack } from 'svelte';
	import TemplateText from '#lib/components/templates/TemplateText.svelte';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import type { EditorHandle } from '#lib/templates/codemirror.ts';
	import { filtersFor } from '#lib/templates/liquid.ts';
	import { templateNames, type TemplatePurpose } from '#lib/templates/values.ts';
	import { cn } from '#lib/utils.ts';

	// The editor of a template, loaded on first use; until then the text shows coloured. `handle`
	// edits at the selection (inserting a value, a filter). `large`: the template editor's size.
	// `readonly`: the text only, coloured, as a disabled field looks; no editor is loaded.
	let {
		id,
		value = $bindable(''),
		handle = $bindable(null),
		label,
		reason = null,
		fields,
		invalid = false,
		large = false,
		autofocus = false,
		maxlength,
		purpose = 'rule',
		steps = [],
		dated = false,
		others = [],
		readonly = false,
		class: className = ''
	}: {
		id: string;
		value?: string;
		handle?: EditorHandle | null;
		label?: string;
		/** Why the template is invalid, read with the field. */
		reason?: string | null;
		fields: readonly FieldDefinition[];
		invalid?: boolean;
		large?: boolean;
		autofocus?: boolean;
		/** The longest template the API takes. */
		maxlength: number;
		/** A webhook's body sees more values (`templateNames`). */
		purpose?: TemplatePurpose;
		/** A rule's step: the names of the steps before it that ask (`steps.<name>`). */
		steps?: readonly string[];
		/** A rule with the trigger `date`: it sees the day reached (`trigger.*`). */
		dated?: boolean;
		/** A template field's: what it sees of other documents (`otherNames`). */
		others?: readonly { name: string; label: string }[];
		/** Shown, never changed (an editor the person may only read). */
		readonly?: boolean;
		class?: string;
	} = $props();

	let host = $state<HTMLDivElement | null>(null);

	$effect(() => {
		const parent = host;
		if (!parent || readonly) return;
		let stopped = false;
		let mounted: EditorHandle | null = null;
		void import('#lib/templates/codemirror.ts').then(({ mountTemplateEditor }) => {
			if (stopped) return;
			mounted = mountTemplateEditor({
				parent,
				value: untrack(() => value),
				onchange: (next) => (value = next),
				completions: () => ({
					names: templateNames(purpose, steps, others, dated),
					fields: fields.map((field) => ({ key: field.key, name: field.name })),
					filters: filtersFor(purpose)
				}),
				id,
				label,
				invalid: untrack(() => invalid),
				reason: untrack(() => reason),
				maxlength,
				autofocus
			});
			handle = mounted;
		});
		return () => {
			stopped = true;
			mounted?.destroy();
			handle = null;
		};
	});

	// A value set from outside (the template editor applied, the form reset) reaches the editor.
	$effect(() => {
		handle?.setValue(value);
	});
	$effect(() => {
		handle?.setInvalid(invalid, reason);
	});
</script>

<div
	class={cn(
		'rounded-xl border border-input bg-card transition-colors focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/50 dark:bg-input/30',
		invalid &&
			'border-destructive ring-3 ring-destructive/20 focus-within:border-destructive focus-within:ring-destructive/20 dark:border-destructive/50 dark:ring-destructive/40 dark:focus-within:border-destructive/50 dark:focus-within:ring-destructive/40',
		large ? 'min-h-40' : 'min-h-11',
		readonly && 'cursor-not-allowed opacity-50',
		className
	)}
	data-slot="template-editor"
>
	<div bind:this={host}></div>
	{#if readonly}
		<div
			{id}
			class="px-4 py-[0.65rem] text-sm leading-normal"
			role="textbox"
			aria-readonly="true"
			aria-label={label}
			tabindex="0"
		>
			<TemplateText text={value} />
		</div>
	{:else if !handle}
		<div class="px-4 py-[0.65rem] text-sm leading-normal"><TemplateText text={value} /></div>
	{/if}
</div>
