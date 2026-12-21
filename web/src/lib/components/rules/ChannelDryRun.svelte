<script lang="ts" module>
	/** What a dry run of an intake channel's rule says per item (`DryRunMailOut`,
	 * `DryRunFileOut`): who would decide it now, whether the rule's conditions hold, the rule
	 * before it, and whether it still waits for a rule. */
	export interface DryRunItem {
		id: string;
		decider: 'rule' | 'other' | 'fallback' | 'nothing';
		matches: boolean;
		rule: string | null;
		rule_id: string | null;
		waiting: boolean;
	}

	/** The words of one kind of channel ("Mails", "Abruf"; "Dateien", "Einlesen"). */
	export interface DryRunTexts {
		/** "1 Mail", "12 Dateien". */
		count: (count: number) => string;
		/** "3 von 50 Mails". */
		share: (taken: number, total: number) => string;
		/** "2 davon beim nächsten Abruf". */
		waiting: (count: number) => string;
		/** The head of the group the next run takes. */
		next: string;
		/** None of them. */
		nothing: (count: number) => string;
	}
</script>

<script lang="ts" generics="T extends DryRunItem">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-rules.md`.
	import Power from '@lucide/svelte/icons/power';
	import type { Snippet } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import DryRunGroup from '#lib/components/rules/DryRunGroup.svelte';
	import SelectionBar from '#lib/components/SelectionBar.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { Button, buttonVariants } from '#lib/components/ui/button/index.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { cn } from '#lib/utils.ts';

	// The dry run of a rule of an intake channel (web/DESIGN.md, "A rule's dry run"), a mail
	// rule's and a folder rule's alike: what the rule as it is stored would do with the
	// channel's latest items; it reads only. The items it would take stand in one group per
	// time (at the next run, or already dealt with) whose head says what it does to them; items
	// its conditions hold for but a rule of higher priority takes first stand last, a yellow
	// group per such rule. A paused rule is switched on in the bar (`onswitchon`). What it does
	// (`doing`) is a fixed list of texts, which may repeat: its rows are told apart by place.
	let {
		items,
		enabled,
		busy,
		doing,
		texts,
		ruleHref,
		row,
		onswitchon
	}: {
		items: T[];
		enabled: boolean;
		busy: boolean;
		/** What the rule does, in its words. */
		doing: string[];
		texts: DryRunTexts;
		ruleHref: (id: string) => string;
		row: Snippet<[T]>;
		onswitchon: () => void;
	} = $props();

	/** The groups folded away, by key. */
	const folded = new SvelteSet<string>();

	function fold(key: string) {
		if (!folded.delete(key)) folded.add(key);
	}

	const taken = $derived(items.filter((item) => item.decider === 'rule'));
	// What the rule takes at the next run (no rule took them), and what it would have taken
	// among the items already dealt with.
	const next = $derived(taken.filter((item) => item.waiting));
	const done = $derived(taken.filter((item) => !item.waiting));
	/** The items a rule before it takes, by that rule's id. */
	const before = $derived.by(() => {
		const groups: Record<string, { name: string; items: T[] }> = {};
		for (const item of items) {
			if (item.decider !== 'other' || !item.matches || !item.rule_id) continue;
			(groups[item.rule_id] ??= { name: item.rule ?? '', items: [] }).items.push(item);
		}
		return Object.entries(groups);
	});
	const conflicts = $derived(before.reduce((sum, [, group]) => sum + group.items.length, 0));
	const textLink = cn(buttonVariants({ variant: 'link', size: 'inline' }));
</script>

{#snippet bar()}
	<SelectionBar count={texts.share(taken.length, items.length)} {busy}>
		{#snippet hint()}
			{[
				next.length > 0 ? texts.waiting(next.length) : '',
				conflicts > 0 ? m.mail_rule_preview_before({ count: formatNumber(conflicts) }) : ''
			]
				.filter(Boolean)
				.join(' · ')}
		{/snippet}
		{#snippet actions()}
			{#if !enabled}
				<Button size="sm" {busy} onclick={onswitchon}>
					<Power aria-hidden="true" />
					{m.mail_rule_switch_on()}
				</Button>
			{/if}
		{/snippet}
	</SelectionBar>
{/snippet}

{#if !phone.current}{@render bar()}{/if}
{#if taken.length === 0 && conflicts === 0}
	<EmptyNote>{texts.nothing(items.length)}</EmptyNote>
{:else}
	<div class="flex flex-col gap-4">
		{#each [{ key: 'next', items: next, note: texts.next }, { key: 'rule', items: done, note: m.mail_rule_group_done() }] as group (group.key)}
			{#if group.items.length > 0}
				<DryRunGroup
					count={texts.count(group.items.length)}
					open={!folded.has(group.key)}
					onfold={() => fold(group.key)}
				>
					{#snippet head()}
						{#each doing as text, index (index)}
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
				count={texts.count(group.items.length)}
				conflict
				open={!folded.has(`before:${ruleId}`)}
				onfold={() => fold(`before:${ruleId}`)}
			>
				{#snippet head()}
					<Badge variant="yellow">{m.mail_rule_before({ name: group.name })}</Badge>
					<span class="text-sm text-muted-foreground">{m.mail_rule_before_hint()}</span>
					<a href={ruleHref(ruleId)} class={textLink}>
						{m.rule_open({ name: group.name })}
					</a>
				{/snippet}
				{#each group.items as item (item.id)}{@render row(item)}{/each}
			</DryRunGroup>
		{/each}
	</div>
{/if}
{#if phone.current}{@render bar()}{/if}
