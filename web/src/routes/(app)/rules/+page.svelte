<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import Plus from '@lucide/svelte/icons/plus';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import {
		intakeFolderHref,
		mailboxHref,
		newRuleHref,
		ruleEditHref,
		ruleHref,
		ruleChannelOf,
		rulesHref,
		type RuleChannelKind
	} from '#lib/addresses.ts';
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
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import TitlePatternBadge from '#lib/components/rules/TitlePatternBadge.svelte';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { buttonVariants } from '#lib/components/ui/button/index.ts';
	import {
		NO_LOOKUP,
		type FieldDefinition,
		type Space,
		type UserName
	} from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';
	import { scope } from '#lib/scope.svelte.ts';
	import { canChangeRule } from '#lib/permissions.ts';
	import { describeTriggers } from '#lib/rules/describe.ts';
	import { dateFromApi } from '#lib/rules/model.ts';
	import { switchFolderRule, switchMailRule, switchRule } from '#lib/rules/switch.ts';
	import { placeLabel, placeOf } from '#lib/rules/places.ts';
	import { session } from '#lib/session.svelte.ts';
	import { SwitchList } from '#lib/switch-list.svelte.ts';
	import { cn } from '#lib/utils.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import PresetNewMenu from '#lib/components/presets/PresetNewMenu.svelte';

	type Rule = components['schemas']['RuleOut'];

	// The rules of the documents, and for who manages the intake the rules of the intake channels
	// beside them: a `Segmented` "Dokumente | Mails | Ordner" with their counts; the choice
	// stands in the URL.
	const kind = $derived(
		(session.may('manage:intake') && ruleChannelOf(page.url.searchParams)) || 'documents'
	);
	// What a mail rule names (every space), and what a folder rule does.
	let mailLookup = $state<MailRuleLookup | null>(null);
	let folderLookup = $state<FolderRuleLookup | null>(null);

	// Each list on its own, its problem too: that stands in its tab alone.
	const mailRules = new SwitchList<MailRule>(async (current) => {
		const [found, lookup] = await Promise.all([
			unwrap(api.GET('/api/v1/mail-rules')),
			loadMailRuleLookup()
		]);
		if (current()) mailLookup = lookup;
		return found;
	});
	const folderRules = new SwitchList<FolderRule>(async (current) => {
		const [found, lookup] = await Promise.all([
			unwrap(api.GET('/api/v1/folder-rules')),
			loadFolderRuleLookup()
		]);
		if (current()) folderLookup = lookup;
		return found;
	});

	/** Reads again what could not be read, for the other tabs too: their counts stand beside. */
	function retry() {
		for (const list of [rules, mailRules, folderRules]) if (list.problem) void list.load();
	}

	$effect(() => {
		if (!session.may('manage:intake')) return;
		untrack(() => {
			void mailRules.load();
			void folderRules.load();
		});
	});

	let users = $state<UserName[]>([]);
	let spaces = $state<Space[]>([]);
	// The fields, for the names of the dates rules run on.
	let fields = $state<FieldDefinition[]>([]);
	const lookup = $derived({ ...NO_LOOKUP, fields });

	const placeName = (rule: Rule) =>
		placeLabel(placeOf(rule), spaces, users, session.user?.id, m.rule_global);

	const rules = new SwitchList<Rule>(async (current) => {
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
		if (current()) [users, spaces, fields] = [names, known, defined];
		return found;
	});

	// Again after a master data dialog saved, and when the scope setting changes.
	$effect(() => {
		void masterDataDialogs.changed;
		void scope.allUsers;
		untrack(() => void rules.load());
	});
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
					href={newRuleHref()}
					kind="rule"
					title={m.preset_import_rules()}
					onimported={() => void rules.load()}
				/>
			{:else}
				<a href={newRuleHref(kind)} class={cn(buttonVariants())}>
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
				{ value: 'documents', label: m.rules_kind_documents(), count: rules.items?.length },
				{ value: 'mail', label: m.rules_kind_mail(), count: mailRules.items?.length },
				{ value: 'folder', label: m.rules_kind_folder(), count: folderRules.items?.length }
			]}
			onchange={(value) =>
				goto(rulesHref(value === 'documents' ? null : (value as RuleChannelKind)), {
					reset: false
				})}
			class="self-start"
		/>
	{/if}

	{#if kind === 'mail'}
		<PanelState problem={mailRules.problem} loading={!mailRules.items} onretry={retry} />
		{#if mailRules.items && mailLookup}
			{const names = $derived(mailNames(mailLookup))}
			<ChannelRulesList
				kind="mail"
				channels={mailLookup.mailboxes}
				list={mailRules}
				channelOf={(rule) => rule.mailbox_id}
				channelHref={(mailbox) => mailboxHref(mailbox.id)}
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
		{/if}
	{:else if kind === 'folder'}
		<PanelState problem={folderRules.problem} loading={!folderRules.items} onretry={retry} />
		{#if folderRules.items && folderLookup}
			{const names = $derived(folderNames(folderLookup))}
			<ChannelRulesList
				kind="folder"
				channels={folderLookup.folders}
				list={folderRules}
				channelOf={(rule) => rule.folder_id}
				channelHref={(folder) => intakeFolderHref(folder.id)}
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
		{/if}
	{:else}
		<PanelState problem={rules.problem} loading={!rules.items} onretry={retry} />
		{#if rules.items?.length === 0}
			<EmptyNote>
				{m.rules_none()}
				{#snippet action()}
					<a href={newRuleHref()} class={cn(buttonVariants({ variant: 'outline' }))}>
						<Plus aria-hidden="true" />
						{m.rules_new()}
					</a>
				{/snippet}
			</EmptyNote>
		{:else if rules.items}
			<ul class="flex flex-col gap-2">
				{#each rules.items as rule (rule.id)}
					<RuleListRow
						href={ruleHref(rule.id)}
						editHref={ruleEditHref(rule.id)}
						name={rule.name}
						enabled={rule.enabled}
						canChange={canChangeRule(rule, session.user, spaces)}
						busy={rules.busy.has(rule.id)}
						disabledReason={rule.disabled_reason ? reasonText(rule.disabled_reason) : null}
						onswitch={(enabled) => void rules.switch(rule.id, () => switchRule(rule.id, enabled))}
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
	{/if}
</div>
