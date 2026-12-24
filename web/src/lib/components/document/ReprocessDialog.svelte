<script lang="ts">
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { readPagesAgain } from '#lib/components/document/actions.ts';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import ReprocessFields from '#lib/components/ReprocessFields.svelte';
	import { Choice } from '#lib/components/ui/choice/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { readBySetting, type Reading, type Vision } from '#lib/vision.ts';

	type ReprocessNode = components['schemas']['ReprocessNode'];

	// "Neu verarbeiten" of one document: from which node, and where the vision language model read
	// it last time, whether it does again.
	let {
		id,
		nodes,
		setting,
		vision,
		reading,
		onstarted
	}: {
		id: string;
		/** The nodes the run may start from, the first chosen. */
		nodes: { value: ReprocessNode; label: string }[];
		/** The vision language model as set, if one is. */
		setting: Vision | null;
		/** The same, where it can read this document on request. */
		vision: Vision | null;
		reading: Reading | null;
		onstarted: () => void;
	} = $props();

	let open = $state(false);
	let fromNode = $state<ReprocessNode>('ocr');
	let visionAgain = $state(true);

	export function start() {
		if (nodes.length === 0) return;
		fromNode = nodes[0].value;
		visionAgain = true;
		open = true;
	}

	// From the text recognition on, the model reads by itself as set (`LEKTO_VISION_READ`); else
	// a text it read last time is lost.
	const bySetting = $derived(fromNode === 'ocr' ? readBySetting(setting) : null);
	const lost = $derived(bySetting ?? m.reprocess_vision_lost());
	// The text recognition runs again on a document the model read last time: ask whether the
	// model reads every page again, chosen by default, where it can. Not where it read by
	// itself and still does: the run follows the setting.
	const askVision = $derived(
		fromNode === 'ocr' &&
			(reading?.vision ?? false) &&
			((reading?.asked ?? false) || bySetting === null)
	);
	const withVision = $derived(askVision && vision !== null && visionAgain);

	async function reprocess() {
		if (withVision) await readPagesAgain(id);
		else {
			await unwrap(
				api.POST('/api/v1/documents/{id}/reprocess', {
					params: { path: { id } },
					body: { from_node: fromNode }
				})
			);
		}
		toast.success(withVision ? m.vision_started() : m.reprocess_started());
		onstarted();
	}
</script>

<FormDialog
	bind:open
	title={m.reprocess_title()}
	description={m.reprocess_hint()}
	submitLabel={withVision ? m.reprocess_with_vision() : m.reprocess_title()}
	shortSubmitLabel={m.reprocess_title()}
	action={reprocess}
>
	<ReprocessFields
		id="reprocess-node"
		{nodes}
		bind:fromNode
		note={askVision ? (vision ? null : lost) : bySetting}
	>
		{#if askVision && vision}
			<div class="flex flex-col gap-1.5">
				<Choice bind:checked={visionAgain} class="font-medium">
					{m.reprocess_vision_again()}
				</Choice>
				<p class="pl-6 text-sm text-muted-foreground">
					{visionAgain ? m.vision_hint({ endpoint: vision.endpoint, model: vision.model }) : lost}
				</p>
			</div>
		{/if}
	</ReprocessFields>
</FormDialog>
