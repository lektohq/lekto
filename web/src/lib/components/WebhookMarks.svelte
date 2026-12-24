<script lang="ts">
	import type { components } from '#lib/api/schema.ts';
	import { Badge } from '#lib/components/ui/badge/index.ts';
	import { m } from '#lib/paraglide/messages.js';

	// What stands out about a webhook, beside its name in the list and below it on its page: that
	// its calls are not signed, and that it calls a model.
	let { webhook }: { webhook: Pick<components['schemas']['WebhookOut'], 'signed' | 'model_call'> } =
		$props();
</script>

{#if !webhook.signed}
	<Badge variant="yellow">{m.webhook_unsigned()}</Badge>
{/if}
{#if webhook.model_call}
	<Badge variant="note">
		{webhook.model_call.kind === 'propose'
			? m.webhook_model_call_propose()
			: m.webhook_model_call_extract()}
	</Badge>
{/if}
