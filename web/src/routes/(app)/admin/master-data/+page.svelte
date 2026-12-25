<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import Import from '@lucide/svelte/icons/import';
	import Plus from '@lucide/svelte/icons/plus';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { tabLink } from '#lib/addresses.ts';
	import { focusAfterDelete } from '#lib/after-delete.ts';
	import FieldsPanel from '#lib/components/FieldsPanel.svelte';
	import IdentifiersPanel from '#lib/components/IdentifiersPanel.svelte';
	import MasterDataList from '#lib/components/MasterDataList.svelte';
	import ProposalsPanel from '#lib/components/ProposalsPanel.svelte';
	import TabBar from '#lib/components/TabBar.svelte';
	import TagsPanel from '#lib/components/TagsPanel.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { events } from '#lib/events.svelte.ts';
	import { latest } from '#lib/latest.ts';
	import { decidedKinds, listProposals } from '#lib/proposals.ts';
	import { onMount } from 'svelte';
	import { home } from '#lib/navigation.ts';
	import LoadProblem from '#lib/components/LoadProblem.svelte';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { session } from '#lib/session.svelte.ts';
	import { MASTER_TABS, masterTabOf, type MasterTab as Tab } from '#lib/master-tabs.ts';
	import { rightOf, TAG_KINDS, type SimpleKind, type TagKind } from '#lib/masterdata-api.ts';
	import { managesMasterData } from '#lib/token-rights.ts';
	import { kindFilter } from '#lib/tag-kinds.ts';
	import PageHeader from '#lib/components/page/PageHeader.svelte';
	import SearchField from '#lib/components/SearchField.svelte';
	import SortMenu from '#lib/components/SortMenu.svelte';
	import IconButton from '#lib/components/IconButton.svelte';
	import PresetImportDialog from '#lib/components/presets/PresetImportOnDemand.svelte';
	import {
		masterSortOf,
		masterSortShort,
		masterSorts,
		rememberMasterSort,
		type MasterSort,
		type SortedList
	} from '#lib/master-pages.ts';

	// Six tabs: contacts, document types, every kind of tag, fields, the identifiers no person
	// has confirmed (admins), and the names proposed (who may create a kind, with how many are
	// open). The tab stands in the URL (an unknown one is the first). The
	// page is for who may create a kind of master data (a role, and admins): a kind is added by
	// who may create it, with the button level with the title (on a phone an icon button), and
	// imported likewise. Each tab has its own search (in the state of the page).
	// The contacts and the types sort beside the search: by name or by most documents, in the
	// URL and remembered per list.
	const decides = $derived(decidedKinds((right) => session.may(right)).length > 0);
	const tabs = $derived(
		MASTER_TABS.filter(
			(value) => (value !== 'identifiers' || session.isAdmin) && (value !== 'proposals' || decides)
		)
	);
	// How many proposals are open, beside the tab's name: again after a dialog saved, a
	// proposal changed, or a reconnect.
	let proposals = $state(0);
	const newestCount = latest();
	async function countProposals() {
		const current = newestCount();
		if (!decides) return;
		try {
			const open = await listProposals();
			if (current()) proposals = open.length;
		} catch {
			// Without it the tab stands without a number.
		}
	}
	$effect(() => {
		void masterDataDialogs.changed;
		void events.generation;
		void countProposals();
	});
	onMount(() => events.on('proposal.changed', () => void countProposals()));
	const tab = $derived.by(() => {
		const wanted = masterTabOf(page.url.searchParams);
		return tabs.includes(wanted) ? wanted : tabs[0];
	});
	const allowed = $derived(managesMasterData((right) => session.may(right)));
	const ADD_KIND: Record<
		Exclude<Tab, 'identifiers' | 'proposals' | 'tags'>,
		SimpleKind | 'fields'
	> = {
		contacts: 'contacts',
		'document-types': 'document-types',
		fields: 'fields'
	};
	// The tags tab adds a tag of the kind it shows, else of any kind the user may create.
	const adds = $derived.by(() => {
		if (tab === 'identifiers' || tab === 'proposals') return false;
		if (tab !== 'tags') return session.may(rightOf(ADD_KIND[tab], 'create'));
		const shown = kindFilter(page.url.searchParams);
		if (shown) return session.may(rightOf(shown, 'create'));
		return (Object.keys(TAG_KINDS) as TagKind[]).some((kind) =>
			session.may(rightOf(kind, 'create'))
		);
	});
	const sorted = $derived<SortedList | null>(
		tab === 'contacts' || tab === 'document-types' ? tab : null
	);
	const sort = $derived<MasterSort>(sorted ? masterSortOf(page.url.searchParams, sorted) : 'name');

	/** Sort the list of the tab by `value`, from its first page. */
	function sortBy(value: string) {
		if (!sorted) return;
		const chosen = value as MasterSort;
		rememberMasterSort(sorted, chosen);
		// eslint-disable-next-line svelte/prefer-svelte-reactivity
		const next = new URLSearchParams(page.url.search);
		next.set('sort', chosen);
		next.delete('page');
		void goto(`?${next}`, { reset: false });
	}
	const queries = $state<Record<Tab, string>>({
		contacts: '',
		'document-types': '',
		tags: '',
		fields: '',
		identifiers: '',
		proposals: ''
	});
	const ADD: Record<Exclude<Tab, 'identifiers' | 'proposals'>, () => string> = {
		contacts: m.master_add_contact,
		'document-types': m.master_add_type,
		tags: m.master_add_tag,
		fields: m.master_add_field
	};
	const SEARCH: Record<Tab, () => string> = {
		contacts: m.master_search_contacts,
		'document-types': m.master_search_types,
		tags: m.master_search_tags,
		fields: m.master_search_fields,
		identifiers: m.master_search_identifiers,
		proposals: m.master_search_proposals
	};
	const LABEL: Record<Tab, () => string> = {
		contacts: m.master_contacts,
		'document-types': m.master_types,
		tags: m.master_tags,
		fields: m.master_fields,
		identifiers: m.master_identifiers,
		proposals: m.master_proposals
	};

	// "Importieren": presets of every kind (web/DESIGN.md, "Presets").
	let importing = $state(false);

	// The panels take the deleted item out of their list; the button to make one stands here.
	let addButton = $state<HTMLElement | null>(null);
	masterDataDialogs.onDeleted(() => focusAfterDelete(addButton));

	/** A new item of the tab; on the Tags tab of the kind it shows, else the kind comes first. */
	function add() {
		if (tab === 'identifiers' || tab === 'proposals') return;
		if (tab === 'tags') masterDataDialogs.open(kindFilter(page.url.searchParams) ?? 'any-tag');
		else masterDataDialogs.open(tab);
	}
</script>

<svelte:head><title>{m.nav_master_data()} · {m.app_name()}</title></svelte:head>

<div class="flex flex-col gap-6">
	<PageHeader title={m.nav_master_data()}>
		{#snippet actions()}
			{#if allowed && phone.current}
				<IconButton label={m.preset_import()} variant="outline" onclick={() => (importing = true)}>
					<Import aria-hidden="true" />
				</IconButton>
			{:else if allowed}
				<Button variant="outline" onclick={() => (importing = true)}>
					<Import aria-hidden="true" />
					{m.preset_import()}
				</Button>
			{/if}
			{#if tab === 'identifiers' || tab === 'proposals' || !adds}
				<!-- Identifiers are confirmed, proposals created from their row, not here. -->
			{:else if phone.current}
				<IconButton bind:ref={addButton} label={ADD[tab]()} variant="default" onclick={add}>
					<Plus aria-hidden="true" />
				</IconButton>
			{:else}
				<Button bind:ref={addButton} onclick={add}>
					<Plus aria-hidden="true" />
					{ADD[tab]()}
				</Button>
			{/if}
		{/snippet}
	</PageHeader>

	{#if !allowed}
		<!-- No retry; the way back is the overview. -->
		<LoadProblem problem={m.master_data_no_right()}>
			<Button variant="outline" href={home()}>{m.error_home()}</Button>
		</LoadProblem>
	{:else}
		<div>
			<!-- On a phone a shorter name for the types; the tabs scroll sideways with the cut edge
			     faded (web/DESIGN.md, "Tabs and switches"). -->
			<TabBar
				label={m.nav_master_data()}
				tabs={tabs.map((value) => ({
					key: value,
					href: tabLink(value),
					label:
						value === 'document-types' && phone.current ? m.master_types_short() : LABEL[value](),
					count: value === 'proposals' ? proposals : undefined
				}))}
				current={tab}
			/>
			<div class="mt-4 flex flex-col gap-3 sm:gap-4">
				<div class="flex items-center gap-2">
					<SearchField
						bind:value={queries[tab]}
						class="min-w-0 flex-1"
						label={m.master_search_label({ what: LABEL[tab]() })}
						placeholder={SEARCH[tab]()}
					/>
					{#if sorted}
						<SortMenu
							options={masterSorts()}
							value={sort}
							short={masterSortShort(sort)}
							onchange={sortBy}
							compact={phone.current}
							class="shrink-0"
						/>
					{/if}
				</div>
				{#key tab}
					{#if tab === 'fields'}
						<FieldsPanel query={queries.fields} />
					{:else if tab === 'identifiers'}
						<IdentifiersPanel query={queries.identifiers} />
					{:else if tab === 'proposals'}
						<ProposalsPanel query={queries.proposals} />
					{:else if tab === 'tags'}
						<TagsPanel query={queries.tags} />
					{:else}
						<MasterDataList kind={tab} query={queries[tab]} {sort} />
					{/if}
				{/key}
			</div>
		</div>
	{/if}
</div>

{#if allowed}
	<PresetImportDialog
		bind:open={importing}
		title={m.preset_import_title()}
		onimported={() => masterDataDialogs.saved()}
	/>
{/if}
