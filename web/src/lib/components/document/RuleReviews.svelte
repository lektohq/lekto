<script lang="ts">
	import Check from '@lucide/svelte/icons/check';
	import type { components } from '#lib/api/schema.ts';
	import * as Alert from '#lib/components/ui/alert/index.ts';
	import { Button } from '#lib/components/ui/button/index.ts';
	import { formatMoment } from '#lib/i18n.ts';
	import { m } from '#lib/paraglide/messages.js';
	import { reasonText } from '#lib/reasons.ts';

	type Review = components['schemas']['RuleReviewOut'];

	// The reviews rules asked of a document outside processing (`document.reviews`), each with
	// its reason, rule and since when. A green one is confirmed here as it is: confirming ends
	// them for every editor and the document stays where it is; a yellow or red one is
	// confirmed with its form. `held`: the form holds changes, which are saved first.
	let {
		reviews,
		confirmable,
		held = false,
		busy = false,
		onconfirm
	}: {
		reviews: readonly Review[];
		/** Green: confirmed here. */
		confirmable: boolean;
		held?: boolean;
		busy?: boolean;
		onconfirm: () => void;
	} = $props();
</script>

<Alert.Root role="status" aria-labelledby="rule-reviews-title">
	<Alert.Title id="rule-reviews-title">{m.inbox_group_review()}</Alert.Title>
	<Alert.Description class="flex flex-col gap-3">
		<ul class="flex flex-col gap-2">
			{#each reviews as review (review.rule_id)}
				<li class="flex flex-col gap-0.5 border-t pt-2 first:border-t-0 first:pt-0">
					<!-- The rule is named in the line below. -->
					<span class="text-foreground">{reasonText({ ...review.reason, rule: null })}</span>
					<span class="text-meta">
						{m.review_rule_meta({
							rule: review.reason.rule ?? m.rule_unknown(),
							version: String(review.version),
							since: formatMoment(review.since)
						})}
					</span>
				</li>
			{/each}
		</ul>
		{#if confirmable}
			<p>{held ? m.review_rules_held() : m.review_rules_hint()}</p>
			<Button type="button" class="self-start" {busy} disabled={held} onclick={onconfirm}>
				<Check aria-hidden="true" />
				{m.review_confirm()}
			</Button>
		{/if}
	</Alert.Description>
</Alert.Root>
