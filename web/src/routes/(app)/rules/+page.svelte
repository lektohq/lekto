<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import Plus from '@lucide/svelte/icons/plus';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import ChannelRulesList from '#lib/components/rules/ChannelRulesList.svelte';
	import RuleListRow from '#lib/components/rules/RuleListRow.svelte';
	import Segmented from '#lib/components/Segmented.svelte';
	import {
		loadFolderRuleLookup,
		namesOf as folderNames,
		type FolderRuleLookup
	} from '#lib/folder-rule-lookup.ts';
	import { summaryOf as folderSummary, type FolderRule } from '#lib/folder-rules.ts';
	import {
		loadMailRuleLookup,
		namesOf as mailNames,
		type MailRuleLookup
	} from '#lib/mail-rule-lookup.ts';
	import { summaryOf as mailSummary, type MailRule } from '#lib/mail-rules.ts';
	import { untrack } from 'svelte';
	import { latest } from '#lib/latest.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import { BASE } from '#lib/base.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import TitlePatternBadge from '#lib/components/rules/TitlePatternBadge.svelte';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { buttonVariants } from '#lib/components/ui/button/index.ts';
	import { describeError } from '#lib/errors.ts';
	import {
		NO_LOOKUP,
		type FieldDefinition,
		type Space,
		type UserName
	} from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonsText } from '#lib/reasons.ts';
	import { scope } from '#lib/scope.svelte.ts';
	import { canChangeRule } from '#lib/permissions.ts';
	import { describeTriggers } from '#lib/rules/describe.ts';
	import { dateFromApi } from '#lib/rules/model.ts';
	import { switchFolderRule, switchMailRule, switchRule } from '#lib/rules/switch.ts';
	import { placeLabel, placeOf } from '#lib/rules/places.ts';
	import { session } from '#lib/session.svelte.ts';
	import { cn } from '#lib/utils.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import PresetNewMenu from '#lib/components/presets/PresetNewMenu.svelte';
	import Loading from '#lib/components/Loading.svelte';

	type Rule = components['schemas']['RuleOut'];

	// The rules of the documents, and for who manages the intake the rules of the intake channels
	// beside them: a `Segmented` "Dokumente | Mails | Ordner" with their counts; the choice
	// stands in the URL.
	const CHANNEL_KINDS = ['mail', 'folder'] as const;
	const kind = $derived.by(() => {
		const wanted = page.url.searchParams.get('kind');
		return session.may('manage:intake') && CHANNEL_KINDS.some((each) => each === wanted)
			? (wanted as (typeof CHANNEL_KINDS)[number])
			: 'documents';
	});
	let mailRules = $state<MailRule[] | null>(null);
	// What a mail rule names (every space).
	let mailLookup = $state<MailRuleLookup | null>(null);
	let folderRules = $state<FolderRule[] | null>(null);
	let folderLookup = $state<FolderRuleLookup | null>(null);

	// Its own count, as `load`: an answer overtaken by a later load is dropped.
	const nextChannels = latest();

	async function loadChannels() {
		if (!session.may('manage:intake')) return;
		const current = nextChannels();
		try {
			const found = await Promise.all([
				unwrap(api.GET('/api/v1/mail-rules')),
				loadMailRuleLookup(),
				unwrap(api.GET('/api/v1/folder-rules')),
				loadFolderRuleLookup()
			]);
			if (current()) [mailRules, mailLookup, folderRules, folderLookup] = found;
		} catch (error) {
			if (current()) problem = describeError(error);
		}
	}

	function retry() {
		problem = null;
		void load();
		void loadChannels();
	}

	$effect(() => {
		void session.may('manage:intake');
		untrack(() => void loadChannels());
	});

	let rules = $state<Rule[] | null>(null);
	let users = $state<UserName[]>([]);
	let spaces = $state<Space[]>([]);
	// The fields, for the names of the dates rules run on.
	let fields = $state<FieldDefinition[]>([]);
	const lookup = $derived({ ...NO_LOOKUP, fields });
	let problem = $state<string | null>(null);
	let busy = $state<string | null>(null);

	const placeName = (rule: Rule) =>
		placeLabel(placeOf(rule), spaces, users, session.user?.id, m.rule_global);

	let loads = 0;

	async function load() {
		const current = ++loads;
		try {
			const [found, names, known, defined] = await Promise.all([
				unwrap(
					api.GET('/api/v1/rules', {
						params: { query: { include_disabled: true, all_users: scope.query } }
					})
				),
				users.length > 0 ? users : unwrap(api.GET('/api/v1/users')),
				unwrap(api.GET('/api/v1/spaces', { params: { query: { all_users: scope.query } } })),
				unwrap(api.GET('/api/v1/fields'))
			]);
			// An earlier answer arriving late (the toggle switched twice) is dropped.
			if (current !== loads) return;
			[rules, users, spaces, fields, problem] = [found, names, known, defined, null];
		} catch (error) {
			if (current === loads) problem = describeError(error);
		}
	}

	// Again after a master data dialog saved, and when the scope setting changes.
	$effect(() => {
		void masterDataDialogs.changed;
		void scope.allUsers;
		untrack(() => void load());
	});

	async function switchOne(rule: Rule, enabled: boolean) {
		busy = rule.id;
		const changed = await switchRule(rule.id, enabled);
		if (changed) rules = (rules ?? []).map((entry) => (entry.id === changed.id ? changed : entry));
		busy = null;
	}
</script>

<svelte:head><title>{m.nav_rules()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader title={m.nav_rules()}>
		{#snippet actions()}
			<!-- Only rules on documents come as presets; mail and folder rules belong to their
			     mailbox or folder. -->
			{#if kind === 'documents'}
				<PresetNewMenu
					label={m.rules_new()}
					href="{BASE}/rules/new"
					kind="rule"
					title={m.preset_import_rules()}
					onimported={() => void load()}
				/>
			{:else}
				<a href="{BASE}/rules/{kind}/new" class={cn(buttonVariants())}>
					<Plus aria-hidden="true" />
					{m.rules_new()}
				</a>
			{/if}
		{/snippet}
	</PageHeader>

	{#if session.may('manage:intake')}
		<Segmented
			label={m.rules_kind()}
			value={kind}
			options={[
				{ value: 'documents', label: m.rules_kind_documents(), count: rules?.length },
				{ value: 'mail', label: m.rules_kind_mail(), count: mailRules?.length },
				{ value: 'folder', label: m.rules_kind_folder(), count: folderRules?.length }
			]}
			onchange={(value) => goto(value === 'documents' ? '?' : `?kind=${value}`)}
			class="self-start"
		/>
	{/if}

	{#if problem}
		<LoadProblem {problem} onretry={retry} />
	{:else if kind === 'mail'}
		{#if mailRules && mailLookup}
			{@const names = mailNames(mailLookup)}
			<ChannelRulesList
				kind="mail"
				channels={mailLookup.mailboxes}
				bind:rules={mailRules}
				channelOf={(rule) => rule.mailbox_id}
				channelHref={(mailbox) => `${BASE}/system/mailboxes/${mailbox.id}`}
				summaryOf={(rule) => mailSummary(rule, names)}
				userName={names.user}
				texts={{
					none: m.mail_rules_no_mailbox(),
					newChannel: m.mailbox_new(),
					section: (name) => m.mail_rules_mailbox({ name }),
					toChannel: m.mail_rules_to_mailbox(),
					newFor: (name) => m.mail_rules_new_for({ name }),
					fallbackChange: m.mail_rules_fallback_change()
				}}
				onswitch={(id, enabled) => switchMailRule(id, enabled)}
			/>
		{:else}
			<Loading />
		{/if}
	{:else if kind === 'folder'}
		{#if folderRules && folderLookup}
			{@const names = folderNames(folderLookup)}
			<ChannelRulesList
				kind="folder"
				channels={folderLookup.folders}
				bind:rules={folderRules}
				channelOf={(rule) => rule.folder_id}
				channelHref={(folder) => `${BASE}/system/folders/${folder.id}`}
				summaryOf={(rule) => folderSummary(rule, names)}
				userName={names.user}
				texts={{
					none: m.folder_rules_no_folder(),
					newChannel: m.folder_new(),
					section: (name) => m.folder_rules_folder({ name }),
					toChannel: m.folder_rules_to_folder(),
					newFor: (name) => m.folder_rules_new_for({ name }),
					fallbackChange: m.folder_rules_fallback_change()
				}}
				onswitch={(id, enabled) => switchFolderRule(id, enabled)}
			/>
		{:else}
			<Loading />
		{/if}
	{:else if !rules}
		<Loading />
	{:else if rules.length === 0}
		<EmptyNote>
			{m.rules_none()}
			{#snippet action()}
				<a href="{BASE}/rules/new" class={cn(buttonVariants({ variant: 'outline' }))}>
					<Plus aria-hidden="true" />
					{m.rules_new()}
				</a>
			{/snippet}
		</EmptyNote>
	{:else}
		<ul class="flex flex-col gap-2">
			{#each rules as rule (rule.id)}
				<RuleListRow
					href="{BASE}/rules/{rule.id}"
					editHref="{BASE}/rules/{rule.id}/edit"
					name={rule.name}
					enabled={rule.enabled}
					canChange={canChangeRule(rule, session.user, spaces)}
					busy={busy === rule.id}
					disabledReason={rule.disabled_reason
						? (reasonsText(rule.disabled_reasons, rule.disabled_reason) ?? '')
						: null}
					onswitch={(enabled) => switchOne(rule, enabled)}
				>
					{#snippet badges()}
						<Badge variant="note">{placeName(rule)}</Badge>
						{#if rule.managed_by_document_type_id}
							<TitlePatternBadge
								documentTypeId={rule.managed_by_document_type_id}
								name={rule.name}
								ruleId={rule.id}
							/>
						{/if}
					{/snippet}
					{#snippet summary()}
						{m.rule_priority_short({ priority: rule.priority })} ·
						{describeTriggers(rule.triggers, rule.date ? dateFromApi(rule.date) : null, lookup)}
					{/snippet}
				</RuleListRow>
			{/each}
		</ul>
	{/if}
</div>
