// What the builders give is what the API sends: each field, also one that is empty.
import { describe, expect, it } from 'vitest';
import type { components } from '#lib/api/schema.ts';
import { unlike } from './answers.ts';
import * as documents from './documents.ts';
import * as masterData from './master-data.ts';
import * as pipeline from './pipeline.ts';
import * as presets from './presets.ts';
import * as reasons from './reasons.ts';
import * as facts from './facts.ts';
import * as refs from './refs.ts';
import * as rules from './rules.ts';
import * as session from './session.ts';
import * as users from './users.ts';
import * as system from './system.ts';
import * as templates from './templates.ts';

type Schema = keyof components['schemas'];
type Builders = Record<string, [Schema, ...unknown[]] | null>;

const { checkOf, openCheck, sourceOf, candidateOf, versionOf } = documents;

/** What each builder gives, by the schema of the API it fills; null for what is no answer. */
const BUILDERS: [string, object, Builders][] = [
	[
		'documents',
		documents,
		{
			processingOf: ['Processing', documents.processingOf({ status: 'processing' })],
			documentOf: [
				'DocumentDetails',
				documents.documentOf(),
				documents.documentOf({ lane: 'red' })
			],
			listedOf: ['ListedDocument', documents.listedOf()],
			inboxItem: [
				'InboxItemOut',
				...(['new', 'review', 'intervene', 'processing', 'done'] as const).map((tab) =>
					documents.inboxItem(tab)
				)
			],
			summaryOf: ['InboxSummaryOut', documents.summaryOf({ review: 1 })],
			searchPageOf: ['SearchResultPage', documents.searchPageOf([documents.listedOf()])],
			keptFor: ['DateTriggerSchema', documents.keptFor(10)],
			changedOf: ['DocumentChanged', documents.changedOf(documents.documentOf())],
			acceptedOf: ['DocumentAccepted', documents.acceptedOf('d1')],
			streamDocumentOf: ['StreamDocumentOut', documents.streamDocumentOf('a', '2026-07-15')],
			laneOf: ['StreamLaneOut', documents.laneOf([documents.streamDocumentOf('a', '2026-07-15')])],
			operationOf: ['BulkOperationOut', documents.operationOf()],
			resubmissionOf: ['ResubmissionOut', documents.resubmissionOf()],
			retentionOf: ['RetentionOut', documents.retentionOf()],
			trashOf: ['TrashOut', documents.trashOf()],
			ruleReviewOf: ['RuleReviewOut', documents.ruleReviewOf()],
			versionOf: ['DocumentVersionOut', versionOf()],
			metadataOf: ['FileMetadataOut', documents.metadataOf()],
			filesOf: ['DocumentFilesOut', documents.filesOf()],
			lensOf: ['LensOut', documents.lensOf()],
			sourceOf: ['CandidateSourceOut', sourceOf('signal_llm')],
			candidateOf: ['CandidateOut', candidateOf('c1', 'Stadtwerke', [sourceOf('signal_llm')])],
			checkOf: ['FieldCheckOut', checkOf('contact')],
			openCheck: ['FieldCheckOut', openCheck('contact', 'unsure')],
			openNode: ['OpenNodeOut', documents.openNode('judge', 'unsure', [checkOf('contact')])],
			nodeReviewOf: ['NodeReviewOut', documents.nodeReviewOf('judge', [checkOf('contact')])],
			reviewOf: ['ReviewOut', documents.reviewOf()]
		}
	],
	[
		'master-data',
		masterData,
		{
			contactOf: ['ContactOut', masterData.contactOf()],
			documentTypeOf: ['DocumentTypeOut', masterData.documentTypeOf({ id: 'invoice' })],
			identifierOf: ['IdentifierOut', masterData.identifierOf('iban', 'DE49')],
			tagOf: ['TagOut', masterData.tagOf({ id: 'tax' })],
			tagAt: ['TagOut', masterData.tagAt('tax', ['Money', 'Tax'], 'money')],
			fieldOf: ['FieldOut', masterData.fieldOf({ id: 'amount' })],
			memberOf: ['MemberDetails', masterData.memberOf('u1')],
			spaceOf: ['SpaceOut', masterData.spaceOf({ id: 's1' })],
			intakeSpaceOf: ['IntakeSpaceOut', masterData.intakeSpaceOf({ id: 's1' })],
			proposalOf: ['ProposalOut', masterData.proposalOf()],
			// The list of the users leaves out what is null.
			userOf: null,
			lookupOf: null,
			householdOf: null
		}
	],
	[
		'pipeline',
		pipeline,
		{
			graphOf: ['GraphNodeOut', ...pipeline.graphOf({ ocr: ['receive'] })],
			pipelineOf: ['PipelineOut', pipeline.pipelineOf()],
			nodeState: ['NodeStateOut', pipeline.nodeState('ocr')],
			logEntry: ['LogEntry', pipeline.logEntry('ocr')],
			confirmedEntry: ['LogEntry', pipeline.confirmedEntry('judge', 2, 'uncertain', 'u1')],
			stepsAt: null
		}
	],
	[
		'presets',
		presets,
		{
			presetThingOf: ['PresetThingOut', presets.presetThingOf()],
			presetReferenceOf: ['PresetReferenceOut', presets.presetReferenceOf()],
			presetPreviewOf: [
				'PresetPreviewOut',
				presets.presetPreviewOf([presets.presetThingOf()], [presets.presetReferenceOf()])
			]
		}
	],
	['reasons', reasons, { reasonOf: ['ReasonOut', reasons.reasonOf('error')] }],
	[
		'facts',
		facts,
		{
			factsOf: ['FactsOut', facts.factsOf()],
			foundOf: ['FoundIdentifierOut', facts.foundOf('iban', 'DE89370400440532013000')],
			numberOf: ['DocumentNumberOut', facts.numberOf('invoice_number', '4711')]
		}
	],
	[
		'refs',
		refs,
		{
			filterConditionOf: [
				'FilterConditionSchema',
				refs.filterConditionOf('mail_subject', 'contains', 'Mahnung')
			],
			asTold: ['FilterConditionSchema', refs.asTold({ field: 'mail_subject', op: 'present' })],
			sealedAs: [
				'ConditionsOut',
				{
					ref: 'r1',
					conditions: refs.sealedAs({
						all: [
							{ field: 'mail_subject', op: 'present' },
							{ any: [], not: true }
						]
					})
				}
			],
			knowRef: null,
			knowConditions: null
		}
	],
	[
		'rules',
		rules,
		{
			ruleOf: ['RuleOut', rules.ruleOf()],
			ruleVersionOf: ['RuleVersionOut', rules.ruleVersionOf()],
			mailRuleOf: ['MailRuleOut', rules.mailRuleOf()],
			folderRuleOf: ['FolderRuleOut', rules.folderRuleOf()],
			ID: null,
			cond: ['ConditionSchema', rules.cond('contact', 'present')],
			fieldCondition: ['ConditionSchema', rules.fieldCondition(1, 'present')],
			definition: null
		}
	],
	[
		'session',
		session,
		{
			sessionOf: ['SessionOut', session.sessionOf()],
			meOf: ['Me', session.meOf()],
			signIn: null
		}
	],
	[
		'system',
		system,
		{
			mailboxOf: ['MailboxOut', system.mailboxOf()],
			folderOf: ['IntakeFolderOut', system.folderOf()],
			webhookOf: ['WebhookOut', system.webhookOf()],
			deliveryOf: ['DeliveryOut', system.deliveryOf()],
			jobsSummaryOf: ['JobsSummaryOut', system.jobsSummaryOf({ 'pipeline.node': { failed: 1 } })]
		}
	],
	[
		'templates',
		templates,
		{
			previewOf: ['TemplatePreviewOut', templates.previewOf()],
			payableBy: ['FieldOut', templates.payableBy()],
			previewRoutes: null,
			openTemplateEditor: null
		}
	],
	[
		'users',
		users,
		{
			fullUserOf: ['UserOut', users.fullUserOf()],
			accountOf: ['AccountOut', users.accountOf()],
			linkOf: ['LinkOut', users.linkOf()],
			profileOf: ['ProfileOut', users.profileOf()],
			tokenOf: ['TokenOut', users.tokenOf('read')],
			pushDeviceOf: ['PushDeviceOut', users.pushDeviceOf('d1', 'https://push.example/own')]
		}
	]
];

describe.each(BUILDERS)('the builders of %s', (_, module, builders) => {
	it.each(Object.entries(builders).flatMap(([name, given]) => (given ? [[name, ...given]] : [])))(
		'%s gives what the API sends',
		(_name, schema, ...built) => {
			expect(built.map((one) => unlike(schema as Schema, one))).toEqual(built.map(() => []));
		}
	);

	it('are all named here', () => {
		const functions = Object.entries(module).filter(([, value]) => typeof value === 'function');
		expect(Object.keys(builders).toSorted()).toEqual(functions.map(([name]) => name).toSorted());
	});
});
