<script
	lang="ts"
	generics="R extends ChannelRule, F, L extends ChannelLookup, C extends TreeCondition, D extends DryRunItem, X extends object"
>
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { ruleApplyHref, ruleEditHref, rulesHref } from '#lib/addresses.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import type { DryRunItem } from '#lib/components/rules/ChannelDryRun.svelte';
	import ChannelRuleView from '#lib/components/rules/ChannelRuleView.svelte';
	import RuleHeader from '#lib/components/rules/RuleHeader.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';
	import type { ChannelLookup, ChannelRule, RuleChannel } from '#lib/rule-channel.ts';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';
	import type { TreeCondition } from '#lib/rules/tree.ts';
	import { stillHere } from '#lib/still-here.ts';

	// The page of the rule of an intake channel (a mail rule's, a folder rule's), as a document
	// rule's: its name, the switch, "Bearbeiten", "Probelauf" and delete in the head; its channel
	// and priority below; the rule to read.
	let { channel, id }: { channel: RuleChannel<R, F, L, C, D, X>; id: string } = $props();

	let rule = $state<R | null>(null);
	const loader = new RuleLoader<L>(
		() => channel.lookup(),
		() => channel.texts.notFound()
	);
	const lookup = $derived(loader.lookup);
	let busy = $state(false);
	let removing = $state(false);

	const place = $derived(
		(rule && lookup ? channel.placeOf(rule, lookup) : undefined) ?? m.rule_unknown()
	);
	const list = $derived(rulesHref(channel.kind));

	// Another rule in the URL: the one before goes at once, with the question about deleting it;
	// a late answer for it is dropped.
	const here = stillHere(() => id);
	$effect(() => {
		const wanted = id;
		untrack(() => {
			rule = null;
			busy = removing = false;
			void loader.load(
				() => channel.get(wanted),
				(found) => (rule = found)
			);
		});
	});

	async function switchOne(enabled: boolean) {
		if (!rule) return;
		const still = here();
		busy = true;
		const changed = await channel.switch(rule.id, enabled);
		if (!still()) return;
		rule = changed ?? rule;
		busy = false;
	}

	async function remove() {
		const still = here();
		await channel.remove(id);
		toast.success(m.rule_deleted());
		if (still()) await goto(list);
	}
</script>

<svelte:head><title>{rule?.name ?? channel.texts.generic()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<RuleHeader
		title={rule?.name ?? channel.texts.generic()}
		back={{ href: list, label: m.nav_rules() }}
		{rule}
		{busy}
		editHref={ruleEditHref(id, channel.kind)}
		applyHref={ruleApplyHref(id, channel.kind)}
		disabledReason={rule?.disabled_reason ? reasonText(rule.disabled_reason) : null}
		onswitch={switchOne}
		ondelete={() => (removing = true)}
	>
		{#snippet badges()}
			<Badge variant="note">{channel.texts.badge(place)}</Badge>
		{/snippet}
	</RuleHeader>

	{#if loader.problem}
		<LoadProblem problem={loader.problem} onretry={loader.onretry} />
	{:else if !rule || !lookup}
		<Loading />
	{:else}
		<Card.Root as="section">
			<ChannelRuleView {channel} {rule} {place} {lookup} />
		</Card.Root>
	{/if}
</div>

<ConfirmDialog
	bind:open={removing}
	title={m.rule_delete({ name: rule?.name ?? '' })}
	description={channel.texts.deleteConfirm()}
	confirmLabel={m.delete_title()}
	onconfirm={remove}
/>
