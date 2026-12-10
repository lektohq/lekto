<script lang="ts">
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import FormDialog from '#lib/components/FormDialog.svelte';
	import OrderList from '#lib/components/OrderList.svelte';
	import type { Lens } from '#lib/lenses.ts';
	import { m } from '#lib/paraglide/messages.js';

	// Put the user's lenses in order (web/DESIGN.md, "Lenses"): all of them in a list to drag or
	// move with the arrows. Saving reads the lenses as they are now first, so that one deleted
	// meanwhile (in another tab) drops out and one added follows at the end, as a new lens does;
	// `onchanged` then lets the page load them in their new order.
	let {
		open = $bindable(false),
		lenses,
		onchanged
	}: {
		open?: boolean;
		lenses: readonly Lens[];
		onchanged: () => void;
	} = $props();

	const id = $props.id();
	let order = $state<Lens[]>([]);

	// Filled when it opens; what changes while it is open is the person's.
	$effect(() => {
		if (!open) return;
		untrack(() => (order = [...lenses]));
	});

	async function save() {
		const now = await unwrap(api.GET('/api/v1/lenses'));
		const there = new Set(now.map((lens) => lens.id));
		const placed = new Set(order.map((lens) => lens.id));
		const ids = [
			...order.map((lens) => lens.id).filter((lens) => there.has(lens)),
			...now.map((lens) => lens.id).filter((lens) => !placed.has(lens))
		];
		await unwrap(api.PUT('/api/v1/lenses/order', { body: { ids } }));
		onchanged();
		toast.success(m.lens_order_saved());
	}
</script>

<FormDialog
	bind:open
	title={m.lens_order()}
	description={m.lens_order_hint()}
	submitLabel={m.save()}
	size="sm"
	action={save}
>
	<span id="{id}-lenses" class="sr-only">{m.lens_title()}</span>
	<OrderList
		bind:items={order}
		key={(lens) => lens.id}
		name={(lens) => lens.name}
		labelledby="{id}-lenses"
	/>
</FormDialog>
