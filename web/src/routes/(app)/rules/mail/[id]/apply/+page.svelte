<script lang="ts">
	import { page } from '$app/state';
	import ChannelRuleApply from '#lib/components/rules/ChannelRuleApply.svelte';
	import { MAIL_RULES } from '#lib/mail-rule-channel.ts';
</script>

<ChannelRuleApply channel={MAIL_RULES} id={page.params.id ?? ''} />
