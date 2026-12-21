<script lang="ts">
	import { page } from '$app/state';
	import ChannelRuleDetail from '#lib/components/rules/ChannelRuleDetail.svelte';
	import { MAIL_RULES } from '#lib/mail-rule-channel.ts';
</script>

<ChannelRuleDetail channel={MAIL_RULES} id={page.params.id ?? ''} />
