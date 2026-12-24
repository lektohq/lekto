<script lang="ts">
	// Why it is built so: `.knowledge/closed/audit-frontend-performance-2.md`.
	import { page } from '$app/state';
	import { tabLink } from '#lib/addresses.ts';
	import UpdateNotice from '#lib/components/system/UpdateNotice.svelte';
	import ConfigurationTab from '#lib/components/system/ConfigurationTab.svelte';
	import IntakeTab from '#lib/components/system/IntakeTab.svelte';
	import JobsTab from '#lib/components/system/JobsTab.svelte';
	import OnDemand from '#lib/components/OnDemand.svelte';
	import SearchTab from '#lib/components/system/SearchTab.svelte';
	import TabBar from '#lib/components/TabBar.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { session, type Right } from '#lib/session.svelte.ts';
	import { systemTab, systemTabs, type SystemTab } from '#lib/system.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';

	// The page "System": what Lekto does by itself, for every user; acting on it (training,
	// trying jobs again, the maintenance) and the configuration are for who manages the system
	// (`manage:system`), the tab of the intake channels for who manages the intake.
	// The jobs come first, the maintenance is their dialog. The tab stands in the URL.
	const may = (right: Right) => session.may(right);
	const tab = $derived(systemTab(page.url.searchParams, may));
	const LABELS: Record<SystemTab, () => string> = {
		jobs: m.system_tab_jobs,
		automation: m.system_tab_automation,
		classifier: m.system_tab_classifier,
		search: m.system_tab_search,
		intake: m.system_tab_intake,
		configuration: m.system_tab_configuration
	};
</script>

<svelte:head><title>{LABELS[tab]()} · {m.nav_system()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader title={m.nav_system()} />
	<UpdateNotice />
	<TabBar
		label={m.system_tabs()}
		tabs={systemTabs(may).map((value) => ({
			key: value,
			href: tabLink(value),
			label: LABELS[value]()
		}))}
		current={tab}
	/>
	{#key tab}
		<!-- The charts of these two load when their tab is shown, not with the page. -->
		{#if tab === 'automation'}
			<OnDemand load={() => import('#lib/components/system/AutomationTab.svelte')} wanted />
		{:else if tab === 'classifier'}
			<OnDemand load={() => import('#lib/components/system/ClassifierTab.svelte')} wanted />
		{:else if tab === 'search'}
			<SearchTab />
		{:else if tab === 'intake'}
			<IntakeTab />
		{:else if tab === 'configuration'}
			<ConfigurationTab />
		{:else}
			<JobsTab />
		{/if}
	{/key}
</div>
