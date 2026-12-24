<script lang="ts">
	import DetailList, { type DetailRow } from '#lib/components/DetailList.svelte';
	import Chip from '#lib/components/Chip.svelte';
	import ChoiceCard from '#lib/components/ChoiceCard.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import Folder from '@lucide/svelte/icons/folder';
	import TriangleAlert from '@lucide/svelte/icons/triangle-exclamation-point';
	import type { components } from '#lib/api/schema.ts';
	import FieldGroup from '#lib/components/document/FieldGroup.svelte';
	import Select from '#lib/components/Select.svelte';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { Card } from '#lib/components/ui/card/index.ts';
	import { memberChips, spaceName, whereText, type Filing, type Viewer } from '#lib/filing.ts';
	import { formatDate } from '#lib/i18n.ts';
	import { userName, type Lookup } from '#lib/masterdata.svelte.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { unseenText } from '#lib/space-suggestion.ts';
	import SectionTitle from '#lib/components/page/SectionTitle.svelte';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { TONE_TEXT } from '#lib/tones.ts';

	type Document = components['schemas']['DocumentDetails'];

	// Where the document lies and who sees it. While the judge's space check
	// waits for a person (`filing`), a yellow box with the choices the signals offer, at the top
	// of the form; otherwise a calm one below the fields, with "Move".
	let {
		document,
		lookup,
		viewer,
		filing = null,
		choice = $bindable(''),
		other = $bindable(''),
		otherOptions = [],
		unseen = [],
		editable,
		canMove = false,
		onmove
	}: {
		document: Document;
		lookup: Lookup;
		viewer: Viewer;
		/** The open space check, worked out; null when there is nothing to decide. */
		filing?: Filing | null;
		/** The space chosen, `other` for "Another space", empty for none yet. */
		choice?: string;
		/** The space chosen under "Another space". */
		other?: string;
		otherOptions?: readonly { value: string; label: string }[];
		/** Users the document names who do not see it where the choice leads, by id. */
		unseen?: readonly string[];
		editable: boolean;
		/** There is a space to move the document into (the head knows; without one its own
		 * button is disabled too). */
		canMove?: boolean;
		/** "Move": the move dialog of the document's head. */
		onmove?: () => void;
	} = $props();

	const green = $derived(document.lane === 'green');
	const space = $derived(lookup.spaces.find((entry) => entry.id === document.space_id) ?? null);
	const uploader = $derived.by(() => {
		if (!document.uploaded_by) return m.filing_uploader_gone();
		const name = userName(lookup.users, document.uploaded_by);
		return document.uploaded_by === viewer.id ? m.filing_uploader_you({ name }) : name;
	});
	const warning = $derived(unseen.length > 0 ? unseenText(unseen, lookup) : '');
	const choices = $derived([{ value: '', label: m.filing_other_choose() }, ...otherOptions]);

	function pickOther(value: string) {
		other = value;
		if (value !== '') choice = 'other';
	}
</script>

{#snippet filed()}
	<span class="font-semibold">{spaceName(document.space_id, lookup, viewer)}</span>
{/snippet}
{#snippet visibles()}
	<span class="flex flex-wrap gap-1.5">
		{#each memberChips(space?.members ?? [], viewer, green) as chip (chip.key)}
			<Badge variant="muted">{chip.text}</Badge>
		{/each}
	</span>
{/snippet}
{#snippet settled()}
	<span class="text-muted-foreground">
		{document.space_confirmed_at
			? m.filing_decided_at({ date: formatDate(document.space_confirmed_at) })
			: m.filing_decided_lekto()}
	</span>
{/snippet}

{#snippet note()}
	{#if warning}
		<Alert.Root variant="note" data-testid="filing-unseen">
			<Alert.Description>{warning}</Alert.Description>
		</Alert.Root>
	{/if}
{/snippet}

{#if filing}
	<Card
		as="section"
		size="row"
		tone="open"
		aria-labelledby="filing-title"
		data-testid="filing-open"
		class="flex flex-col gap-3"
	>
		<div class="flex items-center gap-2.5">
			<TriangleAlert
				class="size-4.5 shrink-0 {TONE_TEXT.yellow}"
				aria-hidden="true"
				strokeWidth={2.2}
			/>
			<SectionTitle size="card" level={2} id="filing-title">
				{m.filing_title()}
			</SectionTitle>
			<Badge variant="yellow" class="ml-auto">
				{filing.status}
			</Badge>
		</div>
		<p class="text-sm text-muted-foreground">
			{whereText(document.space_id, lookup, viewer, green)}
		</p>
		<p class="font-medium">{filing.lead}</p>
		{@render note()}
		<fieldset class="flex flex-col gap-2" disabled={!editable}>
			<legend class="mb-2 text-xs font-medium text-muted-foreground">{m.filing_question()}</legend>
			{#each filing.options as option (option.value)}
				<ChoiceCard
					name="filing"
					value={option.value}
					bind:group={choice}
					disabled={!option.choosable}
				>
					<span class="flex min-w-0 flex-col gap-1.5">
						<span class="flex flex-wrap items-center gap-2">
							<span class="font-semibold">{option.title}</span>
							{#if option.suggested}
								<Badge variant="primary">{m.filing_suggested()}</Badge>
							{/if}
						</span>
						{#if option.chips.length > 0}
							<span class="flex flex-wrap gap-1.5">
								{#each option.chips as chip, index (index)}
									<Chip size="sm" variant={chip.strong ? 'selected' : 'neutral'}>{chip.text}</Chip>
								{/each}
							</span>
						{/if}
						{#if !option.choosable || option.consequence}
							<span class="text-sm text-muted-foreground">
								{option.choosable ? option.consequence : m.filing_unavailable()}
							</span>
						{/if}
					</span>
				</ChoiceCard>
			{/each}
			{#if otherOptions.length > 0}
				<ChoiceCard name="filing" value="other" bind:group={choice}>
					<span class="flex flex-wrap items-center gap-x-3 gap-y-2">
						<span class="font-semibold">{m.filing_other()}</span>
						<span class="ml-auto min-w-[12rem] flex-1">
							<Select
								id="filing-other"
								value={other}
								options={choices}
								aria-label={m.filing_other()}
								onchange={pickOther}
							/>
						</span>
					</span>
				</ChoiceCard>
			{/if}
		</fieldset>
	</Card>
{:else}
	{#snippet move()}
		{#if editable && onmove}
			<Button
				type="button"
				variant="outline"
				size="sm"
				class="ml-auto"
				disabled={!canMove}
				onclick={onmove}
			>
				{m.filing_move_action()}
			</Button>
		{/if}
	{/snippet}
	<FieldGroup
		id="filing-title"
		icon={Folder}
		title={m.filing_title()}
		hint={m.filing_hint()}
		action={move}
		class="gap-3 pb-4"
		data-testid="filing-calm"
	>
		<DetailList
			rows={[
				[m.filing_space(), filed],
				...(space ? ([[m.filing_visible(), visibles]] satisfies DetailRow[]) : []),
				[m.filing_uploaded(), uploader],
				[m.filing_decided(), settled]
			]}
		/>
		{@render note()}
	</FieldGroup>
{/if}
