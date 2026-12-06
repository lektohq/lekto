<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import Power from '@lucide/svelte/icons/power';
	import RuleSwitch from '#lib/components/rules/RuleSwitch.svelte';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';
	import { switchMailRule } from '#lib/rules/switch.ts';
	import { untrack } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { BASE } from '#lib/base.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import DryRunGroup from '#lib/components/rules/DryRunGroup.svelte';
	import SelectionBar from '#lib/components/SelectionBar.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button, buttonVariants } from '#lib/components/ui/button/index.ts';
	import { formatMoment, formatNumber } from '#lib/i18n.ts';
	import { loadMailRuleLookup, namesOf, type MailRuleLookup } from '#lib/mail-rule-lookup.ts';
	import {
		actionTexts,
		dryRunBody,
		mailsCount,
		type DryRunMail,
		type MailRule
	} from '#lib/mail-rules.ts';
	import { folderLabel } from '#lib/mailboxes.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';

	// The dry run of a mail rule (as the document rules'; web/DESIGN.md, "A rule's dry run"):
	// what the rule as it is stored would do with the mailbox's latest mails, as Lekto recorded
	// them; it reads only. The mails it would take stand in one group whose
	// head says what it does to them; mails its conditions hold for but a rule of higher priority
	// takes first stand last, a yellow group per such rule. Saved, the rule is paused: the bar
	// switches it on.
	const id = $derived(page.params.id ?? '');
	const saved = $derived(page.url.searchParams.get('saved') === '1');
	let rule = $state<MailRule | null>(null);
	const loader = new RuleLoader<MailRuleLookup>(loadMailRuleLookup, m.mail_rule_not_found);
	const lookup = $derived(loader.lookup);
	let mails = $state<DryRunMail[] | null>(null);
	let busy = $state(false);
	/** The groups folded away, by key. */
	const folded = new SvelteSet<string>();

	// The rule, then what it would do; another rule in the URL drops both of the one before.
	$effect(() => {
		const wanted = id;
		untrack(() => {
			[rule, mails] = [null, null];
			void loader.load(
				async () => {
					const found = await unwrap(
						api.GET('/api/v1/mail-rules/{id}', { params: { path: { id: wanted } } })
					);
					const run = await unwrap(
						api.POST('/api/v1/mail-rules/dry-run', { body: dryRunBody(found) })
					);
					return { found, run };
				},
				({ found, run }) => ([rule, mails] = [found, run])
			);
		});
	});

	async function switchOne(enabled: boolean) {
		if (!rule) return;
		busy = true;
		// Switched on, it says what it takes at the fetch that follows.
		const said = !enabled
			? undefined
			: next.length === 1
				? m.mail_rule_switched_on_fetch_one()
				: next.length > 1
					? m.mail_rule_switched_on_fetch({ count: formatNumber(next.length) })
					: undefined;
		rule = (await switchMailRule(rule.id, enabled, said)) ?? rule;
		busy = false;
	}

	function fold(key: string) {
		if (!folded.delete(key)) folded.add(key);
	}

	const taken = $derived(mails?.filter((item) => item.decider === 'rule') ?? []);
	// What the rule takes at the next fetch (no rule took them), and what it
	// would have taken among the mails already dealt with.
	const next = $derived(taken.filter((item) => item.waiting));
	const done = $derived(taken.filter((item) => !item.waiting));
	/** The mails a rule before it takes, by that rule's id. */
	const before = $derived.by(() => {
		const groups: Record<string, { name: string; items: DryRunMail[] }> = {};
		for (const item of mails ?? []) {
			if (item.decider !== 'other' || !item.matches || !item.rule_id) continue;
			(groups[item.rule_id] ??= { name: item.rule ?? '', items: [] }).items.push(item);
		}
		return Object.entries(groups);
	});
	const conflicts = $derived(before.reduce((sum, [, group]) => sum + group.items.length, 0));
	const textLink = cn(buttonVariants({ variant: 'link', size: 'inline' }));
	const title = $derived(rule ? m.rule_apply_title({ name: rule.name }) : m.rule_apply_generic());
	const names = $derived(lookup ? namesOf(lookup) : null);
	const doing = $derived(rule && names ? actionTexts(rule, names) : []);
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

{#snippet bar()}
	<SelectionBar
		count={m.mail_rule_preview_count({
			taken: taken.length,
			total: formatNumber(mails?.length ?? 0)
		})}
		{busy}
	>
		{#snippet hint()}
			{[
				next.length > 0 ? m.mail_rule_preview_waiting({ count: formatNumber(next.length) }) : '',
				conflicts > 0 ? m.mail_rule_preview_before({ count: formatNumber(conflicts) }) : ''
			]
				.filter(Boolean)
				.join(' · ')}
		{/snippet}
		{#snippet actions()}
			{#if rule && !rule.enabled}
				<Button size="sm" {busy} onclick={() => void switchOne(true)}>
					<Power aria-hidden="true" />
					{m.mail_rule_switch_on()}
				</Button>
			{/if}
		{/snippet}
	</SelectionBar>
{/snippet}

{#snippet row(item: DryRunMail)}
	<li class="flex items-start gap-3 px-4 py-2.5">
		<div class="flex min-w-0 flex-1 flex-col gap-1 text-sm">
			<span class="truncate text-base font-medium">{item.subject || m.mail_rule_no_subject()}</span>
			<span class="truncate text-muted-foreground">
				{[
					item.sender,
					formatMoment(item.arrived_at),
					folderLabel(item.folder),
					item.attachments.length
						? m.mail_rule_dry_run_attachments({ count: formatNumber(item.attachments.length) })
						: ''
				]
					.filter(Boolean)
					.join(' · ')}
			</span>
		</div>
	</li>
{/snippet}

<div class="flex flex-col gap-6">
	<PageHeader
		{title}
		back={{
			href: rule ? `${BASE}/rules/mail/${id}` : `${BASE}/rules?kind=mail`,
			label: rule?.name ?? m.nav_rules()
		}}
		actions={rule ? switcher : undefined}
		subtitle={saved ? m.mail_rule_saved_hint() : m.mail_rule_apply_hint()}
	/>

	{#if loader.problem}
		<LoadProblem problem={loader.problem} onretry={loader.onretry} />
	{:else if !rule || !mails || !names}
		<Loading />
	{:else if mails.length === 0}
		<EmptyNote>{m.mail_rule_dry_run_none()}</EmptyNote>
	{:else}
		{#if !phone.current}{@render bar()}{/if}
		{#if taken.length === 0 && conflicts === 0}
			<EmptyNote>{m.mail_rule_preview_nothing({ count: formatNumber(mails.length) })}</EmptyNote>
		{:else}
			<div class="flex flex-col gap-4">
				{#each [{ key: 'next', items: next, note: m.mail_rule_group_waiting() }, { key: 'rule', items: done, note: m.mail_rule_group_done() }] as group (group.key)}
					{#if group.items.length > 0}
						<DryRunGroup
							count={mailsCount(group.items.length)}
							open={!folded.has(group.key)}
							onfold={() => fold(group.key)}
						>
							{#snippet head()}
								{#each doing as text (text)}
									<span class="text-sm font-medium">{text}</span>
								{/each}
								<span class="text-sm text-muted-foreground">{group.note}</span>
							{/snippet}
							{#each group.items as item (item.id)}{@render row(item)}{/each}
						</DryRunGroup>
					{/if}
				{/each}
				{#each before as [ruleId, group] (ruleId)}
					<DryRunGroup
						count={mailsCount(group.items.length)}
						conflict
						open={!folded.has(`before:${ruleId}`)}
						onfold={() => fold(`before:${ruleId}`)}
					>
						{#snippet head()}
							<Badge variant="yellow">{m.mail_rule_before({ name: group.name })}</Badge>
							<span class="text-sm text-muted-foreground">{m.mail_rule_before_hint()}</span>
							<a href="{BASE}/rules/mail/{ruleId}" class={textLink}>
								{m.rule_open({ name: group.name })}
							</a>
						{/snippet}
						{#each group.items as item (item.id)}{@render row(item)}{/each}
					</DryRunGroup>
				{/each}
			</div>
		{/if}
		{#if phone.current}{@render bar()}{/if}
	{/if}
</div>
