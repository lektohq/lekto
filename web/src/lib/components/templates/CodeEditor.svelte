<script lang="ts">
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { loadPart } from '#lib/app-part.ts';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import TemplateText from '#lib/components/templates/TemplateText.svelte';
	import { describeError } from '#lib/errors.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import type { FieldDefinition } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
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
	/** Why the editor did not arrive; it stays until the editor does. */
	let problem = $state<string | null>(null);
	let attempt = $state(0);

	$effect(() => {
		void attempt;
		const parent = host;
		if (!parent || readonly) return;
		let stopped = false;
		let mounted: EditorHandle | null = null;
		loadPart(() => import('#lib/templates/codemirror.ts')).then(
			({ mountTemplateEditor }) => {
				if (stopped) return;
				problem = null;
				mounted = mountTemplateEditor({
					parent,
					value: untrack(() => value),
					onchange: (next) => (value = next),
					onfull: () => toast.error(m.template_full({ max: formatNumber(maxlength) })),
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
			},
			(error: unknown) => {
				if (!stopped) problem = describeError(error);
			}
		);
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
			class="px-4 py-[calc((2.75rem-2px-1.5em)/2)] text-field leading-normal"
			role="textbox"
			aria-readonly="true"
			aria-label={label}
			tabindex="0"
		>
			<TemplateText text={value} />
		</div>
	{:else if !handle}
		<div class="px-4 py-[calc((2.75rem-2px-1.5em)/2)] text-field leading-normal">
			<TemplateText text={value} />
		</div>
		{#if problem}
			<div class="border-t px-4 py-3">
				<LoadProblem {problem} onretry={() => (attempt += 1)} />
			</div>
		{/if}
	{/if}
</div>
