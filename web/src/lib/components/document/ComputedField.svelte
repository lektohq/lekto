<script lang="ts">
	import Braces from '@lucide/svelte/icons/braces';
	import Lock from '@lucide/svelte/icons/lock';
	import { fieldKey } from '#lib/check-fields.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import type { components } from '#lib/api/schema.ts';
	import { fieldText } from '#lib/card-fields.ts';
	import CodeBlock from '#lib/components/CodeBlock.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import PickerShell from '#lib/components/PickerShell.svelte';
	import TemplateText from '#lib/components/templates/TemplateText.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { causeText } from '#lib/computed.ts';
	import { fieldLabel } from '#lib/describe.ts';
	import { describeError } from '#lib/errors.ts';
	import { formatMoment } from '#lib/i18n.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import type { FieldDefinition, Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { WRITTEN_BY } from '#lib/runs.ts';
	import { session } from '#lib/session.svelte.ts';
	import { TONE_TEXT } from '#lib/tones.ts';
	import { cn } from '#lib/utils.ts';

	type Preview = components['schemas']['TemplatePreviewOut'];
	type Cause = components['schemas']['Cause'];

	// A template field in a document's form: its value locked, as no one sets it. A click shows
	// what it is computed from (a popover; on a phone a sheet): the template, the values it
	// reads of this document and the ones it sees, when Lekto last computed it and why (from the
	// document's log, for those who may read it), and for an admin the way to the field.
	let {
		field,
		documentId,
		value,
		id,
		lookup
	}: {
		field: FieldDefinition;
		documentId: string;
		/** The document's value, in its API form; none: empty. */
		value: unknown;
		/** The id the field's label names. */
		id: string;
		lookup: Lookup;
	} = $props();

	let open = $state(false);
	let preview = $state<Preview | null>(null);
	let last = $state<{ at: string; cause: Cause; changed: string[] } | null>(null);
	let problem = $state<string | null>(null);
	let attempt = $state(0);

	// Asked as it opens: what the template reads, and the newest computation of the field.
	$effect(() => {
		void attempt;
		if (!open) return;
		const [document, template, key] = [documentId, field.template ?? '', fieldKey(field.id)];
		// What an earlier opening found stays out of sight until this one has its own.
		preview = null;
		last = null;
		problem = null;
		let current = true;
		const failed = (error: unknown) => {
			if (current) problem = describeError(error);
		};
		void unwrap(
			api.POST('/api/v1/templates/preview', {
				body: { template, document_id: document, purpose: 'field', field_id: field.id }
			})
		).then((found) => current && (preview = found), failed);
		// The log is for editors of the document's space and admins: without it no "when".
		void unwrap(api.GET('/api/v1/documents/{id}/log', { params: { path: { id: document } } })).then(
			(entries) => {
				if (!current) return;
				const entry = entries.findLast(
					(each) =>
						each.model_version === WRITTEN_BY.templates &&
						key in ((each.output.values ?? {}) as Record<string, unknown>)
				);
				last = entry
					? {
							at: entry.started_at,
							cause: entry.input.cause as Cause,
							changed: (entry.input.changed ?? []) as string[]
						}
					: null;
			},
			(error) => {
				if (!(error instanceof ApiError && error.status === 403)) failed(error);
			}
		);
		return () => {
			current = false;
		};
	});

	const shown = $derived(value === null || value === undefined ? null : fieldText(value, field));
	const inputs = $derived(
		(preview?.used ?? []).map((path) => ({ path, value: preview?.values?.[path] ?? null }))
	);
</script>

<PickerShell bind:open title={m.computed_info_title({ name: field.name })} class="w-80 p-3.5">
	{#snippet trigger(props)}
		<!-- Looks like a locked input; its label names it, the click explains it. -->
		<button
			{...props}
			type="button"
			{id}
			aria-describedby="{id}-value"
			class="flex min-h-11 w-full items-center justify-between gap-2 rounded-xl border border-input bg-muted/50 px-3 py-2 text-left text-sm transition-colors hover:bg-muted sm:min-h-9"
		>
			<span
				id="{id}-value"
				class={cn('min-w-0 break-words', shown === null && 'text-muted-foreground')}
			>
				{shown ?? m.value_unset()}
			</span>
			<Lock class="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
		</button>
	{/snippet}
	<div class="flex flex-col gap-3 text-sm max-sm:px-4 max-sm:pb-4">
		<p class="flex items-center gap-2 font-semibold">
			<Braces class="size-4 shrink-0 {TONE_TEXT.note}" aria-hidden="true" />
			{m.computed_info_title({ name: field.name })}
		</p>
		<CodeBlock><TemplateText text={field.template ?? ''} /></CodeBlock>
		{#if problem}<LoadProblem {problem} onretry={() => attempt++} />{/if}
		<dl class="flex flex-col gap-2">
			{#if inputs.length > 0}
				<div class="flex flex-col gap-0.5">
					<dt class="text-meta text-muted-foreground">{m.computed_info_inputs()}</dt>
					{#each inputs as input (input.path)}
						<dd class="flex min-w-0 items-baseline gap-2">
							<span class="tpl-variable shrink-0 font-mono text-xs">{input.path}</span>
							<span class="min-w-0 truncate">{input.value ?? m.value_unset()}</span>
						</dd>
					{/each}
				</div>
			{/if}
			{#if last}
				<div class="flex flex-col gap-0.5">
					<dt class="text-meta text-muted-foreground">{m.computed_latest()}</dt>
					<dd>
						{formatMoment(last.at)} · {causeText(
							{ cause: last.cause, changed: last.changed, source: null },
							(part) => fieldLabel(part, lookup)
						)}
					</dd>
				</div>
			{/if}
		</dl>
		<p class="text-meta text-muted-foreground">{m.computed_info_hint()}</p>
		{#if session.may('manage:fields')}
			<Button
				variant="link"
				class="h-auto self-start p-0"
				onclick={() => {
					open = false;
					masterDataDialogs.open('fields', field.id);
				}}
			>
				{m.field_def_edit()}
			</Button>
		{/if}
	</div>
</PickerShell>
