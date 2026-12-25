<script lang="ts">
	import { fieldId, isCheckField } from '#lib/check-fields.ts';
	import type { components } from '#lib/api/schema.ts';
	import { fieldText } from '#lib/card-fields.ts';
	import DetailList, { type DetailRow } from '#lib/components/DetailList.svelte';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import RuleEffects from '#lib/components/rules/RuleEffects.svelte';
	import TagChip from '#lib/components/TagChip.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { cardVariants } from '#lib/components/ui/card/index.ts';
	import { describeValue, fieldLabel } from '#lib/describe.ts';
	import { seeingMembers } from '#lib/filing.ts';
	import { formatDate, formatList } from '#lib/i18n.ts';
	import { spaceNameFor, userName, type Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { isBasicField, storedValue } from '#lib/review.ts';
	import { session } from '#lib/session.svelte.ts';
	import { cn } from '#lib/utils.ts';

	type Document = components['schemas']['DocumentDetails'];
	type Preview = components['schemas']['DocumentPreviewOut'];
	type Member = components['schemas']['MemberOut'];

	// What a change of a document would do, before it is saved (web/DESIGN.md, "Change preview"):
	// each changed field with its value before and after (a removed tag red and struck through,
	// an added one green), the rules it sets off, and who sees the document then: one quiet line while
	// that stays as it was, the space and the people with who is new and who no longer sees it
	// when it changes. Where the rules file it out of the person's reach, the API shows neither its
	// values nor its space: the changed fields stand by name, under a warning that says so.
	let { before, preview, lookup }: { before: Document; preview: Preview; lookup: Lookup | null } =
		$props();

	const after = $derived(preview.document);

	/** A field's value as the document shows it, null when it has none. */
	function shown(document: Document | null, key: string): string | null {
		if (!document) return null;
		if (isCheckField(key, 'title')) return document.title;
		if (isCheckField(key, 'document_date'))
			return document.document_date ? formatDate(document.document_date) : null;
		if (isBasicField(key)) {
			const value = storedValue(document, key);
			return value?.length ? describeValue(value, lookup) : null;
		}
		const id = fieldId(key);
		if (id !== null) {
			const value = (document.fields as Record<string, unknown> | undefined)?.[id];
			if (value === null || value === undefined || value === '') return null;
			const field = lookup?.fields.find((entry) => entry.id === id);
			if (field?.data_type === 'date' && typeof value === 'string') return formatDate(value);
			return field ? fieldText(value, field) : describeValue(value, lookup);
		}
		return null;
	}

	const tagsOf = (document: Document | null) => document?.tag_ids ?? [];
	const removedTags = $derived(tagsOf(before).filter((id) => !tagsOf(after).includes(id)));
	const addedTags = $derived(tagsOf(after).filter((id) => !tagsOf(before).includes(id)));
	const tag = (id: string) =>
		lookup?.tags.find((entry) => entry.id === id) ?? {
			id,
			name: describeValue(id, lookup),
			path: []
		};

	// Each changed field but the space: that one is said with who sees it.
	const changed = $derived(preview.changed.filter((key) => !isCheckField(key, 'space')));
	const rows = $derived.by((): DetailRow[] => {
		if (after) return changed.map((key) => [fieldLabel(key, lookup), fieldChange, key]);
		if (changed.length === 0) return [];
		return [[m.dryrun_changed(), formatList(changed.map((key) => fieldLabel(key, lookup)))]];
	});

	// Who sees it before (the members of its space now) and after, each in the lane the document
	// is in then: the active editors, and the readers once it is green; a deactivated member sees
	// nothing (the preview's members carry no `active`, the master data know it).
	const visibility = $derived(preview.visibility);
	const membersBefore = $derived(
		seeingMembers(
			lookup?.spaces.find((space) => space.id === before.space_id)?.members ?? [],
			before.lane,
			lookup?.users
		)
	);
	const membersAfter = $derived(
		seeingMembers(visibility?.members ?? [], after?.lane, lookup?.users)
	);
	const key = (member: Member) => `${member.user_id}:${member.role}`;
	const same = $derived(
		visibility !== null &&
			visibility.space_id === before.space_id &&
			membersBefore.length === membersAfter.length &&
			membersAfter.every((member) => membersBefore.some((item) => key(item) === key(member)))
	);
	const spaceName = (id: string) => spaceNameFor(id, lookup, session.user?.id);
	const person = (member: Member) => {
		const name = userName(lookup?.users ?? [], member.user_id);
		return member.role === 'read' ? m.space_member_reads({ name }) : name;
	};
	const gone = $derived(
		membersBefore.filter((member) => !membersAfter.some((item) => item.user_id === member.user_id))
	);
	const isNew = (member: Member) => !membersBefore.some((item) => item.user_id === member.user_id);
	const names = (members: readonly Member[]) => formatList(members.map(person));
</script>

{#snippet change(old: string | null, next: string | null)}
	<span class="inline-flex flex-wrap items-baseline gap-x-1.5 tabular-nums">
		{#if old === null}
			<span class="text-muted-foreground">{m.value_unset()}</span>
		{:else}
			<span class="text-muted-foreground line-through">{old}</span>
		{/if}
		<span class="text-muted-foreground" aria-hidden="true">→</span>
		<span class={cn(next === null && 'text-muted-foreground')}>{next ?? m.value_unset()}</span>
	</span>
{/snippet}

{#snippet fieldChange(key: string)}
	{#if isCheckField(key, 'tags')}
		{@render tagsChange()}
	{:else}
		{@render change(shown(before, key), shown(after, key))}
	{/if}
{/snippet}

{#snippet tagsChange()}
	<span class="flex flex-wrap gap-1.5">
		{#each removedTags as id (id)}
			<span>
				<span class="sr-only">{m.dryrun_removed()}</span><TagChip
					tag={tag(id)}
					size="sm"
					change="removed"
				/>
			</span>
		{/each}
		{#each addedTags as id (id)}
			<span>
				<span class="sr-only">{m.dryrun_added()}</span><TagChip
					tag={tag(id)}
					size="sm"
					change="added"
				/>
			</span>
		{/each}
	</span>
{/snippet}

{#snippet spaceChange(id: string)}
	{@render change(spaceName(before.space_id), spaceName(id))}
{/snippet}

{#snippet people()}
	<span class="flex flex-col gap-1">
		{#each membersAfter as member (member.user_id)}
			<span class="flex flex-wrap items-center gap-1.5">
				{person(member)}
				{#if isNew(member)}<Badge variant="note">{m.dryrun_new()}</Badge>{/if}
			</span>
		{/each}
		{#each gone as member (member.user_id)}
			<span class="flex flex-wrap items-center gap-1.5">
				<span class="text-muted-foreground line-through">{person(member)}</span>
				<Badge variant="muted">{m.dryrun_gone()}</Badge>
			</span>
		{/each}
	</span>
{/snippet}

<div class="flex flex-col gap-4">
	{#if !after}
		<Alert.Root variant="warning">
			<Alert.Description>{m.dryrun_out_of_reach()}</Alert.Description>
		</Alert.Root>
	{/if}
	{#if rows.length > 0}
		<DetailList {rows} />
	{/if}
	{#if preview.rules && preview.rules.length > 0}
		<section class="flex flex-col gap-2">
			<SectionTitle size="card" level={3}>
				{preview.rules.length === 1 ? m.dryrun_rules_one() : m.dryrun_rules()}
			</SectionTitle>
			<ul class="flex flex-col gap-2">
				{#each preview.rules as rule (rule.rule_id)}
					<li class={cardVariants({ size: 'sm' })}>
						<span class="font-medium">{rule.name}</span>
						<div class="mt-1">
							<RuleEffects effects={rule.applied} notes={rule.notes} sends={rule.sends} {lookup} />
						</div>
					</li>
				{/each}
			</ul>
		</section>
	{/if}
	{#if visibility}
		{#if same}
			{#if membersAfter.length > 0}
				<p class="border-t pt-3 text-sm text-muted-foreground">
					{m.dryrun_visible_same({ names: names(membersAfter) })}
				</p>
			{/if}
		{:else}
			<section class="flex flex-col gap-2">
				<SectionTitle size="card" level={3}>{m.dryrun_visible()}</SectionTitle>
				<DetailList
					rows={[
						visibility.space_id === before.space_id
							? [m.dryrun_space_label(), spaceName(visibility.space_id)]
							: [m.dryrun_space_label(), spaceChange, visibility.space_id],
						[m.dryrun_people(), people]
					]}
				/>
			</section>
		{/if}
	{/if}
</div>
