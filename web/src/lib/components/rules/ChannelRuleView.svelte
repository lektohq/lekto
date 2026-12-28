<script
	lang="ts"
	generics="R extends ChannelRule, F, L extends ChannelLookup, C extends TreeCondition, D extends DryRunItem, X extends object"
>
	import type { DryRunItem } from '#lib/components/rules/ChannelDryRun.svelte';
	import ConditionTree from '#lib/components/rules/ConditionTree.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import type { ChannelLookup, ChannelRule, RuleChannel } from '#lib/rule-channel.ts';
	import type { TreeCondition } from '#lib/rules/tree.ts';

	// The rule of an intake channel to read (a mail rule, a folder rule), as `RuleView` shows a
	// document rule: its channel, its conditions in the same tree (`ConditionTree`), its actions.
	let {
		channel,
		rule,
		place,
		lookup
	}: { channel: RuleChannel<R, F, L, C, D, X>; rule: R; place: string; lookup: L } = $props();

	const conditions = $derived(channel.treeOf(rule));
</script>

<dl class="grid grid-cols-1 gap-x-6 gap-y-4 break-words sm:grid-cols-[10rem_minmax(0,1fr)]">
	<dt class="text-sm font-medium text-muted-foreground">{channel.texts.place()}</dt>
	<dd>{place}</dd>
	<dt class="text-sm font-medium text-muted-foreground">{m.rule_conditions()}</dt>
	<dd>
		{#if conditions.items.length === 0}
			{channel.texts.every()}
		{:else}
			<ConditionTree group={conditions} describe={channel.conditionText} />
		{/if}
	</dd>
	<dt class="text-sm font-medium text-muted-foreground">{m.rule_actions()}</dt>
	<dd>
		<ul class="flex flex-col gap-1.5">
			{#each channel.actionTexts(rule, lookup) as text, index (index)}
				<li>{text}</li>
			{/each}
		</ul>
	</dd>
</dl>
