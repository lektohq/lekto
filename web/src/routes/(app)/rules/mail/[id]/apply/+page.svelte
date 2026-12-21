<script lang="ts">
	// Why it is built so: `.knowledge/architecture/lekto-reasons-web-routes.md`.
	import { page } from '$app/state';
	import ChannelRuleApply from '#lib/components/rules/ChannelRuleApply.svelte';
	import { MAIL_RULES } from '#lib/mail-rule-channel.ts';
</script>

<ChannelRuleApply channel={MAIL_RULES} id={page.params.id ?? ''} />
