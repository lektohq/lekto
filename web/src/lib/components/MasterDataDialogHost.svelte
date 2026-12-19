<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-components-master-data.md`.
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { ApiError } from '#lib/api/problem.ts';
	import { BASE } from '#lib/base.ts';
	import FieldDialog from '#lib/components/FieldDialog.svelte';
	import MasterDataCreate from '#lib/components/MasterDataCreate.svelte';
	import MasterDataDialog from '#lib/components/MasterDataDialog.svelte';
	import PresetExportButton from '#lib/components/presets/PresetExportButton.svelte';
	import { describeError } from '#lib/errors.ts';
	import { logoFetching } from '#lib/logos.ts';
	import { type MasterDataRequest, masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import type { DocumentType, FieldDefinition, Tag } from '#lib/masterdata.svelte.ts';
	import {
		isTagKind,
		type Item,
		KINDS,
		kindOfScope,
		rightOf,
		type SimpleKind,
		TAG_KINDS,
		type Values
	} from '#lib/masterdata-api.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { session } from '#lib/session.svelte.ts';

	// The dialogs that add and change master data, for every page (`masterDataDialogs.open`):
	// contacts, document types, tags of each scope (a new one of any: its kind comes first) and
	// fields. A document type's dialog links the rule of its title pattern, unless it was opened
	// from that rule. What a picker makes opens in a dialog over the page or the first
	// (`masterDataDialogs.create`, `MasterDataCreate`). Who may create of a kind but not maintain
	// it sees an item that exists without changing it (`viewing`).
	const request = $derived(masterDataDialogs.request);
	const anyTag = $derived(request?.kind === 'any-tag');
	const viewing = $derived(
		request !== null &&
			request.kind !== 'any-tag' &&
			request.item !== null &&
			!session.may(rightOf(request.kind, 'maintain'))
	);
	const simple = $derived(
		request && request.kind !== 'fields' && request.kind !== 'any-tag'
			? (request.kind as SimpleKind)
			: null
	);

	let item = $state<Item | null>(null);
	// The contact's version as read, which saving passes on: a logo changed in the dialog raises
	// it (`logoChanged`).
	let version = $state<number | undefined>(undefined);
	let field = $state<FieldDefinition | null>(null);
	let types = $state<DocumentType[]>([]);
	let ruleId = $state<string | null>(null);
	let fields = $state<FieldDefinition[] | null>(null);
	let tags = $state<Tag[]>([]);
	let ready = $state(false);
	let fetching = $state(false);

	// What the dialog shows, loaded where only an id is given. It returns before it is assigned;
	// the effect below does not read the state it sets.
	async function loaded(wanted: MasterDataRequest) {
		if (wanted.kind === 'fields') {
			const [kinds, definition] = await Promise.all([
				unwrap(api.GET('/api/v1/document-types')),
				typeof wanted.item === 'string'
					? unwrap(api.GET('/api/v1/fields/{id}', { params: { path: { id: wanted.item } } }))
					: (wanted.item as FieldDefinition | null)
			]);
			return { kinds, definition, entry: null, rule: null, all: null, every: [] };
		}
		if (wanted.kind === 'any-tag') {
			const every = await unwrap(api.GET('/api/v1/tags'));
			return { kinds: null, definition: null, entry: null, rule: null, all: null, every };
		}
		// A contact is read afresh, also where a list gives it; saving sends its version
		// (`.knowledge/closed/contact-patch-version.md`).
		const given = wanted.item as Item | string | null;
		const id =
			typeof given === 'string' ? given : wanted.kind === 'contacts' && given ? given.id : null;
		const entry = id === null ? (given as Item | null) : await KINDS[wanted.kind].get(id);
		// The rest side by side: they need no more than the entry's id.
		const [rule, all, every, fetches] = await Promise.all([
			wanted.kind === 'document-types' && entry && !wanted.fromRule
				? unwrap(api.GET('/api/v1/rules', { params: { query: { scope: 'global' } } })).then(
						(rules) =>
							rules.find((found) => found.managed_by_document_type_id === entry.id)?.id ?? null
					)
				: null,
			// A document type shows its fields; its period, a type group's and a document tag's
			// counts from a date field.
			wanted.kind === 'document-types' || wanted.kind === 'tags' || wanted.kind === 'type-groups'
				? unwrap(api.GET('/api/v1/fields'))
				: null,
			// A tag goes under another; contacts and types are in groups.
			unwrap(api.GET('/api/v1/tags')),
			// A contact's logo may be fetched from its website, if the server does that.
			wanted.kind === 'contacts' ? logoFetching() : null
		]);
		if (fetches !== null) fetching = fetches;
		return { kinds: null, definition: null, entry, rule, all, every };
	}

	$effect(() => {
		const wanted = request;
		ready = false;
		item = null;
		version = undefined;
		field = null;
		ruleId = null;
		fields = null;
		if (!wanted) return;
		let current = true;
		loaded(wanted).then(
			({ kinds, definition, entry, rule, all, every }) => {
				if (!current) return;
				if (kinds) types = kinds;
				tags = every;
				[item, field, ruleId, fields, ready] = [entry, definition, rule, all, true];
				version = entry?.version;
			},
			(failure) => {
				if (!current) return;
				toast.error(describeError(failure));
				masterDataDialogs.close();
			}
		);
		return () => {
			current = false;
		};
	});

	/** What an item of each kind is, for the bar of a phone. */
	const NOUN: Record<SimpleKind, () => string> = {
		contacts: m.master_contact,
		'document-types': m.master_type,
		tags: m.tag_kind_document,
		'contact-groups': m.tag_kind_contact,
		'type-groups': m.tag_kind_type,
		topics: m.tag_kind_topic
	};

	/** When an item of each kind can be deleted. */
	const DELETE_HINT: Record<SimpleKind, () => string> = {
		contacts: m.master_delete_confirm,
		'document-types': m.master_delete_confirm,
		tags: m.tag_delete_confirm,
		'contact-groups': m.contact_group_delete_confirm,
		'type-groups': m.type_group_delete_confirm,
		topics: m.topic_delete_confirm
	};

	// A picker made a tag: there at once, then in the order of the trees.
	async function created(tag: Tag) {
		tags = [...tags.filter((other) => other.id !== tag.id), tag];
		try {
			tags = await unwrap(api.GET('/api/v1/tags'));
		} catch (failure) {
			toast.error(describeError(failure));
		}
	}

	// A logo uploaded or removed in the dialog changed the contact: saving goes on from its
	// version then, unless something else changed it meanwhile too (then the API refuses).
	async function logoChanged() {
		masterDataDialogs.saved();
		const id = item?.id;
		if (simple !== 'contacts' || !id || version === undefined) return;
		const before = version;
		try {
			const fresh = await KINDS.contacts.get(id);
			if (item?.id === id && version === before && fresh.version === before + 1) {
				version = fresh.version;
			}
		} catch {
			// Not known: saving keeps the version read, and the API says whether it changed.
		}
	}

	const changedMeanwhile = (failure: unknown) =>
		failure instanceof ApiError && failure.problem?.reason?.code === 'contact_changed_meanwhile';

	async function remove() {
		if (!simple || !item) return;
		await KINDS[simple].remove(item.id);
		toast.success(m.master_deleted());
		masterDataDialogs.close();
		masterDataDialogs.saved();
	}

	async function submit(values: Values) {
		const kind = anyTag && values.scope ? kindOfScope(values.scope) : simple;
		if (!kind) return;
		const ops = KINDS[kind];
		const id = item ? item.id : null;
		// A new document type comes with its fields (`create`); a type changed sets them after.
		if (!id) await ops.create(values);
		else {
			await ops.change(id, values, version).catch((failure: unknown) => {
				// Refused as changed meanwhile: the lists load again.
				if (changedMeanwhile(failure)) masterDataDialogs.saved();
				throw failure;
			});
			if (values.fields) {
				await unwrap(
					api.PUT('/api/v1/document-types/{id}/fields', {
						params: { path: { id } },
						body: { fields: values.fields.map(({ id, required }) => ({ field_id: id, required })) }
					})
				);
			}
		}
		toast.success(id ? m.master_saved() : m.master_created());
		masterDataDialogs.saved();
	}
</script>

{#if simple}
	<MasterDataDialog
		bind:open={() => ready && request !== null, (value) => !value && masterDataDialogs.close()}
		title={item ? (viewing ? item.name : m.master_edit({ name: item.name })) : KINDS[simple].add()}
		shortTitle={item ? NOUN[simple]() : KINDS[simple].add()}
		extra={KINDS[simple].extra}
		initial={item}
		submitLabel={item ? m.save() : m.create()}
		ruleHref={ruleId ? `${BASE}/rules/${ruleId}` : null}
		{fields}
		{tags}
		scope={isTagKind(simple) ? TAG_KINDS[simple] : null}
		{fetching}
		onlogo={logoChanged}
		ontagcreated={created}
		onsubmit={submit}
		ondelete={remove}
		deleteDescription={DELETE_HINT[simple]()}
		headAction={item && simple !== 'contacts' ? exportAction : undefined}
		readonly={viewing}
	/>
{:else if anyTag}
	<MasterDataDialog
		bind:open={() => ready && request !== null, (value) => !value && masterDataDialogs.close()}
		title={m.master_add_tag()}
		extra="tag"
		submitLabel={m.create()}
		{tags}
		chooseScope
		onsubmit={submit}
	/>
{:else if request?.kind === 'fields'}
	<FieldDialog
		bind:open={() => ready && request !== null, (value) => !value && masterDataDialogs.close()}
		initial={field}
		{types}
		onsaved={() => masterDataDialogs.saved()}
		readonly={viewing}
	/>
{/if}

<!-- A type or a tag that exists exports as a preset; a contact never (only a placeholder). -->
{#snippet exportAction()}
	{#if item}
		<PresetExportButton
			size="sm"
			thing={{
				kind: simple === 'document-types' ? 'document_type' : 'tag',
				id: item.id,
				name: item.name
			}}
		/>
	{/if}
{/snippet}

{#each masterDataDialogs.nested as nested (nested)}
	<MasterDataCreate request={nested} />
{/each}
