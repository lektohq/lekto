<script lang="ts">
	import AlarmClock from '@lucide/svelte/icons/alarm-clock';
	import Check from '@lucide/svelte/icons/check';
	import { toast } from 'svelte-sonner';
	import { api } from '#lib/api/client.ts';
	import { unwrap } from '#lib/api/call.ts';
	import type { components } from '#lib/api/schema.ts';
	import ResubmitDialog from '#lib/components/document/ResubmitDialog.svelte';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { formatDate, formatMoment } from '#lib/i18n.ts';
	import { latest } from '#lib/latest.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';
	import { isDue, weekdayDate, type Resubmission } from '#lib/resubmission.ts';
	import { serverDay } from '#lib/server-day.svelte.ts';

	type Review = components['schemas']['RuleReviewOut'];

	// The reviews rules asked of a document outside processing (`document.reviews`), each with
	// its reason, rule and since when. A green one is confirmed here as it is: confirming ends
	// them for every editor, clears a resubmission that is due, and the document stays where it
	// is; a yellow or red one is confirmed with its form. `held`: the form holds changes, which
	// are saved first. A review a rule on the resubmission asked shows the clock and the day it
	// was set; beside such a review, with the resubmission due, its editors look again later
	// ("Später": a new day, the note kept and changeable), which ends only the reviews of those
	// rules, confirms nothing and moves on as confirming does. Without such a review there is no
	// "Später".
	let {
		documentId,
		reviews,
		confirmable,
		resubmission = null,
		editable = false,
		held = false,
		busy = false,
		onconfirm,
		onlater
	}: {
		documentId: string;
		reviews: readonly Review[];
		/** Green: confirmed here. */
		confirmable: boolean;
		/** The document's resubmission, as its editors see it. */
		resubmission?: Resubmission | null;
		/** The caller edits the document. */
		editable?: boolean;
		held?: boolean;
		busy?: boolean;
		onconfirm: () => void;
		/** It was put off to a later day: the view reads it anew. */
		onlater?: () => void;
	} = $props();

	const due = $derived(editable && isDue(resubmission, serverDay.today()));
	// The rules on the resubmission, to tell their reviews: asked per document while one is due,
	// not each time the view reads it anew; the answer for a document since left is dropped.
	let resubmissionRules = $state<ReadonlySet<string>>(new Set());
	const asking = $derived(due ? documentId : null);
	const begin = latest();
	$effect(() => {
		const id = asking;
		const current = begin();
		resubmissionRules = new Set();
		if (!id) return;
		unwrap(api.GET('/api/v1/documents/{id}/resubmission', { params: { path: { id } } })).then(
			(found) => {
				if (current()) resubmissionRules = new Set(found.rules.map((rule) => rule.id));
			},
			() => {
				if (current()) resubmissionRules = new Set();
			}
		);
	});
	// "Später" stands beside a review a rule on the resubmission asked, while it is due.
	const puttable = $derived(due && reviews.some((review) => resubmissionRules.has(review.rule_id)));
	let later = $state(false);

	async function putOff(day: string, note: string) {
		await unwrap(
			api.POST('/api/v1/documents/{id}/resubmission/later', {
				params: { path: { id: documentId } },
				body: { day, note }
			})
		);
		toast.success(m.resubmission_later_done({ day: weekdayDate(day) }));
		onlater?.();
	}
</script>

<Alert.Root role="status" aria-labelledby="rule-reviews-title">
	<Alert.Title id="rule-reviews-title">{m.inbox_group_review()}</Alert.Title>
	<Alert.Description class="flex flex-col gap-3">
		<ul class="flex flex-col gap-2">
			{#each reviews as review (review.rule_id)}
				{@const resubmitted = resubmission && resubmissionRules.has(review.rule_id)}
				<li class="flex flex-col gap-0.5 border-t pt-2 first:border-t-0 first:pt-0">
					<!-- The rule is named in the line below. -->
					<span class="flex items-start gap-1.5 text-foreground">
						{#if resubmitted}
							<AlarmClock class="mt-0.5 size-4 shrink-0" aria-hidden="true" />
						{/if}
						{reasonText({ ...review.reason, rule: null })}
					</span>
					<span class="text-meta">
						{#if resubmitted && resubmission}
							{m.review_resubmission_meta({
								day: formatDate(resubmission.set_at),
								rule: review.reason.rule ?? m.rule_unknown(),
								version: String(review.version),
								since: formatMoment(review.since)
							})}
						{:else}
							{m.review_rule_meta({
								rule: review.reason.rule ?? m.rule_unknown(),
								version: String(review.version),
								since: formatMoment(review.since)
							})}
						{/if}
					</span>
				</li>
			{/each}
		</ul>
		{#if held && (confirmable || puttable)}
			<p>{m.review_rules_held()}</p>
		{:else if confirmable}
			<p>
				{puttable
					? m.review_rules_hint_due()
					: due
						? m.review_rules_hint_due_confirm()
						: m.review_rules_hint()}
			</p>
		{/if}
		{#if confirmable || puttable}
			<div class="flex flex-wrap gap-2">
				{#if confirmable}
					<Button type="button" {busy} disabled={held} onclick={onconfirm}>
						<Check aria-hidden="true" />
						{m.review_confirm()}
					</Button>
				{/if}
				{#if puttable}
					<Button
						type="button"
						variant="outline"
						{busy}
						disabled={held}
						onclick={() => (later = true)}
					>
						<AlarmClock aria-hidden="true" />
						{m.resubmission_later()}
					</Button>
				{/if}
			</div>
		{/if}
	</Alert.Description>
</Alert.Root>

{#if puttable}
	<ResubmitDialog
		bind:open={later}
		title={m.resubmission_later_title()}
		submitLabel={m.document_resubmit()}
		note={resubmission?.note ?? ''}
		action={putOff}
	/>
{/if}
