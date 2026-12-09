<script lang="ts">
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import Segmented, { type Segment } from '#lib/components/Segmented.svelte';
	import Select from '#lib/components/Select.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { m } from '#lib/paraglide/messages.js';

	// What stands over the log of an intake channel, a mailbox's and a folder's alike: the note
	// that items without a rule now match one (with the next run at once while the channel is
	// not paused), then the views of the log by outcome with their counts and, where rules took
	// something, the choice of one rule. The bar waits for the log's summary (`rules`).
	let {
		waiting,
		enabled,
		runLabel,
		running,
		onrun,
		view,
		views,
		onview,
		rules,
		rule,
		onrule
	}: {
		/** The note on waiting items; empty for none. */
		waiting: string;
		enabled: boolean;
		runLabel: string;
		running: boolean;
		onrun: () => void;
		view: string;
		views: Segment[];
		onview: (view: string) => void;
		/** The rules the log names; null while its summary loads. */
		rules: readonly { id: string; name: string }[] | null;
		rule: string;
		onrule: (rule: string) => void;
	} = $props();

	const ruleOptions = $derived([
		{ value: '', label: m.mailbox_rules_all() },
		...(rules ?? []).map((item) => ({ value: item.id, label: item.name }))
	]);
</script>

{#if waiting}
	<Alert.Root variant="note" class="flex flex-wrap items-center justify-between gap-3">
		<Alert.Description>{waiting}</Alert.Description>
		{#if enabled}
			<Button size="sm" disabled={running} onclick={onrun}>
				<RefreshCw aria-hidden="true" />
				{runLabel}
			</Button>
		{/if}
	</Alert.Root>
{/if}

{#if rules}
	<div class="flex flex-wrap items-center justify-between gap-3">
		<Segmented label={m.mailbox_log()} value={view} onchange={onview} options={views} />
		{#if rules.length > 0}
			<Select
				aria-label={m.mailbox_rule_filter()}
				class="w-auto min-w-56"
				value={rule}
				onchange={onrule}
				options={ruleOptions}
			/>
		{/if}
	</div>
{/if}
