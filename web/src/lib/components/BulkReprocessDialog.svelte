<script lang="ts">
	import type { components } from '#lib/api/schema.ts';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import ReprocessFields from '#lib/components/ReprocessFields.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { MODEL_CALLS, WARN_ABOVE } from '#lib/bulk.ts';
	import type { BulkAction } from '#lib/bulk.svelte.ts';
	import { reportError } from '#lib/errors.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { NODE_LABELS } from '#lib/node-labels.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { descendants, isReprocessNode, pipeline, type GraphNode } from '#lib/pipeline.ts';
	import { readBySetting, type Vision } from '#lib/vision.ts';

	type ReprocessNode = components['schemas']['ReprocessNode'];

	// "Neu verarbeiten" of the selection mode (web/DESIGN.md, "Choosing many"): the step to
	// start from, with a warning where it asks a model for many documents. The steps are read
	// when it first opens; the step chosen stays for the next time.
	let {
		open = $bindable(false),
		count,
		documents,
		start
	}: {
		open?: boolean;
		count: number;
		/** The chosen documents in words: "3 Dokumente". */
		documents: string;
		start: (action: BulkAction) => Promise<void>;
	} = $props();

	let fromNode = $state<ReprocessNode>('ocr');
	let graph = $state.raw<GraphNode[] | null>(null);
	let vision = $state.raw<Vision | null>(null);

	const nodes = $derived(
		(graph ?? [])
			.map((entry) => entry.node)
			.filter(isReprocessNode)
			.map((node) => ({ value: node, label: NODE_LABELS[node]() }))
	);
	// From the model's step on, every document asks the model (proposal and facts).
	const asksModel = $derived(
		fromNode === 'signal_llm' || descendants(graph ?? [], fromNode).has('signal_llm')
	);
	// From the text recognition on, the VLM reads by itself as set (`LEKTO_VISION_READ`): a
	// warning says so before the person starts it, for every document chosen.
	const visionWarning = $derived(fromNode === 'ocr' ? readBySetting(vision) : null);

	$effect(() => {
		if (open && graph === null) void read();
	});

	async function read() {
		try {
			const found = await pipeline();
			graph = found.nodes;
			vision = found.vision;
		} catch (error) {
			reportError(error);
		}
	}
</script>

<FormDialog
	bind:open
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
