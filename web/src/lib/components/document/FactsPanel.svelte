<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import EmptyNote from '#lib/components/EmptyNote.svelte';
	import FoldedGroup from '#lib/components/FoldedGroup.svelte';
	import Copy from '@lucide/svelte/icons/copy';
	import Pencil from '@lucide/svelte/icons/pencil';
	import Plus from '@lucide/svelte/icons/plus';
	import Pin from '@lucide/svelte/icons/pin';
	import ScanQrCode from '@lucide/svelte/icons/scan-qr-code';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import UserCheck from '@lucide/svelte/icons/user-check';
	import UsersIcon from '@lucide/svelte/icons/users';
	import { untrack } from 'svelte';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import { copyText } from '#lib/clipboard.ts';
	import ChoiceCard from '#lib/components/ChoiceCard.svelte';
	import ContactAvatar from '#lib/components/ContactAvatar.svelte';
	import CodeThumb from '#lib/components/document/CodeThumb.svelte';
	import FactAdd from '#lib/components/document/FactAdd.svelte';
	import FactDecide from '#lib/components/document/FactDecide.svelte';
	import SourceChip from '#lib/components/document/SourceChip.svelte';
	import SearchSelect from '#lib/components/SearchSelect.svelte';
	import TagPicker from '#lib/components/TagPicker.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { reportError } from '#lib/errors.ts';
	import {
		codeSpans,
		evidenceLabel,
		grouped,
		holderLabel,
		identifierKey,
		roleLabel,
		shown,
		stateLabel,
		strengthLabel,
		type CodeFacts,
		type CodePlace,
		type DocumentNumber,
		type FactDecision,
		type Facts,
		type FoundIdentifier,
		type FoundPerson,
		type KeptFact,
		type NamedContact,
		type Span
	} from '#lib/facts.ts';
	import { formatMoney, formatNumber } from '#lib/i18n.ts';
	import { IDENTIFIER_KINDS, kindLabel } from '#lib/identifiers.ts';
	import type { Lookup } from '#lib/masterdata.svelte.ts';
	import { masterDataDialogs } from '#lib/masterdata-dialog.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { phone } from '#lib/phone.svelte.ts';
	import { ofScope, pathLabel } from '#lib/tags.ts';
	import { cn } from '#lib/utils.ts';
	import * as Card from '#lib/components/ui/card/index.ts';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import Eyebrow from '#lib/components/page/Eyebrow.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import IconButton from '#lib/components/IconButton.svelte';

	// The facts beside the text: what supports the document's contact, what speaks of other
	// contacts, the identifiers of no contact (admins attach them, with a topic of the contact,
	// the document's by default), and the codes on the pages. Hovering or focusing an entry
	// marks it in the text and on the pages; a click keeps the mark. A contact named here
	// shows its logo, and for admins it opens its editor (Tobi, 20.10.2026), also the other
	// contacts whose documents show an identifier.
	let {
		facts,
		documentId,
		lookup,
		topicId = null,
		admin,
		onmark,
		onshowcode,
		onchanged
	}: {
		facts: Facts;
		documentId: string;
		lookup: Lookup | null;
		/** The document's topic: an identifier attached points to it, if the contact has it. */
		topicId?: string | null;
		/** Admins attach identifiers (they are master data). */
		admin: boolean;
		/** The spans to mark in the text and on the pages under `label`, none to mark nothing;
		 * `reveal` after a click. */
		onmark: (spans: Span[], reveal: boolean, label: string) => void;
		/** Show a code where it stands on its page. */
		/** Show the code on one of its pages, all its places marked. */
		onshowcode: (code: CodeFacts, place: CodePlace) => void;
		/** After an identifier was attached, or a person decided about a fact. */
		onchanged: () => void;
	} = $props();

	type Entry = NamedContact | FoundIdentifier;

	let hover = $state<string | null>(null);
	let pinned = $state<string | null>(null);
	let attaching = $state<string | null>(null);
	let target = $state<'document' | 'other'>('document');
	let other = $state('');
	let attachTopic = $state('');
	let busy = $state(false);
	// The fact a person decides about (its entry's id), and whether they add one (#145 PR 6).
	let deciding = $state<string | null>(null);
	// The numbers of third parties fold away (Tobi, 28.10.2026); opened, they stay open while
	// the document is shown.
	let thirdOpen = $state(false);
	let adding = $state(false);
	// A long statement brings hundreds of facts: each group shows its first ones, the rest on
	// request, so that the tab opens at once however many there are.
	const SHOWN = 20;
	type Group = 'own' | 'others' | 'unknown' | 'third' | 'numbers' | 'decided';
	// The groups shown in full, for this document only: the page keeps this panel when it goes
	// on to the next one.
	let expanded = $state<{ documentId: string; groups: Group[] }>({ documentId: '', groups: [] });
	const showsAll = (group: Group) =>
		expanded.documentId === documentId && expanded.groups.includes(group);
	function toggleAll(group: Group) {
		const groups = expanded.documentId === documentId ? expanded.groups : [];
		expanded = {
			documentId,
			groups: groups.includes(group) ? groups.filter((g) => g !== group) : [...groups, group]
		};
	}
	function firstOf<T>(group: Group, items: readonly T[]): readonly T[] {
		return showsAll(group) ? items : items.slice(0, SHOWN);
	}
	// A click keeps a mark: the text scrolls to it (also when the entry was marked already).
	let reveal = false;
	let clicks = $state(0);

	const groups = $derived(grouped(facts));
	const contacts = $derived(lookup?.contacts ?? []);
	const contactOf = (id: string | null | undefined) =>
		contacts.find((contact) => contact.id === id) ?? null;
	const contactName = (id: string | null | undefined) => contactOf(id)?.name ?? '…';
	const documentContact = $derived(facts.contact_id ? contactName(facts.contact_id) : null);
	const active = $derived(hover ?? pinned);
	// The topics of the contact an identifier goes to; the document's topic first of all.
	const attachContact = $derived(target === 'document' ? facts.contact_id : other);
	const attachTopics = $derived.by(() => {
		const enabled = contacts.find((contact) => contact.id === attachContact)?.topic_ids ?? [];
		return ofScope(lookup?.tags ?? [], 'topic').filter((tag) => enabled.includes(tag.id));
	});
	$effect(() => {
		const topics = attachTopics;
		untrack(() => {
			if (topics.some((tag) => tag.id === attachTopic)) return;
			const own = topics.some((tag) => tag.id === topicId);
			attachTopic = own && topicId ? topicId : '';
		});
	});
	const topicName = (id: string | null | undefined) => {
		const tag = lookup?.tags.find((entry) => entry.id === id);
		return tag ? pathLabel(tag) : null;
	};

	const entryId = (entry: Entry) =>
		'kind' in entry ? `id:${identifierKey(entry)}` : `name:${entry.contact_id}`;
	const codeId = (index: number) => `code:${index}`;
	const personId = (person: FoundPerson) => `person:${person.user_id}`;
	const numberId = (number: DocumentNumber) => `number:${number.kind}:${number.value}`;

	$effect(() => {
		const id = active;
		void clicks;
		const scroll = reveal;
		reveal = false;
		if (id === null) {
			onmark([], false, '');
			return;
		}
		if (id.startsWith('code:')) {
			const code = facts.codes?.[Number(id.slice(5))];
			onmark(code ? codeSpans(facts, code) : [], scroll, code?.format ?? '');
			return;
		}
		if (id.startsWith('person:')) {
			const person = facts.persons?.find((item) => personId(item) === id);
			onmark(person?.spans ?? [], scroll, person?.name ?? '');
			return;
		}
		if (id.startsWith('number:')) {
			const number = facts.numbers?.find((item) => numberId(item) === id);
			onmark(number?.spans ?? [], scroll, number ? kindLabel(number.kind) : '');
			return;
		}
		if (id.startsWith('decided:')) {
			const fact = facts.decided?.find((item) => decidedId(item) === id);
			onmark(fact?.spans ?? [], scroll, fact ? kindLabel(fact.kind) : '');
			return;
		}
		const entry = [...facts.named, ...facts.identifiers].find((item) => entryId(item) === id);
		onmark(entry?.spans ?? [], scroll, entry ? entryLabel(entry) : '');
	});

	/** What a mark of the entry on the page says: the kind of an identifier, a contact's name. */
	function entryLabel(entry: Entry): string {
		return 'kind' in entry
			? kindLabel(entry.kind)
			: (contactOf(entry.contact_id)?.name ?? entry.name);
	}

	function pin(id: string) {
		pinned = pinned === id ? null : id;
		reveal = pinned !== null;
		clicks += 1;
	}

	function startAttach(item: FoundIdentifier) {
		const id = entryId(item);
		attaching = attaching === id ? null : id;
		target = facts.contact_id ? 'document' : 'other';
		other = '';
		attachTopic = topicId ?? '';
	}

	async function attach(item: FoundIdentifier) {
		const contact = target === 'document' ? facts.contact_id : other;
		if (!contact) return;
		busy = true;
		try {
			await unwrap(
				api.POST('/api/v1/contacts/{id}/identifiers', {
					params: { path: { id: contact } },
					// This document waits for the person who attaches it: judging again spares it.
					body: {
						kind: item.kind,
						value: item.value,
						...(attachTopic ? { topic_id: attachTopic } : {}),
						from_document_id: documentId
					}
				})
			);
			toast.success(
				m.facts_attach_done({ kind: kindLabel(item.kind), contact: contactName(contact) })
			);
			attaching = null;
			onchanged();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	async function decide(decision: FactDecision) {
		busy = true;
		try {
			await unwrap(
				api.POST('/api/v1/documents/{id}/facts/decisions', {
					params: { path: { id: documentId } },
					body: { at_contact: false, ...decision }
				})
			);
			toast.success(m.facts_decided_done({ kind: kindLabel(decision.kind) }));
			deciding = null;
			adding = false;
			onchanged();
		} catch (error) {
			reportError(error);
		} finally {
			busy = false;
		}
	}

	// The contact an admin corrects a contact's kind of fact at too: the document's.
	const correctAt = (kind: KeptFact['kind']) =>
		admin && facts.contact_id && IDENTIFIER_KINDS.includes(kind)
			? contactName(facts.contact_id)
			: null;
	const decidedId = (fact: KeptFact) => `decided:${fact.kind}:${fact.value}`;

	const copy = (text: string) => copyText(text);

	const fieldName = (id: string) => lookup?.fields.find((field) => field.id === id)?.name ?? '…';
	// The contact an IBAN of a code belongs to, as the identifiers of the facts say.
	const ibanContact = (iban: string) =>
		facts.identifiers.find(
			(item) => item.kind === 'iban' && item.value === iban.replace(/\s+/g, '').toUpperCase()
		)?.contact_id ?? null;
</script>

{#snippet contactLink(id: string)}
	{@const contact = contactOf(id)}
	{#if admin}
		<!-- Admins change the contact right here: its dialog opens over the page. -->
		<button
			type="button"
			class="inline-flex max-w-full min-w-0 cursor-pointer items-center gap-1.5 font-medium text-foreground underline-offset-2 hover:underline"
			onclick={() => masterDataDialogs.open('contacts', id)}
		>
			<ContactAvatar contact={contact ?? { name: '…' }} size="xs" />
			<span class="truncate">{contact?.name ?? '…'}</span>
		</button>
	{:else}
		<span class="inline-flex max-w-full min-w-0 items-center gap-1.5 font-medium text-foreground">
			<ContactAvatar contact={contact ?? { name: '…' }} size="xs" />
			<span class="truncate">{contact?.name ?? '…'}</span>
		</span>
	{/if}
{/snippet}

{#snippet decideButton(id: string, fact: KeptFact)}
	<IconButton
		size="sm"
		class="shrink-0"
		label={m.facts_decide_value_label({ value: fact.written ?? shown(fact) })}
		hint={m.facts_decide()}
		aria-expanded={deciding === id}
		onclick={() => {
			deciding = deciding === id ? null : id;
			attaching = null;
		}}
	>
		<Pencil aria-hidden="true" />
	</IconButton>
{/snippet}

{#snippet keptRow(id: string, fact: KeptFact, spans: Span[])}
	<div
		class={cn('rounded-xl transition-colors', active === id && 'bg-panel')}
		onmouseenter={() => (hover = id)}
		onmouseleave={() => (hover = null)}
		role="presentation"
	>
		<div class="flex items-center gap-2">
			<button
				type="button"
				class="flex min-w-0 flex-1 flex-col items-start gap-0.5 px-2.5 py-2 text-left"
				aria-pressed={pinned === id}
				disabled={spans.length === 0}
				onclick={() => pin(id)}
				onfocus={() => (hover = id)}
				onblur={() => (hover = null)}
			>
				<span class="text-xs font-medium text-muted-foreground">
					{kindLabel(fact.kind)}
					<span class="font-normal">· {roleLabel(fact.role)}</span>
				</span>
				<span
					class={cn(
						'font-mono text-meta break-words',
						fact.state === 'rejected' && 'text-muted-foreground line-through'
					)}
				>
					{fact.written ?? fact.value}
				</span>
				{#if stateLabel(fact.state)}
					<span class="text-xs text-muted-foreground">{stateLabel(fact.state)}</span>
				{/if}
				{#if fact.holder}
					<span class="text-xs text-muted-foreground">{holderLabel(fact.holder)}</span>
				{/if}
			</button>
			{#if facts.editable}
				<div class="pr-1.5">{@render decideButton(id, fact)}</div>
			{/if}
		</div>
		{#if deciding === id}
			<FactDecide
				{fact}
				contact={correctAt(fact.kind)}
				{busy}
				ondecide={decide}
				oncancel={() => (deciding = null)}
			/>
		{/if}
	</div>
{/snippet}

{#snippet more(group: Group, total: number)}
	{#if total > SHOWN}
		<Button
			variant="link"
			size="inline"
			class="min-h-11 px-2.5 text-meta font-normal sm:min-h-0"
			onclick={() => toggleAll(group)}
		>
			{showsAll(group) ? m.facts_fewer() : m.facts_more({ count: formatNumber(total - SHOWN) })}
		</Button>
	{/if}
{/snippet}

{#snippet entryRow(entry: Entry, contactId: string | null)}
	{@const id = entryId(entry)}
	{@const identifier = 'kind' in entry ? entry : null}
	{@const named = 'kind' in entry ? null : entry}
	<div
		class={cn('rounded-xl transition-colors', active === id && 'bg-panel')}
		onmouseenter={() => (hover = id)}
		onmouseleave={() => (hover = null)}
		role="presentation"
	>
		<div class="flex items-center gap-2 px-2.5 py-2">
			<button
				type="button"
				class="flex min-w-0 flex-1 flex-col items-start gap-0.5 text-left"
				aria-pressed={pinned === id}
				onclick={() => pin(id)}
				onfocus={() => (hover = id)}
				onblur={() => (hover = null)}
			>
				<span class="text-xs font-medium text-muted-foreground">
					{identifier
						? kindLabel(identifier.kind)
						: named?.alias
							? m.facts_alias()
							: m.facts_name()}
					{#if identifier}
						<span class="font-normal">· {roleLabel(identifier.role)}</span>
					{/if}
				</span>
				<span
					class={cn(
						'text-sm break-words',
						identifier && 'font-mono text-meta',
						identifier?.state === 'rejected' && 'text-muted-foreground line-through'
					)}
				>
					{identifier ? shown(identifier) : named?.name}
				</span>
				{#if identifier && stateLabel(identifier.state)}
					<span class="text-xs text-muted-foreground">{stateLabel(identifier.state)}</span>
				{/if}
				{#if identifier?.holder}
					<span class="text-xs text-muted-foreground">{holderLabel(identifier.holder)}</span>
				{/if}
				{#if identifier?.rejected_at}
					<span class="text-xs text-muted-foreground">
						{m.facts_rejected_at({ contact: contactOf(identifier.rejected_at)?.name ?? '…' })}
					</span>
				{/if}
				{#if identifier?.topic_id && topicName(identifier.topic_id)}
					<span class="text-xs text-muted-foreground">
						{m.facts_topic({ topic: topicName(identifier.topic_id) ?? '' })}
					</span>
				{/if}
				{#if entry.in_code}
					<span class="text-xs text-muted-foreground">
						{entry.in_text ? m.facts_in_code() : m.facts_only_in_code()}
					</span>
				{/if}
			</button>
			{#if identifier && facts.editable && identifier.kept}
				{@render decideButton(id, identifier)}
			{/if}
			{#if identifier && !identifier.contact_id && !identifier.rejected_at && admin && identifier.state !== 'rejected'}
				<!-- Only the pin: the label would repeat on every line. -->
				<IconButton
					variant="outline"
					size="sm"
					class="shrink-0"
					label={m.facts_attach_value({ value: shown(identifier) })}
					hint={m.facts_attach()}
					aria-expanded={attaching === id}
					onclick={() => startAttach(identifier)}
				>
					<Pin aria-hidden="true" />
				</IconButton>
			{/if}
		</div>
		{#if contactId}
			<div class="-mt-1 flex px-2.5 pb-2 text-xs">{@render contactLink(contactId)}</div>
		{/if}
		{#if identifier && identifier.other_contacts}
			<div class="-mt-1 flex items-start gap-1.5 px-2.5 pb-2 text-xs text-lane-yellow-foreground">
				<TriangleAlert class="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
				{#if identifier.other_contact_ids?.length}
					<span class="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1">
						{m.facts_other_contacts_of()}
						{#each identifier.other_contact_ids as other (other)}
							{@render contactLink(other)}
						{/each}
					</span>
				{:else}
					{identifier.other_contacts === 1
						? m.facts_other_contacts_one()
						: m.facts_other_contacts({ count: formatNumber(identifier.other_contacts) })}
				{/if}
			</div>
		{/if}
		{#if identifier && deciding === id}
			<FactDecide
				fact={identifier}
				contact={correctAt(identifier.kind)}
				{busy}
				ondecide={decide}
				oncancel={() => (deciding = null)}
			/>
		{/if}
		{#if identifier && attaching === id}
			<Card.Root
				as="form"
				size="sm"
				class="mx-2.5 mb-2.5 flex flex-col gap-2.5"
				onsubmit={(event) => {
					event.preventDefault();
					void attach(identifier);
				}}
			>
				<span id="facts-attach-title" class="text-sm font-medium">
					{m.facts_attach_title({ kind: kindLabel(identifier.kind) })}
				</span>
				<!-- Where the identifier goes, as cards (web/DESIGN.md, "Checkboxes, radios, switches"). -->
				<div role="radiogroup" aria-labelledby="facts-attach-title" class="flex flex-col gap-2">
					{#if facts.contact_id}
						<ChoiceCard name="attach-target" value="document" bind:group={target}>
							<span class="inline-flex items-center gap-1.5 text-sm font-medium">
								<ContactAvatar contact={contactOf(facts.contact_id) ?? { name: '…' }} size="xs" />
								{documentContact}
							</span>
							<span class="text-xs text-muted-foreground">
								{m.facts_attach_document_contact()}
							</span>
						</ChoiceCard>
					{/if}
					<ChoiceCard name="attach-target" value="other" bind:group={target}>
						<span class="text-sm font-medium">{m.facts_attach_other()}</span>
					</ChoiceCard>
				</div>
				{#if target === 'other'}
					<SearchSelect
						bind:value={other}
						options={contacts.map((contact) => ({ value: contact.id, label: contact.name }))}
						title={m.facts_attach_pick()}
						placeholder={m.facts_attach_pick()}
						aria-label={m.facts_attach_other()}
					/>
				{/if}
				{#if attachTopics.length > 0}
					<div class="flex flex-col gap-1 text-sm">
						<span id="facts-attach-topic-label" class="text-xs text-muted-foreground">
							{m.facts_attach_topic()}
						</span>
						<TagPicker
							id="facts-attach-topic"
							label={m.facts_attach_topic()}
							labelledby="facts-attach-topic-label"
							title={m.picker_title_topic()}
							scope="topic"
							tags={lookup?.tags ?? []}
							selected={attachTopic === '' ? [] : [attachTopic]}
							onchange={(next) => (attachTopic = next[0] ?? '')}
							offered={(tag) => attachTopics.some((own) => own.id === tag.id)}
							creating={false}
							single
						/>
					</div>
				{/if}
				<span class="text-xs text-muted-foreground">{m.facts_attach_hint()}</span>
				<div class="flex justify-end gap-2">
					<Button type="button" variant="ghost" size="sm" onclick={() => (attaching = null)}>
						{m.cancel()}
					</Button>
					<Button
						type="submit"
						size="sm"
						{busy}
						disabled={target === 'other' ? !other : !facts.contact_id}
					>
						{m.facts_attach()}
					</Button>
				</div>
			</Card.Root>
		{/if}
	</div>
{/snippet}

<div class="flex flex-col gap-3.5">
	<Card.Root as="section" size="sm" aria-labelledby="facts-title">
		<div class="flex items-baseline gap-2 px-1 pb-1">
			<SectionTitle size="card" id="facts-title">{m.facts_title()}</SectionTitle>
			<span class="text-xs text-muted-foreground">
				{phone.current ? m.facts_hint_phone() : m.facts_hint()}
			</span>
		</div>
		{#if groups.own.length + groups.others.length + groups.unknown.length + groups.third.length === 0}
			<EmptyNote size="line" class="px-1">{m.facts_none()}</EmptyNote>
		{/if}
		{#if groups.own.length > 0}
			<Eyebrow as="h3" class="mt-2 flex items-center gap-1.5 px-1 text-lane-green-foreground">
				<UserCheck class="size-3.5" aria-hidden="true" />
				{m.facts_own()}
				{#if facts.contact_id}{@render contactLink(facts.contact_id)}{/if}
			</Eyebrow>
			{#each firstOf('own', groups.own) as entry (entryId(entry))}
				{@render entryRow(entry, null)}
			{/each}
			{@render more('own', groups.own.length)}
		{/if}
		{#if groups.others.length > 0}
			<Eyebrow as="h3" class="mt-3 px-1">{m.facts_others()}</Eyebrow>
			{#each firstOf('others', groups.others) as entry (entryId(entry))}
				{@render entryRow(entry, entry.contact_id)}
			{/each}
			{@render more('others', groups.others.length)}
		{/if}
		{#if groups.unknown.length > 0}
			<Eyebrow as="h3" class="mt-3 px-1">{m.facts_unknown()}</Eyebrow>
			<p class="px-1 text-xs text-muted-foreground">
				{admin ? m.facts_unknown_hint() : m.facts_attach_admins()}
			</p>
			{#each firstOf('unknown', groups.unknown) as entry (entryId(entry))}
				{@render entryRow(entry, null)}
			{/each}
			{@render more('unknown', groups.unknown.length)}
		{/if}
		{#if groups.third.length > 0}
			<FoldedGroup
				bind:open={thirdOpen}
				class="mt-3"
				count={groups.third.length === 1
					? m.facts_third_one()
					: m.facts_third({ count: formatNumber(groups.third.length) })}
				hint={m.facts_third_hint()}
			>
				{#each firstOf('third', groups.third) as entry (entryId(entry))}
					{@render entryRow(entry, entry.contact_id)}
				{/each}
				{@render more('third', groups.third.length)}
			</FoldedGroup>
		{/if}
	</Card.Root>

	{#if (facts.numbers && facts.numbers.length > 0) || (facts.decided && facts.decided.length > 0) || facts.editable}
		<!-- The document's own numbers, a strand's, another document's it refers to (#145); the
		     facts of other kinds a person decided that the text does not show; adding one. -->
		<Card.Root as="section" size="sm" aria-labelledby="numbers-title">
			<div class="flex items-baseline gap-2 px-1 pb-1">
				<SectionTitle size="card" id="numbers-title">{m.facts_numbers()}</SectionTitle>
				<span class="text-xs text-muted-foreground">{m.facts_numbers_hint()}</span>
			</div>
			{#each firstOf('numbers', facts.numbers ?? []) as number (numberId(number))}
				{@render keptRow(numberId(number), number, number.spans)}
			{/each}
			{@render more('numbers', facts.numbers?.length ?? 0)}
			{#if facts.decided && facts.decided.length > 0}
				<Eyebrow as="h3" class="mt-3 px-1">
					{m.facts_decided()}
				</Eyebrow>
				{#each firstOf('decided', facts.decided) as fact (decidedId(fact))}
					{@render keptRow(decidedId(fact), fact, fact.spans)}
				{/each}
				{@render more('decided', facts.decided.length)}
			{/if}
			{#if facts.editable}
				<div class="mt-2 px-1">
					{#if adding}
						<FactAdd {admin} {busy} ondecide={decide} oncancel={() => (adding = false)} />
					{:else}
						<Button variant="outline" size="sm" onclick={() => (adding = true)}>
							<Plus aria-hidden="true" />
							{m.facts_add()}
						</Button>
					{/if}
				</div>
			{/if}
		</Card.Root>
	{/if}

	{#if facts.persons && facts.persons.length > 0}
		<Card.Root as="section" size="sm" aria-labelledby="persons-title">
			<div class="flex items-baseline gap-2 px-1 pb-1">
				<SectionTitle size="card" id="persons-title">
					<UsersIcon
						class="mr-1 inline-block size-4 align-[-0.15em]"
						aria-hidden="true"
					/>{m.facts_persons()}
				</SectionTitle>
				<span class="text-xs text-muted-foreground">{m.facts_persons_hint()}</span>
			</div>
			{#each facts.persons as person (person.user_id)}
				{@const id = personId(person)}
				<div
					class={cn('rounded-xl transition-colors', active === id && 'bg-panel')}
					onmouseenter={() => (hover = id)}
					onmouseleave={() => (hover = null)}
					role="presentation"
				>
					<button
						type="button"
						class="flex w-full min-w-0 flex-col items-start gap-0.5 px-2.5 py-2 text-left"
						aria-pressed={pinned === id}
						onclick={() => pin(id)}
						onfocus={() => (hover = id)}
						onblur={() => (hover = null)}
					>
						<span class="text-xs font-medium text-muted-foreground">
							{strengthLabel(person.strength)}
						</span>
						<span class="text-sm break-words">{person.name}</span>
						<span class="text-xs text-muted-foreground">
							{person.evidence.map(evidenceLabel).join(' · ')}
						</span>
					</button>
				</div>
			{/each}
		</Card.Root>
	{/if}

	<Card.Root as="section" size="sm" aria-labelledby="codes-title">
		<div class="flex items-baseline gap-2 px-1 pb-1">
			<!-- The icon in the line of text: the heading keeps the baseline of the hint beside it. -->
			<SectionTitle size="card" id="codes-title">
				<ScanQrCode
					class="mr-1 inline-block size-4 align-[-0.15em]"
					aria-hidden="true"
				/>{m.codes_title()}
			</SectionTitle>
			<span class="text-xs text-muted-foreground">{m.codes_hint()}</span>
		</div>
		{#if facts.codes === null}
			<p class="px-1 py-2 text-sm text-muted-foreground">{m.codes_unread()}</p>
		{:else if facts.codes.length === 0}
			<EmptyNote size="line" class="px-1">{m.codes_none()}</EmptyNote>
		{:else}
			{#each facts.codes as code, index (index)}
				{@const id = codeId(index)}
				<div
					class={cn('flex gap-3 rounded-xl p-2.5 transition-colors', active === id && 'bg-panel')}
					onmouseenter={() => (hover = id)}
					onmouseleave={() => (hover = null)}
					role="presentation"
				>
					<button
						type="button"
						class="shrink-0 self-start rounded-lg"
						aria-label={m.codes_mark({ format: code.format })}
						aria-pressed={pinned === id}
						onclick={() => pin(id)}
						onfocus={() => (hover = id)}
						onblur={() => (hover = null)}
					>
						<CodeThumb {documentId} {code} />
					</button>
					<div class="flex min-w-0 flex-1 flex-col gap-1.5">
						<div class="flex flex-wrap items-center gap-2">
							<span class="text-sm font-medium">{code.giro ? m.code_giro() : code.format}</span>
							{#if code.giro}
								<Badge variant="muted">
									{m.code_giro_badge({ format: code.format })}
								</Badge>
							{/if}
							<!-- One code however often it is printed: a chip per page, as at a field. -->
							<span class="ml-auto flex flex-wrap justify-end gap-1">
								{#each code.places as place (place.page)}
									<SourceChip {place} onjump={() => onshowcode(code, place)} />
								{/each}
							</span>
						</div>
						{#if code.giro}
							<dl class="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-meta">
								<dt class="text-muted-foreground">{m.code_giro_name()}</dt>
								<dd>{code.giro.name}</dd>
								{#if ibanContact(code.giro.iban)}
									<dt class="text-muted-foreground">{m.field_contact()}</dt>
									<dd class="flex min-w-0">{@render contactLink(ibanContact(code.giro.iban)!)}</dd>
								{/if}
								<dt class="text-muted-foreground">{m.identifier_kind_iban()}</dt>
								<dd class="font-mono text-xs break-words">
									{shown({ kind: 'iban', value: code.giro.iban })}
								</dd>
								{#if code.giro.bic}
									<dt class="text-muted-foreground">{m.code_giro_bic()}</dt>
									<dd class="font-mono text-xs">{code.giro.bic}</dd>
								{/if}
								{#if code.giro.amount}
									<dt class="text-muted-foreground">{m.code_giro_amount()}</dt>
									<dd class="flex flex-wrap items-center gap-1.5">
										{formatMoney(code.giro.amount.amount, code.giro.amount.currency)}
										{#each code.fields as field (field)}
											<Badge variant="green">
												<Check class="size-3" aria-hidden="true" />
												{m.code_same_as({ field: fieldName(field) })}
											</Badge>
										{/each}
									</dd>
								{/if}
								{#if code.giro.purpose}
									<dt class="text-muted-foreground">{m.code_giro_purpose()}</dt>
									<dd class="break-words">{code.giro.purpose}</dd>
								{/if}
							</dl>
						{:else}
							<div class="flex items-start gap-1 rounded-lg bg-surface py-1.5 pr-1 pl-2.5">
								<code
									class="max-h-24 min-w-0 flex-1 overflow-auto font-mono text-xs break-all whitespace-pre-wrap"
								>
									{code.text}
								</code>
								<IconButton
									size="sm"
									class="shrink-0"
									label={m.codes_copy()}
									onclick={() => copy(code.text)}
								>
									<Copy aria-hidden="true" />
								</IconButton>
							</div>
						{/if}
					</div>
				</div>
			{/each}
		{/if}
	</Card.Root>
</div>
