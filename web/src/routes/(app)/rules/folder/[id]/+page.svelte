<script lang="ts">
	import { switchFolderRule } from '#lib/rules/switch.ts';
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { BASE } from '#lib/base.ts';
	import ConfirmDialog from '#lib/components/ConfirmDialog.svelte';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import Loading from '#lib/components/Loading.svelte';
	import ChannelRuleView from '#lib/components/rules/ChannelRuleView.svelte';
	import RuleHeader from '#lib/components/rules/RuleHeader.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import { FOLDER_RULES } from '#lib/folder-rule-channel.ts';
	import { loadFolderRuleLookup, type FolderRuleLookup } from '#lib/folder-rule-lookup.ts';
	import type { FolderRule } from '#lib/folder-rules.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';
	import { RuleLoader } from '#lib/rules/page.svelte.ts';

	// A folder rule's page, as a mail rule's: its name, the switch, "Bearbeiten", "Probelauf" and
	// delete in the head; its folder below; the rule to read.
	const id = $derived(page.params.id ?? '');
	let rule = $state<FolderRule | null>(null);
	const loader = new RuleLoader<FolderRuleLookup>(loadFolderRuleLookup, m.folder_rule_not_found);
	const lookup = $derived(loader.lookup);
	let busy = $state(false);
	let removing = $state(false);

	const folder = $derived(
		lookup?.folders.find((entry) => entry.id === rule?.folder_id)?.name ?? m.rule_unknown()
	);

	// Another rule in the URL: the one before goes at once, a late answer for it is dropped.
	$effect(() => {
		const wanted = id;
		untrack(() => {
			rule = null;
			void loader.load(
				() => unwrap(api.GET('/api/v1/folder-rules/{id}', { params: { path: { id: wanted } } })),
				(found) => (rule = found)
			);
		});
	});

	async function switchOne(enabled: boolean) {
		if (!rule) return;
		busy = true;
		rule = (await switchFolderRule(rule.id, enabled)) ?? rule;
		busy = false;
	}

	async function remove() {
		await unwrap(api.DELETE('/api/v1/folder-rules/{id}', { params: { path: { id } } }));
		toast.success(m.rule_deleted());
		await goto(`${BASE}/rules?kind=folder`);
	}
</script>

<svelte:head><title>{rule?.name ?? m.nav_rules()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<RuleHeader
		title={rule?.name ?? m.folder_rule_generic()}
		back={{ href: `${BASE}/rules?kind=folder`, label: m.nav_rules() }}
		{rule}
		{busy}
		editHref="{BASE}/rules/folder/{id}/edit"
		applyHref="{BASE}/rules/folder/{id}/apply"
		disabledReason={rule?.disabled_reason ? reasonText(rule.disabled_reason) : null}
		onswitch={switchOne}
		ondelete={() => (removing = true)}
	>
		{#snippet badges()}
			<Badge variant="note">{m.folder_rules_folder({ name: folder })}</Badge>
		{/snippet}
	</RuleHeader>

	{#if loader.problem}
		<LoadProblem problem={loader.problem} onretry={loader.onretry} />
	{:else if !rule || !lookup}
		<Loading />
	{:else}
		<Card.Root as="section">
			<ChannelRuleView channel={FOLDER_RULES} {rule} place={folder} {lookup} />
		</Card.Root>
	{/if}
</div>

<ConfirmDialog
	bind:open={removing}
	title={m.rule_delete({ name: rule?.name ?? '' })}
	description={m.folder_rule_delete_confirm()}
	confirmLabel={m.delete_title()}
	onconfirm={remove}
/>
