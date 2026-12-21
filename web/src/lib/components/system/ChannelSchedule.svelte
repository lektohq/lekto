<script lang="ts">
	import HintLabel from '#lib/components/HintLabel.svelte';
	import Select from '#lib/components/Select.svelte';
	import * as Field from '#lib/components/ui/field/index.ts';
	import { fallbackOptions, intervalOptions } from '#lib/intake-channels.ts';
	import type { UserName } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';

	// How often a channel is looked into and what an item no rule takes brings in: two fields of
	// the dialog of a mailbox and of an intake folder, in the grid the dialog lays out.
	let {
		id,
		interval = $bindable(),
		fallback = $bindable(),
		users,
		fallbackHint
	}: {
		/** What the ids of the two fields start with: `<id>-interval`, `<id>-fallback`. */
		id: string;
		/** Minutes, as the form holds them. */
		interval: string;
		/** `NOTHING` or the id of the person everything is taken for. */
		fallback: string;
		/** The people to choose from. */
		users: readonly UserName[];
		/** The explanation behind the label of the fallback, in the channel's words. */
		fallbackHint: string;
	} = $props();

	const fallbacks = $derived(fallbackOptions(users, fallback));
</script>

<Field.Field>
	<Field.Label for="{id}-interval">{m.mail_interval()}</Field.Label>
	<Select id="{id}-interval" bind:value={interval} options={intervalOptions(Number(interval))} />
</Field.Field>
<Field.Field>
	<HintLabel for="{id}-fallback" label={m.mail_fallback()} hint={fallbackHint} />
	<Select id="{id}-fallback" bind:value={fallback} options={fallbacks} />
</Field.Field>
