<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { tabLink } from '#lib/addresses.ts';
	import { without } from '#lib/entries.ts';
	import { documentsLink } from '#lib/filters.ts';
	import { formatNumber } from '#lib/i18n.ts';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import type { Fact } from '#lib/components/FactLine.svelte';
	import { periodLong, periodShort } from '#lib/resubmission.ts';
	import MasterPages from '#lib/components/MasterPages.svelte';
	import MasterItemRow from '#lib/components/MasterItemRow.svelte';
	import PanelState from '#lib/components/PanelState.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import TypeAvatar from '#lib/components/TypeAvatar.svelte';
	import { loader } from '#lib/loader.svelte.ts';
	import { sortItems, type MasterSort } from '#lib/master-pages.ts';
	import { contactMatches, typeMatches } from '#lib/master-search.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { type Item, KINDS, rightOf } from '#lib/masterdata-api.ts';
	import { session } from '#lib/session.svelte.ts';
	import type { FieldDefinition, Tag, TagScope } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { scope } from '#lib/scope.svelte.ts';
	import { below, pathLabel } from '#lib/tags.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import Chip from '#lib/components/Chip.svelte';

	// Contacts (with their logo or initials, groups, aliases, identifiers, topics) or document
	// types (with their icon, description, groups, fields, title pattern, whether a relation
	// target), found by the search of the page, in the order of `sort`, a page at a time
	// (`MasterPages`). A link from the Tags tab lists the contacts of a group or topic, the types
	// of a group (`?group=`, `?topic=`, with the ones below it). A row opens the editor.
	//
	// Both rows are built alike (`MasterItemRow`): the avatar, what the item is (a contact's other
	// spelling, a type's description), its groups and what else it holds.
	let {
		kind,
		query = '',
		sort = 'name'
	}: { kind: 'contacts' | 'document-types'; query?: string; sort?: MasterSort } = $props();
	const ops = $derived(KINDS[kind]);
	// Who may not maintain the kind opens an item to see it, not to change it.
	const viewing = $derived(!session.may(rightOf(kind, 'maintain')));

	let items = $state<Item[] | null>(null);
	let tags = $state<Tag[]>([]);
	let fields = $state<FieldDefinition[]>([]);

	const byId = $derived(new Map(tags.map((tag) => [tag.id, tag])));
	/** `id` if it names a tag of `scope`; else null: the filter is ignored. */
	function known(id: string | null, scope: TagScope): string | null {
		return id !== null && byId.get(id)?.scope === scope ? id : null;
	}
	const group = $derived(
		known(page.url.searchParams.get('group'), kind === 'contacts' ? 'contact' : 'document_type')
	);
	const topic = $derived(
		kind === 'contacts' ? known(page.url.searchParams.get('topic'), 'topic') : null
	);
	const filterTag = $derived(byId.get(group ?? topic ?? '') ?? null);
	const listed = $derived.by(() => {
		let list = items ?? [];
		// A tag and those below it, once per filter, not per entry.
		const tree = (wanted: string) => below(tags, wanted).add(wanted);
		const within = (wanted: Set<string>, ids: readonly string[] | undefined) =>
			(ids ?? []).some((id) => wanted.has(id));
		if (group) {
			const groups = tree(group);
			list = list.filter((item) => within(groups, item.group_ids));
		}
		if (topic) {
			const topics = tree(topic);
			list = list.filter((item) => within(topics, item.topic_ids));
		}
		if (query.trim()) {
			list = list.filter((item) =>
				kind === 'contacts' ? contactMatches(item, query) : typeMatches(item, query)
			);
		}
		return sortItems(list, sort);
	});

	const list = loader(
		() =>
			Promise.all([
				ops.list({ counts: true, allUsers: scope.allUsers }),
				unwrap(api.GET('/api/v1/tags')),
				kind === 'document-types' ? unwrap(api.GET('/api/v1/fields')) : Promise.resolve([])
			]),
		(found) => ([items, tags, fields] = found)
	);
	masterDataDialogs.onDeleted((id) => (items &&= without(items, id)));

	// Once the tags are there, a filter naming no tag of its kind (deleted, mistyped) leaves the
	// URL instead of emptying the list without a chip to remove.
	$effect(() => {
		if (items === null) return;
		const params = page.url.searchParams;
		const stale =
			(params.has('group') && group === null) ||
			(kind === 'contacts' && params.has('topic') && topic === null);
		if (!stale) return;
		const kept = [`tab=${kind}`, group && `group=${group}`, topic && `topic=${topic}`];
		void goto(`?${kept.filter(Boolean).join('&')}`, { replace: true, reset: false });
	});

	// A link to a document type opens it.
	onMount(() => {
		const wanted = kind === 'document-types' ? page.url.searchParams.get('type') : null;
		if (wanted) masterDataDialogs.open('document-types', wanted);
	});

	// Again after a dialog saved (wherever it was opened), and with another scope.
	$effect(() => {
		void masterDataDialogs.changed;
		void scope.allUsers;
		void list.load();
	});

	/** An item's groups, by path. */
	function groupsOf(item: Item): Tag[] {
		return (item.group_ids ?? [])
			.map((id) => byId.get(id))
			.filter((tag): tag is Tag => tag !== undefined)
			.sort((a, b) => pathLabel(a).localeCompare(pathLabel(b)));
	}

	/** What the item is, under its name: a contact's other spelling, a type's description. */
	function aboutOf(item: Item): string | null {
		if (kind === 'document-types') return item.description || null;
		const aliases = item.aliases ?? [];
		if (aliases.length === 0) return null;
		return aliases.length === 1
			? m.master_alias_short({ alias: aliases[0] })
			: m.master_alias_more({ alias: aliases[0], count: formatNumber(aliases.length - 1) });
	}

	/** What else it holds: a contact's identifiers and topics; a type's fields, its title pattern
	 * (in full as tooltip), whether a relation target and its retention period (in full as
	 * tooltip). */
	function factsOf(item: Item): Fact[] {
		const facts: (Fact | null)[] = [];
		if (kind === 'contacts') {
			const identifiers = (item.identifiers ?? []).filter((entry) => entry.source !== 'rejected');
			const topics = item.topic_ids?.length ?? 0;
			facts.push(
				identifiers.length === 0
					? null
					: {
							text:
								identifiers.length === 1
									? m.master_identifier_one()
									: m.master_identifiers_many({ count: formatNumber(identifiers.length) })
						},
				topics === 0
					? null
					: {
							text:
								topics === 1
									? m.master_topic_one()
									: m.master_topics_many({ count: formatNumber(topics) })
						}
			);
		} else {
			const fieldsText = fieldsNote(item);
			facts.push(
				fieldsText ? { text: fieldsText } : null,
				item.title_pattern ? { text: m.master_title_pattern(), tooltip: item.title_pattern } : null,
				item.relation_target ? { text: m.master_relation_target() } : null,
				item.retention
					? {
							text: m.retention_badge({ period: periodShort(item.retention, { fields }) }),
							tooltip: periodLong(item.retention, { fields })
						}
					: null
			);
		}
		return facts.filter((fact) => fact !== null);
	}

	/** A type's own fields, and how many of them are required. */
	function fieldsNote(item: Item): string | null {
		const own = fields.filter((field) => field.document_type_ids?.includes(item.id));
		if (own.length === 0) return null;
		const required = own.filter((field) => field.required_document_type_ids.includes(item.id));
		const count =
			own.length === 1
				? m.master_field_one()
				: m.master_fields_many({ count: formatNumber(own.length) });
		return required.length > 0
			? m.master_fields_required({
					fields: count,
					required: m.master_required_count({ count: formatNumber(required.length) })
				})
			: count;
	}
</script>

<div class="flex flex-col gap-3">
	{#if filterTag}
		{const label = $derived(
			group !== null
				? m.master_filter_group({ name: pathLabel(filterTag) })
				: m.master_filter_topic({ name: pathLabel(filterTag) })
		)}
		<div>
			<Chip
				variant="selected"
				removeLabel={m.master_filter_remove({ name: label })}
				onremove={() => goto(tabLink(kind), { reset: false })}
			>
				{label}
			</Chip>
		</div>
	{/if}
	<PanelState
		problem={list.problem}
		loading={!items}
		empty={listed.length > 0
			? null
			: items?.length === 0
				? m.master_none()
				: m.assignment_none_found()}
		onretry={list.load}
	>
		<MasterPages items={listed} table={kind} {query}>
			{#snippet children(shown)}
				<Card.Root as="ul" size="flush" class="divide-y overflow-hidden" aria-label={ops.title()}>
					{#each shown as item (item.id)}
						<MasterItemRow
							name={item.name}
							about={aboutOf(item)}
							facts={factsOf(item)}
							chips={groupsOf(item)}
							{chip}
							rest={(groups) => groups.map(pathLabel).join(', ')}
							chipsWidth="w-50"
							factsWidth="w-60"
							{viewing}
							usage={{
								count: item.document_count,
								href: documentsLink({ [ops.filter]: [item.id] })
							}}
							onopen={() => masterDataDialogs.open(kind, item)}
						>
							{#snippet lead()}
								{#if kind === 'contacts'}
									<ContactAvatar contact={item} size="md" class="max-sm:size-10 max-sm:text-sm" />
								{:else}
									<TypeAvatar icon={item.icon} class="max-sm:size-10 max-sm:[&_svg]:size-5" />
								{/if}
							{/snippet}
						</MasterItemRow>
					{/each}
				</Card.Root>
			{/snippet}
		</MasterPages>
	</PanelState>
</div>

{#snippet chip(tag: Tag)}<TagChip {tag} look="group" size="sm" />{/snippet}
