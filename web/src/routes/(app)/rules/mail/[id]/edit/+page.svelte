<script lang="ts">
	import { page } from '$app/state';
	import ChannelRulePage from '#lib/components/rules/ChannelRulePage.svelte';
	import { MAIL_RULES } from '#lib/mail-rule-channel.ts';
</script>

{#key page.params.id}
	<ChannelRulePage channel={MAIL_RULES} id={page.params.id ?? null} />
{/key}
