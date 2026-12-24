<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import type { Snippet } from 'svelte';
	import EditButton from '#lib/components/EditButton.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import ListRow from '#lib/components/ListRow.svelte';
	import RuleSwitch from '#lib/components/rules/RuleSwitch.svelte';
	import { m } from '#lib/paraglide/messages.js';

	// The row of a rule in a list, the same for document and mail rules (web/DESIGN.md, "Lists",
	// "Mail rules"): the name's link takes the whole row, badges beside it, the summary below,
	// why Lekto paused it in `destructive`. The switch and the pencil stand above the link for
	// whoever may change the rule; the others see a badge of its state.
	let {
		href,
		editHref,
		name,
		enabled,
		disabledReason = null,
		canChange = true,
		busy = false,
		onswitch,
		badges,
		summary
	}: {
		href: string;
		editHref: string;
		name: string;
		enabled: boolean;
		disabledReason?: string | null;
		canChange?: boolean;
		busy?: boolean;
		onswitch: (enabled: boolean) => void;
		badges?: Snippet;
		summary: Snippet;
	} = $props();
</script>

<ListRow {name} {href} label={m.rule_open({ name })} {badges}>
	{#snippet lines()}
		<span class="text-sm text-muted-foreground">{@render summary()}</span>
		{#if disabledReason}
			<span class="text-sm text-destructive">
				{m.rule_disabled_reason({ reason: disabledReason })}
			</span>
		{/if}
	{/snippet}
	{#snippet controls()}
		{#if canChange}
			<RuleSwitch {name} {enabled} {busy} {onswitch} />
			<EditButton label={m.rule_edit_title({ name })} href={editHref} />
		{:else}
			<Badge variant={enabled ? 'green' : 'muted'}>
				{#if enabled}<Check aria-hidden="true" />{/if}
				{enabled ? m.rule_on() : m.rule_off()}
			</Badge>
		{/if}
	{/snippet}
</ListRow>
