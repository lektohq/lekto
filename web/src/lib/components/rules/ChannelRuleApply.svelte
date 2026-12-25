<script
	lang="ts"
	generics="R extends ChannelRule, F, L extends ChannelLookup, C extends TreeCondition, D extends DryRunItem, X extends object"
>
	import { untrack } from 'svelte';
	import { page } from '$app/state';
	import { ruleHref, rulesHref, justSaved } from '#lib/addresses.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import ChannelDryRun, { type DryRunItem } from '#lib/components/rules/ChannelDryRun.svelte';
	import RuleSwitch from '#lib/components/rules/RuleSwitch.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import type { ChannelLookup, ChannelRule, RuleChannel } from '#lib/rule-channel.ts';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';
	import type { TreeCondition } from '#lib/rules/tree.ts';
	import { stillHere } from '#lib/still-here.ts';

	// The dry run of the rule of an intake channel (a mail rule's, a folder rule's; as the
	// document rules', web/DESIGN.md, "A rule's dry run"): what the rule as it is stored would do
	// with the channel's latest items, as Lekto recorded them, in the groups every rule of an
	// intake channel shows (`ChannelDryRun`). Saved, the rule is paused: the bar switches it on.
	let { channel, id }: { channel: RuleChannel<R, F, L, C, D, X>; id: string } = $props();

	const saved = $derived(justSaved(page.url.searchParams));
	let rule = $state<R | null>(null);
	const loader = new RuleLoader<L>(
		() => channel.lookup(),
		() => channel.texts.notFound()
	);
	const lookup = $derived(loader.lookup);
	let items = $state<D[] | null>(null);
	let busy = $state(false);

	const texts = $derived(channel.texts.dryRun());

	// The rule, then what it would do; another rule in the URL drops both of the one before, and
	// a late answer for it.
	const here = stillHere(() => id);
	$effect(() => {
		const wanted = id;
		untrack(() => {
			[rule, items] = [null, null];
			busy = false;
			void loader.load(
				async () => {
					const found = await channel.get(wanted);
					const run = await channel.dryRun(found);
					return { found, run };
				},
				({ found, run }) => ([rule, items] = [found, run])
			);
		});
	});

	/** The items the rule takes at the channel's next run. */
	const next = $derived(
		items?.filter((item) => item.decider === 'rule' && item.waiting).length ?? 0
	);

	async function switchOne(enabled: boolean) {
		if (!rule) return;
		const still = here();
		busy = true;
		// Switched on, it says what it takes at the run that follows.
		const said = enabled ? channel.texts.switchedOn(next) : undefined;
		const changed = await channel.switch(rule.id, enabled, said);
		if (!still()) return;
		rule = changed ?? rule;
		busy = false;
	}

	const title = $derived(rule ? m.rule_apply_title({ name: rule.name }) : m.rule_apply_generic());
	const doing = $derived(rule && lookup ? channel.actionTexts(rule, lookup) : []);
</script>

<svelte:head><title>{title} · {m.app_name()}</title></svelte:head>

{#snippet switcher()}
	<RuleSwitch
		name={rule?.name ?? ''}
		enabled={rule?.enabled ?? false}
		{busy}
		onswitch={(enabled) => void switchOne(enabled)}
	/>
{/snippet}

{#snippet row(item: D)}
	{@const shown = channel.row(item)}
	<li class="flex items-start gap-3 px-4 py-2.5">
		<div class="flex min-w-0 flex-1 flex-col gap-1 text-sm">
			<span class="truncate text-base font-medium">{shown.title}</span>
			<span class="truncate text-muted-foreground">
				{shown.details.filter(Boolean).join(' · ')}
			</span>
		</div>
	</li>
{/snippet}

<div class="flex flex-col gap-6">
	<PageHeader
		{title}
		back={{
			href: rule ? ruleHref(id, channel.kind) : rulesHref(channel.kind),
			label: rule?.name ?? m.nav_rules()
		}}
		actions={rule ? switcher : undefined}
		subtitle={saved ? channel.texts.savedHint() : channel.texts.applyHint()}
	/>

	{#if loader.problem}
		<LoadProblem problem={loader.problem} onretry={loader.onretry} />
	{:else if !rule || !items || !lookup}
		<Loading />
	{:else if items.length === 0}
		<EmptyNote>{channel.texts.dryRunNone()}</EmptyNote>
	{:else}
		<ChannelDryRun
			{items}
			enabled={rule.enabled}
			{busy}
			{doing}
			{texts}
			ruleHref={(ruleId) => ruleHref(ruleId, channel.kind)}
			{row}
			onswitchon={() => void switchOne(true)}
		/>
	{/if}
</div>
