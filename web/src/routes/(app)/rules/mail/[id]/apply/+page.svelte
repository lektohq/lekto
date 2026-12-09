<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import RuleSwitch from '#lib/components/rules/RuleSwitch.svelte';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';
	import { switchMailRule } from '#lib/rules/switch.ts';
	import { untrack } from 'svelte';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { BASE } from '#lib/base.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import ChannelDryRun, { type DryRunTexts } from '#lib/components/rules/ChannelDryRun.svelte';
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

	// The dry run of a mail rule (as the document rules'; web/DESIGN.md, "A rule's dry run"):
	// what the rule as it is stored would do with the mailbox's latest mails, as Lekto recorded
	// them, in the groups every rule of an intake channel shows (`ChannelDryRun`). Saved, the
	// rule is paused: the bar switches it on.
	const id = $derived(page.params.id ?? '');
	const saved = $derived(page.url.searchParams.get('saved') === '1');
	let rule = $state<MailRule | null>(null);
	const loader = new RuleLoader<MailRuleLookup>(loadMailRuleLookup, m.mail_rule_not_found);
	const lookup = $derived(loader.lookup);
	let mails = $state<DryRunMail[] | null>(null);
	let busy = $state(false);

	const TEXTS: DryRunTexts = {
		count: mailsCount,
		share: (taken, total) => m.mail_rule_preview_count({ taken, total: formatNumber(total) }),
		waiting: (count) => m.mail_rule_preview_waiting({ count: formatNumber(count) }),
		next: m.mail_rule_group_waiting(),
		nothing: (count) => m.mail_rule_preview_nothing({ count: formatNumber(count) })
	};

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

	/** The mails the rule takes at the next fetch. */
	const next = $derived(
		mails?.filter((item) => item.decider === 'rule' && item.waiting).length ?? 0
	);

	async function switchOne(enabled: boolean) {
		if (!rule) return;
		busy = true;
		// Switched on, it says what it takes at the fetch that follows.
		const said = !enabled
			? undefined
			: next === 1
				? m.mail_rule_switched_on_fetch_one()
				: next > 1
					? m.mail_rule_switched_on_fetch({ count: formatNumber(next) })
					: undefined;
		rule = (await switchMailRule(rule.id, enabled, said)) ?? rule;
		busy = false;
	}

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
		<ChannelDryRun
			items={mails}
			enabled={rule.enabled}
			{busy}
			{doing}
			texts={TEXTS}
			ruleHref={(ruleId) => `${BASE}/rules/mail/${ruleId}`}
			{row}
			onswitchon={() => void switchOne(true)}
		/>
	{/if}
</div>
