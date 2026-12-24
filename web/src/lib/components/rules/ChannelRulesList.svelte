<script lang="ts" module>
	/** The words of one kind of channel in the list of its rules ("Postfach", "Ordner"). */
	export interface ChannelRulesTexts {
		/** No channel of the kind yet. */
		none: string;
		/** The button that makes one, in the intake channels. */
		newChannel: string;
		/** The title of a channel's section: "Postfach „Haushalt“". */
		section: (name: string) => string;
		/** The link to the channel's page. */
		toChannel: string;
		/** The name of the button "Neue Regel" of a channel. */
		newFor: (name: string) => string;
		/** The link to the channel's fallback. */
		fallbackChange: string;
	}
</script>

<script
	lang="ts"
	generics="C extends { id: string; name: string; fallback: 'nothing' | 'everything'; fallback_user_id: string | null }, R extends { id: string; name: string; enabled: boolean; disabled_reason: Reason | null }"
>
	import Plus from '@lucide/svelte/icons/plus';
	import {
		newRuleHref,
		ruleEditHref,
		ruleHref,
		systemHref,
		type RuleChannelKind
	} from '#lib/addresses.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import RuleListRow from '#lib/components/rules/RuleListRow.svelte';
	import { buttonVariants } from '#lib/components/ui/button/index.ts';
	import { withChanged } from '#lib/entries.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText, type Reason } from '#lib/reasons.ts';
	import { cn } from '#lib/utils.ts';

	// The rules of one kind of intake channel (mail rules, folder rules): one section per
	// channel, its rules in the order they are asked (priority, then name), the first that
	// matches decides; below them the channel's fallback, changed at the channel. A row's name
	// opens the rule's page; the switch pauses it, the pencil edits it. The link beside the title
	// opens the channel's page, "Neue Regel" makes a rule for that channel.
	let {
		kind,
		channels,
		rules = $bindable(),
		channelOf,
		channelHref,
		summaryOf,
		userName,
		texts,
		onswitch
	}: {
		/** Where its rules live: `/rules/<kind>/…`; a new one takes the channel as `?<kind>=`. */
		kind: RuleChannelKind;
		channels: readonly C[];
		rules: R[];
		channelOf: (rule: R) => string;
		channelHref: (channel: C) => string;
		summaryOf: (rule: R) => string;
		userName: (id: string | null) => string;
		texts: ChannelRulesTexts;
		onswitch: (id: string, enabled: boolean) => Promise<R | null>;
	} = $props();

	let busy = $state<string | null>(null);

	/** How the new rule names its channel in the URL. */
	const param = $derived(kind === 'mail' ? 'mailbox' : 'folder');
	const textLink = cn(buttonVariants({ variant: 'link', size: 'inline' }));
	// A text link that stands alone in a row of controls: its line is 22 px tall, its hit area
	// 24 px with a mouse and a finger's 44 px on a phone (web/DESIGN.md, "Touch targets").
	const ownLink = cn(
		textLink,
		'relative after:absolute after:inset-x-0 after:-inset-y-0.5 max-sm:after:-inset-y-3'
	);

	const fallback = (channel: C) =>
		channel.fallback === 'everything'
			? m.mail_rules_fallback_everything({ name: userName(channel.fallback_user_id) })
			: m.mail_rules_fallback_nothing();

	async function switchOne(rule: R, enabled: boolean) {
		busy = rule.id;
		const changed = await onswitch(rule.id, enabled);
		if (changed) rules = withChanged(rules, changed);
		busy = null;
	}
</script>

{#if channels.length === 0}
	<EmptyNote>
		{texts.none}
		{#snippet action()}
			<a href={systemHref('intake')} class={cn(buttonVariants({ variant: 'outline' }))}>
				<Plus aria-hidden="true" />
				{texts.newChannel}
			</a>
		{/snippet}
	</EmptyNote>
{:else}
	<div class="flex flex-col gap-6">
		{#each channels as channel (channel.id)}
			{@const own = rules.filter((rule) => channelOf(rule) === channel.id)}
			<section class="flex flex-col gap-2" aria-labelledby="{kind}-rules-{channel.id}">
				<div class="flex flex-wrap items-center justify-between gap-2">
					<SectionTitle size="card" id="{kind}-rules-{channel.id}">
						{texts.section(channel.name)}
					</SectionTitle>
					<span class="flex flex-wrap items-center gap-3">
						<a href={channelHref(channel)} class={ownLink}>{texts.toChannel}</a>
						<a
							href={newRuleHref(kind, { [param]: channel.id })}
							class={cn(buttonVariants({ variant: 'outline', size: 'sm' }))}
							aria-label={texts.newFor(channel.name)}
						>
							<Plus aria-hidden="true" />
							{m.rules_new()}
						</a>
					</span>
				</div>
				<ul class="flex flex-col gap-2">
					{#each own as rule (rule.id)}
						<RuleListRow
							href={ruleHref(rule.id, kind)}
							editHref={ruleEditHref(rule.id, kind)}
							name={rule.name}
							enabled={rule.enabled}
							busy={busy === rule.id}
							disabledReason={rule.disabled_reason ? reasonText(rule.disabled_reason) : null}
							onswitch={(enabled) => switchOne(rule, enabled)}
						>
							{#snippet summary()}{summaryOf(rule)}{/snippet}
						</RuleListRow>
					{/each}
				</ul>
				<p class="text-sm text-muted-foreground">
					{fallback(channel)}
					<a href={channelHref(channel)} class={textLink}>{texts.fallbackChange}</a>
				</p>
			</section>
		{/each}
	</div>
{/if}
